import subprocess
import os
import sys

def add_parser(subparsers):
    parser = subparsers.add_parser("web_interface", help="Launch the Streamlit web interface")
    parser.add_argument("--port", type=int, default=8501, help="Local port for the web interface")
    parser.add_argument("--address", help="Address for Streamlit to bind to")
    parser.add_argument("--headless", action="store_true", help="Do not open a browser on the server")
    parser.set_defaults(func = run)

def run(args):
    app_path = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "app_streamlit.py")
    )
    repository_root = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..")
    )
    
    print("Launching Nawia Web Interface...")
    environment = os.environ.copy()
    python_path = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = (
        repository_root
        if not python_path
        else repository_root + os.pathsep + python_path
    )
    command = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        app_path,
        "--server.port",
        str(args.port),
    ]
    if args.address:
        command.extend(["--server.address", args.address])
    if args.headless:
        command.append("--server.headless=true")
    result = subprocess.run(command, env=environment)
    if result.returncode:
        raise SystemExit(result.returncode)