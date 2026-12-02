import argparse
import queue
import re
import shlex
import socket
import subprocess
import sys
import threading
import time
from urllib.error import URLError
from urllib.request import urlopen
import webbrowser


_NODE_MARKER = "__NAWIA_NODE__"
_RELAY_MARKER = "__NAWIA_RELAY_READY__"
_SLURM_RELAY_TIMEOUT = 300


def _filter_forward_refusals(line):
    return re.sub(
        r"channel \d+: open failed: connect failed: Connection refused(?:\r?\n)?",
        "",
        line,
    )


def _is_ssh_prompt(text):
    return text.endswith(("password: ", "passphrase: ", "? "))


def _write_ssh_output(text):
    filtered = _filter_forward_refusals(text)
    if filtered:
        sys.stdout.write(filtered)
        sys.stdout.flush()


def _port(value):
    try:
        port = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("port must be a number between 1 and 65535") from error
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("port must be a number between 1 and 65535")
    return port


def add_parser(subparsers):
    parser = subparsers.add_parser(
        "connect",
        help="Connect to Nawia running on a remote server through SSH",
        description=(
            "Forward the remote Nawia web interface to this computer. "
            "The remote server must have Nawia installed and configured."
        ),
    )
    parser.add_argument("destination", help="SSH destination, for example user@server or an SSH config alias")
    parser.add_argument("--ssh-port", type=_port, default=22, help="SSH server port (default: 22)")
    parser.add_argument("--local-port", type=_port, default=8501, help="Port to open on this computer (default: 8501)")
    parser.add_argument("--remote-port", type=_port, default=8501, help="Port for Nawia on the server (default: 8501)")
    parser.add_argument("--startup-timeout", type=int, default=60, help="Seconds to wait for the remote web interface")
    parser.add_argument(
        "--slurm",
        action="store_true",
        help="Start Nawia in a Slurm compute allocation and tunnel to that node",
    )
    parser.add_argument(
        "--slurm-timeout",
        type=int,
        default=600,
        help="Seconds to wait for Slurm to allocate a node (default: 600)",
    )
    parser.add_argument(
        "--ssh-verbose",
        action="store_true",
        help="Show SSH diagnostics while connecting",
    )
    parser.set_defaults(func=run)


