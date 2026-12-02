import io
import queue
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from nawia.commands import connect, web_interface


class ConnectCommandTests(unittest.TestCase):
    def test_builds_single_slurm_ssh_with_local_forward(self):
        args = SimpleNamespace(
            destination="researcher@pier23.cent1.uw.edu.pl",
            ssh_port=22,
            local_port=8501,
            remote_port=8502,
            startup_timeout=60,
            slurm_timeout=600,
            ssh_verbose=False,
        )

        command = connect._slurm_ssh_command(args)

        self.assertEqual(
            command[:8],
            [
                "ssh",
                "-tt",
                "-o",
                "ExitOnForwardFailure=yes",
                "-L",
                "127.0.0.1:8501:127.0.0.1:8503",
                "-p",
                "22",
            ],
        )
        self.assertEqual(command[8], "researcher@pier23.cent1.uw.edu.pl")
        self.assertIn("srun -N1 -c1 --mem=1G --input=none", command[9])
        self.assertIn("bash -lc", command[9])
        self.assertIn("ssh -v -E", command[9])
        self.assertIn('"$node_user@$node"', command[9])
        self.assertIn("ConnectTimeout=60", command[9])
        self.assertIn("deadline=$((SECONDS + 300))", command[9])
        self.assertIn("__NAWIA_RELAY_READY__", command[9])
        self.assertLess(
            command[9].index("__NAWIA_RELAY_READY__"),
            command[9].index('tail -n +1 -f "$app_log"'),
        )

    def test_adds_local_ssh_diagnostics_when_requested(self):
        args = SimpleNamespace(
            destination="researcher@pier23.cent1.uw.edu.pl",
            ssh_port=22,
            local_port=8501,
            remote_port=8502,
            startup_timeout=60,
            slurm_timeout=600,
            ssh_verbose=True,
        )

        command = connect._slurm_ssh_command(args)

        self.assertEqual(command[0:3], ["ssh", "-v", "-tt"])
        self.assertIn('tail -n +1 -f "$ssh_log"', command[-1])

    def test_waits_for_streamlit_http_response_before_reporting_ready(self):
        app_process = Mock()
        app_process.poll.return_value = None
        response = Mock()
        response.status = 200

        with patch("nawia.commands.connect.urlopen") as open_url:
            open_url.return_value.__enter__.return_value = response
            connect._wait_for_slurm_forward(app_process, 8501, 1)

        open_url.assert_called_once_with("http://127.0.0.1:8501/", timeout=1)

    def test_reads_slurm_node_details_from_startup_marker(self):
        process = SimpleNamespace(
            stdout=io.StringIO(
                "srun allocated node\n"
                "fleotta@pier23.cent1.uw.edu.pl's password: "
                "Remaining login banner\n"
                "__NAWIA_NODE__ant009\tfleotta\n"
            ),
            poll=lambda: None,
        )

        displayed = io.StringIO()
        with patch("nawia.commands.connect.sys.stdout", displayed):
            node, username, _, reader = connect._read_slurm_node(process, 2)

        reader.join(timeout=2)
        self.assertEqual((node, username), ("ant009", "fleotta"))
        self.assertIn(
            "fleotta@pier23.cent1.uw.edu.pl's password: \n"
            "Remaining login banner\n",
            displayed.getvalue(),
        )

    def test_waits_for_slurm_relay_ready_marker(self):
        process = Mock()
        process.poll.return_value = None
        output = queue.Queue()
        for character in "fleotta@ant009's password: ":
            output.put(character)
        output.put("channel 2: open failed: connect failed: Connection refused\n")
        output.put("channel 3: open failed: connect failed: Connection refused\n")
        output.put("waiting for SSH\n")
        output.put("__NAWIA_RELAY_READY__\n")
        displayed = io.StringIO()

        with patch("nawia.commands.connect.sys.stdout", displayed):
            connect._wait_for_slurm_relay(process, output, 1)
        self.assertEqual(
            displayed.getvalue(),
            "fleotta@ant009's password: \nwaiting for SSH\n",
        )

    def test_slurm_relay_reports_ssh_exit_before_ready(self):
        process = Mock()
        process.poll.return_value = 255
        output = queue.Queue()
        output.put(None)

        with self.assertRaisesRegex(SystemExit, "SSH exited before"):
            connect._wait_for_slurm_relay(process, output, 1)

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
