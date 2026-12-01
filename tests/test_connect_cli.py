import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from nawia.commands import connect, web_interface


class ConnectCommandTests(unittest.TestCase):
    def test_builds_ssh_forward_and_opens_local_web_interface(self):
        process = Mock()
        process.poll.return_value = 0
        process.wait.return_value = 0
        args = SimpleNamespace(
            destination="nawia-server",
            ssh_port=2222,
            local_port=8502,
            remote_port=8501,
            startup_timeout=60,
        )

        with (
            patch("nawia.commands.connect.subprocess.Popen", return_value=process) as popen,
            patch("nawia.commands.connect._wait_for_forward") as wait_for_forward,
            patch("nawia.commands.connect.webbrowser.open") as open_browser,
        ):
            connect.run(args)

        popen.assert_called_once_with(
            [
                "ssh",
                "-t",
                "-o",
                "ExitOnForwardFailure=yes",
                "-L",
                "127.0.0.1:8502:127.0.0.1:8501",
                "-p",
                "2222",
                "nawia-server",
                "nawia web_interface --port 8501 --address 127.0.0.1 --headless",
            ]
        )
        wait_for_forward.assert_called_once_with(process, 8502, 60)
        open_browser.assert_called_once_with("http://127.0.0.1:8502")
        process.wait.assert_called_once_with()

    def test_wait_stops_if_ssh_exits_before_startup(self):
        process = Mock()
        process.poll.return_value = 255

        with self.assertRaisesRegex(SystemExit, "exit code 255"):
            connect._wait_for_forward(process, 8501, 60)

    def test_run_terminates_ssh_if_remote_web_startup_fails(self):
        process = Mock()
        process.poll.return_value = None
        args = SimpleNamespace(
            destination="nawia-server",
            ssh_port=22,
            local_port=8501,
            remote_port=8501,
            startup_timeout=60,
        )

        with (
            patch("nawia.commands.connect.subprocess.Popen", return_value=process),
            patch(
                "nawia.commands.connect._wait_for_forward",
                side_effect=SystemExit("startup failed"),
            ),
            self.assertRaisesRegex(SystemExit, "startup failed"),
        ):
            connect.run(args)

        process.terminate.assert_called_once_with()
        process.wait.assert_called_once_with()

    def test_web_interface_forwards_headless_and_bind_options_to_streamlit(self):
        args = SimpleNamespace(port=8502, address="127.0.0.1", headless=True)
        result = SimpleNamespace(returncode=0)

        with patch("nawia.commands.web_interface.subprocess.run", return_value=result) as run:
            web_interface.run(args)

        command = run.call_args.args[0]
        self.assertIn("--server.port", command)
        self.assertIn("8502", command)
        self.assertIn("--server.address", command)
        self.assertIn("127.0.0.1", command)
        self.assertIn("--server.headless=true", command)

    def test_web_interface_reports_streamlit_failure(self):
        args = SimpleNamespace(port=8501, address=None, headless=False)
        result = SimpleNamespace(returncode=1)

        with (
            patch("nawia.commands.web_interface.subprocess.run", return_value=result),
            self.assertRaisesRegex(SystemExit, "1"),
        ):
            web_interface.run(args)


if __name__ == "__main__":
    unittest.main()