def _wait_for_forward(process, local_port, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        exit_code = process.poll()
        if exit_code is not None:
            raise SystemExit(f"SSH exited before Nawia became available (exit code {exit_code}).")

        try:
            with socket.create_connection(("127.0.0.1", local_port), timeout=0.5):
                return
        except OSError:
            time.sleep(0.25)

    raise SystemExit(
        f"Nawia did not become available within {timeout} seconds. "
        "Check the remote installation, configuration, and port."
    )


def _slurm_relay_port(remote_port):
    return remote_port + 1 if remote_port < 65535 else remote_port - 1


def _slurm_remote_command(args):
    relay_port = _slurm_relay_port(args.remote_port)
    node_script = (
        'printf "%s\\n" "$(hostname -f 2>/dev/null || hostname)" '
        '> "$NAWIA_NODE_FILE"; '
        f"exec nawia web_interface --port {args.remote_port} "
        "--address 127.0.0.1 --headless"
    )
    ssh_verbose_tail = ""
    if getattr(args, "ssh_verbose", False):
        ssh_verbose_tail = 'tail -n +1 -f "$ssh_log" >&2 & ssh_tail_pid=$!'

    script = f"""set -u
node_file=
app_log=
ssh_log=
srun_pid=
ssh_pid=
app_tail_pid=
ssh_tail_pid=
cleanup() {{
  for pid in "$ssh_pid" "$app_tail_pid" "$ssh_tail_pid" "$srun_pid"; do
    if [ -n "$pid" ]; then
      kill "$pid" 2>/dev/null || true
      wait "$pid" 2>/dev/null || true
    fi
  done
  rm -f -- "$node_file" "$app_log" "$ssh_log"
}}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
node_file=$(mktemp "$HOME/.nawia-node.XXXXXX") || exit 1
app_log=$(mktemp "${{TMPDIR:-/tmp}}/nawia-connect.XXXXXX") || exit 1
ssh_log=$(mktemp "${{TMPDIR:-/tmp}}/nawia-ssh.XXXXXX") || exit 1
export NAWIA_NODE_FILE="$node_file"
srun -N1 -c1 --mem=1G --input=none --export=ALL,NAWIA_NODE_FILE \\
  bash -lc {shlex.quote(node_script)} >"$app_log" 2>&1 &
srun_pid=$!
deadline=$((SECONDS + {args.slurm_timeout}))
while [ ! -s "$node_file" ]; do
  if ! kill -0 "$srun_pid" 2>/dev/null; then
    cat "$app_log"
    exit 1
  fi
  if [ "$SECONDS" -ge "$deadline" ]; then
    printf '%s\\n' 'Slurm did not allocate a compute node before the timeout.' >&2
    exit 1
  fi
  sleep 0.25
done
node=$(head -n 1 "$node_file")
node_user=$(id -un)
printf '{_NODE_MARKER}%s\\t%s\\n' "$node" "$node_user"
ssh_args=(ssh -v -E "$ssh_log" -N -o ExitOnForwardFailure=yes \\
-o ConnectTimeout=60 -L "127.0.0.1:{relay_port}:127.0.0.1:{args.remote_port}" \\
  "$node_user@$node")
"${{ssh_args[@]}}" &
ssh_pid=$!
{ssh_verbose_tail}
ready_line="Local forwarding listening on 127.0.0.1 port {relay_port}."
deadline=$((SECONDS + {_SLURM_RELAY_TIMEOUT}))
while ! grep -Fq "$ready_line" "$ssh_log"; do
  if ! kill -0 "$ssh_pid" 2>/dev/null; then
    wait "$ssh_pid"
    ssh_status=$?
    ssh_pid=
    cat "$ssh_log" >&2
    exit "$ssh_status"
  fi
  if [ "$SECONDS" -ge "$deadline" ]; then
    cat "$ssh_log" >&2
    printf '%s\\n' 'SSH relay did not become ready before the timeout.' >&2
    exit 1
  fi
  sleep 0.25
done
printf '%s\\n' '{_RELAY_MARKER}'
tail -n +1 -f "$app_log" &
app_tail_pid=$!
wait "$ssh_pid"
ssh_status=$?
ssh_pid=
exit "$ssh_status"
"""
    return "bash -lc " + shlex.quote(script)


def _slurm_ssh_command(args):
    relay_port = _slurm_relay_port(args.remote_port)
    command = [
        "ssh",
        "-tt",
        "-o",
        "ExitOnForwardFailure=yes",
        "-L",
        f"127.0.0.1:{args.local_port}:127.0.0.1:{relay_port}",
        "-p",
        str(args.ssh_port),
        args.destination,
        _slurm_remote_command(args),
    ]
    if getattr(args, "ssh_verbose", False):
        command.insert(1, "-v")
    return command


def _read_slurm_node(process, timeout):
    output = queue.Queue()

    def collect_output():
        try:
            while True:
                character = process.stdout.read(1)
                if not character:
                    break
                output.put(character)
        finally:
            output.put(None)

    reader = threading.Thread(target=collect_output, daemon=True)
    reader.start()
    deadline = time.monotonic() + timeout
    pending = ""

    while time.monotonic() < deadline:
        if process.poll() is not None and output.empty():
            raise SystemExit("SSH or Slurm exited before a compute node was allocated.")

        try:
            line = output.get(timeout=min(0.25, max(0, deadline - time.monotonic())))
        except queue.Empty:
            continue

        if line is None:
            raise SystemExit("SSH or Slurm exited before a compute node was allocated.")

        pending += line
        while "\n" in pending:
            line, pending = pending.split("\n", 1)
            line += "\n"
            line = _filter_forward_refusals(line)
            if not line:
                continue
            match = re.search(
                rf"{_NODE_MARKER}([A-Za-z0-9._-]+)\s+([A-Za-z0-9._-]+)",
                line,
            )
            if match:
                return match.group(1), match.group(2), output, reader
            _write_ssh_output(line)

        if _is_ssh_prompt(pending):
            _write_ssh_output(pending + "\n")
            pending = ""

    raise SystemExit(
        f"Slurm did not allocate a compute node within {timeout} seconds."
    )


def _display_ssh_output(output):
    pending = ""
    while True:
        character = output.get()
        if character is None:
            _write_ssh_output(pending)
            return
        pending += character
        while "\n" in pending:
            line, pending = pending.split("\n", 1)
            _write_ssh_output(line + "\n")


def _wait_for_slurm_relay(process, output, timeout):
    deadline = time.monotonic() + timeout
    pending = ""
    while time.monotonic() < deadline:
        if process.poll() is not None and output.empty():
            raise SystemExit("SSH exited before the compute-node relay was ready.")

        try:
            line = output.get(timeout=min(0.25, max(0, deadline - time.monotonic())))
        except queue.Empty:
            continue

        if line is None:
            raise SystemExit("SSH exited before the compute-node relay was ready.")
        pending += line
        while "\n" in pending:
            line, pending = pending.split("\n", 1)
            line += "\n"
            line = _filter_forward_refusals(line)
            if _RELAY_MARKER in line:
                return
            _write_ssh_output(line)

        if _is_ssh_prompt(pending):
            _write_ssh_output(pending + "\n")
            pending = ""

    raise SystemExit(f"SSH relay did not become ready within {timeout} seconds.")


def _wait_for_slurm_forward(app_process, local_port, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app_exit = app_process.poll()
        if app_exit is not None:
            raise SystemExit(
                f"Remote Nawia or Slurm exited before startup (exit code {app_exit})."
            )

        try:
            with urlopen(f"http://127.0.0.1:{local_port}/", timeout=1) as response:
                if response.status < 500:
                    return
        except (OSError, URLError):
            time.sleep(0.25)

    raise SystemExit(
        f"Nawia did not become available within {timeout} seconds. "
        "Check the compute-node installation, configuration, and port."
    )


def _run_slurm(args):
    app_command = _slurm_ssh_command(args)

    try:
        app_process = subprocess.Popen(
            app_command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            encoding="utf-8",
            errors="replace",
        )
    except OSError as error:
        raise SystemExit(f"Could not start SSH: {error}") from error

    try:
        print("Requesting a Slurm compute node and starting Nawia...")
        node, username, output, _ = _read_slurm_node(app_process, args.slurm_timeout)
        print(f"Allocated compute node: {node}")
        print(
            f"Checking SSH access to {username}@{node} for the tunnel. "
            "SSH will try configured key-based methods first; if it requests a "
            "password, it is for this compute node. Password input is hidden. "
            "Verify any first-time host-key prompt before accepting it; press "
            "Ctrl+C to cancel."
        )
        _wait_for_slurm_relay(app_process, output, _SLURM_RELAY_TIMEOUT)
        output_reader = threading.Thread(
            target=_display_ssh_output, args=(output,), daemon=True
        )
        output_reader.start()

        url = f"http://127.0.0.1:{args.local_port}"
        _wait_for_slurm_forward(app_process, args.local_port, args.startup_timeout)
        print(f"Nawia is available at {url}. Keep this terminal open while using it.")
        webbrowser.open(url)
        exit_code = app_process.wait()
    finally:
        if app_process.poll() is None:
            app_process.terminate()
            app_process.wait()

    if exit_code:
        raise SystemExit(f"Remote Nawia or Slurm exited with status {exit_code}.")


def run(args):
    if not args.destination or args.destination.startswith("-"):
        raise SystemExit("Provide a valid SSH destination (for example user@server).")
    if args.startup_timeout <= 0:
        raise SystemExit("--startup-timeout must be greater than zero.")
    if getattr(args, "slurm_timeout", 600) <= 0:
        raise SystemExit("--slurm-timeout must be greater than zero.")
    if getattr(args, "slurm", False):
        _run_slurm(args)
        return

    remote_command = (
        f"nawia web_interface --port {args.remote_port} "
        "--address 127.0.0.1 --headless"
    )
    ssh_command = [
        "ssh",
        "-t",
        "-o",
        "ExitOnForwardFailure=yes",
        "-L",
        f"127.0.0.1:{args.local_port}:127.0.0.1:{args.remote_port}",
        "-p",
        str(args.ssh_port),
        args.destination,
        remote_command,
    ]

    try:
        process = subprocess.Popen(ssh_command)
    except OSError as error:
        raise SystemExit(f"Could not start SSH: {error}") from error

    url = f"http://127.0.0.1:{args.local_port}"
    try:
        print("Connecting to the remote Nawia server...")
        _wait_for_forward(process, args.local_port, args.startup_timeout)
        print(f"Nawia is available at {url}. Keep this terminal open while using it.")
        webbrowser.open(url)
        exit_code = process.wait()
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait()

    if exit_code:
        raise SystemExit(f"SSH or remote Nawia exited with status {exit_code}.")
