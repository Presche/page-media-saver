"""Local startup UX and diagnostic behavior."""
import contextlib
import http.client
import io
import os
from pathlib import Path
import re
import subprocess
import sys
import unittest
from unittest.mock import MagicMock, patch

import app


class StartupTests(unittest.TestCase):
    def test_addresses_are_suitable_for_lan_mode(self):
        route = MagicMock()
        route.return_value.__enter__.return_value.getsockname.return_value = ("192.168.1.7", 40000)
        candidates = ["127.0.0.1", "192.168.1.7", "172.20.0.4", "0.0.0.0", "169.254.4.1", "8.8.8.8"]
        records = [(None, None, None, "", (host, 0)) for host in candidates]
        with patch("app.socket.socket", route), patch("app.socket.getaddrinfo", return_value=records):
            self.assertEqual(app.lan_ipv4_addresses(), ["192.168.1.7", "172.20.0.4"])

    def test_offline_interface_lookup(self):
        with patch("app.socket.socket", side_effect=OSError), patch("app.socket.getaddrinfo", side_effect=OSError):
            self.assertEqual(app.lan_ipv4_addresses(), [])

    def test_auto_proxy_falls_back_strict_system_does_not(self):
        with patch("app.parse_proxy", side_effect=ValueError):
            self.assertIsNone(app.startup_proxy("auto"))
            with self.assertRaises(ValueError):
                app.startup_proxy("system")
        with patch("app.parse_proxy", return_value="system proxy") as parse:
            self.assertEqual(app.startup_proxy("auto"), "system proxy")
        parse.assert_called_once_with("system")

    def test_doctor_does_not_bind_port_and_reports_missing_dependencies(self):
        with patch.object(sys, "argv", ["app.py", "--doctor"]), patch.dict(os.environ, clear=True), \
             patch("app.extractor_versions", return_value={"yt-dlp": None, "gallery-dl": "1.32"}), \
             patch("app.MediaServer") as server, contextlib.redirect_stdout(io.StringIO()) as output, \
             self.assertRaises(SystemExit) as exit:
            app.main()
        self.assertEqual(exit.exception.code, 1)
        server.assert_not_called()
        for text in ["gallery-dl: 1.32", "yt-dlp: not available", "-m pip install", "Outbound route: direct"]:
            self.assertIn(text, output.getvalue())

    def test_doctor_identifies_closed_proxy_port(self):
        with patch("app.extractor_versions", return_value={"yt-dlp": "1", "gallery-dl": "2"}), \
             patch("app.socket.create_connection", side_effect=ConnectionRefusedError), \
             contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertFalse(app.print_diagnostics(app.parse_proxy("http://127.0.0.1:7654"), "explicit"))
        self.assertIn("Local proxy port: unreachable", output.getvalue())

    def test_invalid_proxy_diagnostic_does_not_echo_secrets(self):
        with patch.object(sys, "argv", ["app.py", "--doctor", "--proxy", "http://private:secret@localhost:8080"]), \
             contextlib.redirect_stderr(io.StringIO()) as errors, self.assertRaises(SystemExit):
            app.main()
        self.assertNotIn("secret", errors.getvalue())

    def test_real_http_server_and_occupied_port(self):
        script = str(Path(app.__file__).resolve())
        env = os.environ.copy()
        env.pop(app.PROXY_ENV, None)
        proc = subprocess.Popen([sys.executable, script, "--port", "0", "--lan"], env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        try:
            first = proc.stdout.readline()
            port = int(re.search(r"http://127[.]0[.]0[.]1:(\d+)", first)[1])
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            try:
                conn.request("GET", "/")
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                self.assertIn(b"Page Media Saver", response.read())
            finally:
                conn.close()
            duplicate = subprocess.run([sys.executable, script, "--port", str(port)], env=env,
                                       capture_output=True, text=True, timeout=10)
            self.assertNotEqual(duplicate.returncode, 0)
            self.assertIn("unavailable", duplicate.stderr)
        finally:
            proc.terminate()
            proc.communicate(timeout=10)


if __name__ == "__main__":
    unittest.main()
