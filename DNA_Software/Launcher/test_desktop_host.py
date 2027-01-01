"""Linux desktop window stays on the loopback workspace and does not use a browser."""

import shutil, tempfile, unittest
from pathlib import Path
from unittest.mock import Mock
import desktop_host


class DesktopHostTests(unittest.TestCase):
    def test_embedded_command_owns_the_service_without_a_browser(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        info = Path(folder.name) / "service.json"
        command = desktop_host.embedded_command(info, "python3")
        self.assertEqual(command[0], "python3")
        self.assertTrue(command[1].endswith("family.py"))
        self.assertEqual(command[2:], ["--embedded", str(info)])
        self.assertNotIn("--headless", command)

    def test_workspace_url_is_only_the_local_app(self):
        self.assertEqual(
            desktop_host.workspace_url("http://127.0.0.1:43123"),
            "http://127.0.0.1:43123/app",
        )
        self.assertEqual(
            desktop_host.workspace_url("http://127.0.0.1:43123/"),
            "http://127.0.0.1:43123/app",
        )

    def test_workspace_url_rejects_anything_except_loopback(self):
        for url in (
            "http://localhost:9/app",
            "https://127.0.0.1:9/app",
            "http://127.0.0.1/app",
            "http://10.0.2.2:9/app",
            "http://user:secret@127.0.0.1:9/app",
            "file:///tmp/app.html",
        ):
            with self.assertRaises(ValueError):
                desktop_host.workspace_url(url)

    def test_desktop_filter_accepts_only_the_exact_loopback_origin(self):
        origin = "http://127.0.0.1:43123/app"
        self.assertTrue(desktop_host.allowed_workspace_uri(origin + "#jobs", origin))
        self.assertTrue(desktop_host.allowed_workspace_uri("about:srcdoc", origin))
        for candidate in (
            "http://127.0.0.1:43124/app",
            "https://example.org/",
            "file:///tmp/private",
            "http://127.0.0.1:43123@example.org/",
        ):
            self.assertFalse(desktop_host.allowed_workspace_uri(candidate, origin))
        rules = desktop_host.content_filter_rules(origin)
        self.assertEqual(rules[0]["action"]["type"], "block")
        self.assertIn("wss?", rules[0]["trigger"]["url-filter"])
        self.assertIn(":43123/", rules[1]["trigger"]["url-filter"])

    def test_large_service_stderr_does_not_block_and_tail_is_bounded(self):
        import subprocess
        import sys

        process = subprocess.Popen(
            [sys.executable, "-c", "import os;os.write(2,b'x'*1048576+b'finished')"],
            stderr=subprocess.PIPE,
        )
        thread = desktop_host.drain_service_stderr(process)
        try:
            self.assertEqual(process.wait(timeout=10), 0)
            thread.join(2)
            self.assertFalse(thread.is_alive())
            tail = b"".join(process._dna_stderr_tail)
            self.assertLessEqual(len(tail), 32 * 4096)
            self.assertTrue(tail.endswith(b"finished"))
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            process.stderr.close()

    def test_shutdown_escalates_for_an_unresponsive_embedded_service(self):
        import subprocess

        process = Mock()
        process.wait.side_effect = [
            subprocess.TimeoutExpired("synthetic service", 8),
            subprocess.TimeoutExpired("synthetic service", 5),
            0,
        ]
        desktop_host._stop_service(process)
        process.stdin.close.assert_called_once()
        process.terminate.assert_called_once()
        process.kill.assert_called_once()
        self.assertEqual(process.wait.call_count, 3)

    def test_wait_for_service_reads_the_ready_file(self):
        folder = Path(tempfile.mkdtemp())
        info = folder / "service.json"
        try:
            info.write_text('{"url": "http://127.0.0.1:9"}', encoding="utf-8")
            process = Mock()
            process.poll.return_value = None
            self.assertEqual(
                desktop_host.wait_for_service(info, process, timeout=1),
                {"url": "http://127.0.0.1:9"},
            )
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def test_wait_for_service_reports_a_startup_failure(self):
        process = Mock()
        process.poll.return_value = 1
        process.stderr.read.return_value = b"already running"
        with self.assertRaises(RuntimeError) as error:
            desktop_host.wait_for_service(
                Path("/no/such/service.json"), process, timeout=1
            )
        self.assertIn("already running", str(error.exception))


if __name__ == "__main__":
    unittest.main()
