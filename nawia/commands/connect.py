import argparse
import socket
import subprocess
import time
import webbrowser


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


def run(args):
    if not args.destination or args.destination.startswith("-"):
        raise SystemExit("Provide a valid SSH destination (for example user@server).")
    if args.startup_timeout <= 0:
        raise SystemExit("--startup-timeout must be greater than zero.")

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
