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


def _slurm_start_command(remote_port):
    node_report = (
        f"printf '{_NODE_MARKER}%s\\t%s\\n' "
        '"$(hostname -f 2>/dev/null || hostname)" "$(id -un)"; '
    )
    start_app = (
        f"exec nawia web_interface --port {remote_port} "
        "--address 127.0.0.1 --headless"
    )
    node_script = node_report + start_app
    return "srun -N1 -c1 --mem=1G --pty bash -lic " + shlex.quote(node_script)


def _slurm_tunnel_command(args, node, username):
    relay_port = args.remote_port + 1 if args.remote_port < 65535 else args.remote_port - 1
    inner_ssh = [
        "ssh",
        "-N",
        "-o",
        "ExitOnForwardFailure=yes",
        "-o",
        "ConnectTimeout=15",
        "-L",
        f"127.0.0.1:{relay_port}:127.0.0.1:{args.remote_port}",
        f"{username}@{node}",
    ]
    if getattr(args, "ssh_verbose", False):
        inner_ssh.insert(1, "-v")

    command = [
        "ssh",
        "-tt",
        "-o",
        "ExitOnForwardFailure=yes",
        "-o",
        "ConnectTimeout=15",
        "-L",
        f"127.0.0.1:{args.local_port}:127.0.0.1:{relay_port}",
        "-p",
        str(args.ssh_port),
        args.destination,
        " ".join(shlex.quote(argument) for argument in inner_ssh),
    ]
    if getattr(args, "ssh_verbose", False):
        command.insert(1, "-v")
    return command


def _read_slurm_node(process, timeout):
    output = queue.Queue()

    def collect_output():
        try:
            for line in process.stdout:
                output.put(line)
        finally:
            output.put(None)

    reader = threading.Thread(target=collect_output, daemon=True)
    reader.start()
    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:
        if process.poll() is not None and output.empty():
            raise SystemExit("SSH or Slurm exited before a compute node was allocated.")

        try:
            line = output.get(timeout=min(0.25, max(0, deadline - time.monotonic())))
        except queue.Empty:
            continue

        if line is None:
            raise SystemExit("SSH or Slurm exited before a compute node was allocated.")

        match = re.search(
            rf"{_NODE_MARKER}([A-Za-z0-9._-]+)\s+([A-Za-z0-9._-]+)",
            line,
        )
        if match:
            return match.group(1), match.group(2), output, reader

        sys.stdout.write(line)
        sys.stdout.flush()

    raise SystemExit(
        f"Slurm did not allocate a compute node within {timeout} seconds."
    )


def _display_ssh_output(output):
    for line in iter(output.get, None):
        sys.stdout.write(line)
        sys.stdout.flush()


def _wait_for_slurm_forward(app_process, tunnel_process, local_port, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app_exit = app_process.poll()
        if app_exit is not None:
            raise SystemExit(
                f"Remote Nawia or Slurm exited before startup (exit code {app_exit})."
            )
        tunnel_exit = tunnel_process.poll()
        if tunnel_exit is not None:
            raise SystemExit(
                f"SSH tunnel exited before Nawia became available (exit code {tunnel_exit})."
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
    remote_command = _slurm_start_command(args.remote_port)
    app_command = [
        "ssh",
        "-n",
        "-tt",
        "-o",
        "ExitOnForwardFailure=yes",
        "-p",
        str(args.ssh_port),
        args.destination,
        remote_command,
    ]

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

    tunnel_process = None
    app_exit = None
    tunnel_exit = None
    try:
        print("Requesting a Slurm compute node and starting Nawia...")
        node, username, output, _ = _read_slurm_node(app_process, args.slurm_timeout)
        print(f"Allocated compute node: {node}")
        output_reader = threading.Thread(
            target=_display_ssh_output, args=(output,), daemon=True
        )
        output_reader.start()

        print(
            "Opening the SSH tunnel through the login server. "
            "Enter your pier23 password again if prompted. On first connection, "
            "verify the compute-node SSH host key before accepting it."
        )
        tunnel_command = _slurm_tunnel_command(args, node, username)
        try:
            tunnel_process = subprocess.Popen(tunnel_command)
        except OSError as error:
            raise SystemExit(f"Could not start SSH tunnel: {error}") from error

        url = f"http://127.0.0.1:{args.local_port}"
        _wait_for_slurm_forward(
            app_process,
            tunnel_process,
            args.local_port,
            args.startup_timeout,
        )
        print(f"Nawia is available at {url}. Keep this terminal open while using it.")
        webbrowser.open(url)

        while app_process.poll() is None and tunnel_process.poll() is None:
            time.sleep(0.25)
        app_exit = app_process.poll()
        tunnel_exit = tunnel_process.poll()
    finally:
        for process in (tunnel_process, app_process):
            if process is not None and process.poll() is None:
                process.terminate()
                process.wait()

    if app_exit:
        raise SystemExit(f"Remote Nawia or Slurm exited with status {app_exit}.")
    if tunnel_exit:
        raise SystemExit(f"SSH tunnel exited with status {tunnel_exit}.")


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
