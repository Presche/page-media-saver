"""Local startup UX and diagnostic behavior."""
import contextlib
import http.client
import io
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import unittest
from unittest.mock import MagicMock, patch

import app
import public_network as network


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

    def test_only_auto_mode_recovers_a_saved_proxy(self):
        local = network.LocalProxy(7689)
        with patch("app.recover_fake_ip_proxy", return_value=local) as recover:
            with patch("app.parse_proxy", side_effect=ValueError):
                self.assertEqual(app.startup_proxy("auto"), local)
                with self.assertRaises(ValueError):
                    app.startup_proxy("system")
            recover.assert_called_once_with()
            recover.reset_mock()
            with patch("app.parse_proxy", return_value=local):
                self.assertEqual(app.startup_proxy("auto"), local)
                self.assertEqual(app.startup_proxy("system"), local)
            self.assertIsNone(app.startup_proxy("direct"))
            recover.assert_not_called()

    def test_saved_windows_http_candidates(self):
        registry = MagicMock()
        def read_value(_key, name):
            if name == "ProxyServer":
                return registry_value, 1
            if name == "ProxyEnable":
                return 0, 4
            raise FileNotFoundError(name)

        registry.QueryValueEx.side_effect = read_value
        samples = [
            ("127.0.0.1:7689", [7689]),
            ("http=127.0.0.1:7689;https=localhost:7780;socks=127.0.0.1:7781", [7780, 7689]),
            ("https=127.0.0.1:7780;http=localhost:7780", [7780]),
            ("http=10.0.0.1:7689;socks=127.0.0.1:1080", []),
        ]
        with patch.dict(sys.modules, {"winreg": registry}), patch.object(network.os, "name", "nt"):
            for registry_value, ports in samples:
                with self.subTest(value=registry_value):
                    self.assertEqual(network.saved_windows_proxies(), tuple(network.LocalProxy(p) for p in ports))

    def test_fake_ip_recovery_probes_saved_candidates_with_connect(self):
        candidates = (network.LocalProxy(7689), network.LocalProxy(7780))
        answers = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("198.19.22.3", 443))]
        with patch.object(network, "saved_windows_proxies", return_value=candidates), \
             patch.object(socket, "getaddrinfo", return_value=answers) as lookup, patch.object(socket, "socket"), \
             patch.object(network.LocalProxy, "tunnel", autospec=True, side_effect=[ConnectionRefusedError(), None]) as tunnel:
            self.assertEqual(network.recover_fake_ip_proxy(), candidates[1])
        self.assertEqual(lookup.call_args.args[0], network.DNS_HOST)
        self.assertEqual([entry.args[0] for entry in tunnel.call_args_list], list(candidates))
        self.assertTrue(all(entry.args[2] == (network.DNS_ADDRESS, 443) for entry in tunnel.call_args_list))

    def test_fake_ip_recovery_declines_unrelated_dns_or_rejected_proxy(self):
        proxy = network.LocalProxy(7689)
        with patch.object(network, "saved_windows_proxies", return_value=(proxy,)):
            for ip in ("9.9.9.9", "192.168.1.1", "127.0.0.1", None):
                answers = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443))] if ip else []
                with self.subTest(ip=ip), patch.object(socket, "getaddrinfo", return_value=answers,
                        side_effect=socket.gaierror() if ip is None else None), patch.object(socket, "socket") as dial:
                    self.assertIsNone(network.recover_fake_ip_proxy())
                    dial.assert_not_called()

            fake = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("198.18.0.5", 443))]
            for failure in [ConnectionRefusedError(), network.ProxyError("proxy_failed")]:
                with self.subTest(failure=failure), patch.object(socket, "getaddrinfo", return_value=fake), \
                     patch.object(socket, "socket"), patch.object(network.LocalProxy, "tunnel", side_effect=failure):
                    self.assertIsNone(network.recover_fake_ip_proxy())

    def test_doctor_does_not_bind_port_and_reports_missing_dependencies(self):
        with patch.object(sys, "argv", ["app.py", "--doctor", "--proxy", "direct"]), patch.dict(os.environ, clear=True), \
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
