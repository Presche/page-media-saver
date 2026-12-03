"""Local startup UX and diagnostic behavior."""
import contextlib
import http.client
import io
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import MagicMock, patch

import app
import launch_windows
import public_network as network


class StartupTests(unittest.TestCase):
    def test_launcher_recovers_even_a_port_chosen_by_the_os(self):
        with TemporaryDirectory() as folder, patch("app.LAUNCH_PORT", Path(folder) / "workspace-port"):
            app.remember_workspace_port(8766, 35901)
            self.assertEqual(app.workspace_ports(8766), (35901, 8766, 8767, 8768, 8769))
            self.assertEqual(app.workspace_ports(65535), (65535,))
            app.LAUNCH_PORT.write_text("invalid file")
            self.assertEqual(app.workspace_ports(8766), (8766, 8767, 8768, 8769))

    def test_launcher_prefers_the_remembered_port_on_a_cold_start(self):
        arguments = ["app.py", "--open", "--lan", "--port", "8766", "--proxy", "direct"]
        with TemporaryDirectory() as folder, patch("app.LAUNCH_PORT", Path(folder) / "workspace-port"), \
             patch.object(sys, "argv", arguments), patch.dict(os.environ, clear=True), \
             patch("app.existing_workspace", return_value=None) as existing, \
             patch("app.bind_workspace", return_value=None) as bind, \
             contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            app.remember_workspace_port(8766, 8767)
            app.main()
        self.assertEqual(existing.call_args.args[0], (8767, 8766, 8768, 8769))
        self.assertEqual(bind.call_args.args[1], (8767, 8766, 8768, 8769, 0))

    def test_missing_dependencies_are_installed_in_the_project_environment(self):
        with TemporaryDirectory() as folder, patch("launch_windows.ROOT", Path(folder)):
            executable = Path(folder) / ".venv" / "Scripts/python.exe"
            executable.parent.mkdir(parents=True)
            executable.touch()
            with patch("launch_windows.ready", side_effect=[False, False, True]), \
                 patch("launch_windows.check_python", return_value=True), \
                 patch("launch_windows.subprocess.run", return_value=MagicMock(returncode=0)) as pip, \
                 contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(launch_windows.project_runner(), executable)
            command = pip.call_args.args[0]
            self.assertEqual(command[:4], [str(executable), "-m", "pip", "install"])
            self.assertEqual(command[-1], str(Path(folder) / "requirements.txt"))

    def test_connection_status_and_reuse_follow_the_actual_listener(self):
        with app.MediaServer(("127.0.0.1", 0), False) as occupied:
            self.assertIsNone(app.bind_workspace("127.0.0.1", (occupied.server_port,), False, "", ""))
            server = app.bind_workspace("127.0.0.1", (occupied.server_port, 0), True, "", "")
            self.assertIsNotNone(server)
            self.assertNotEqual(occupied.server_port, server.server_port)
        with server:
            worker = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
            worker.start()
            port = server.server_port
            def read(path, host="127.0.0.1"):
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                try:
                    conn.request("GET", path, headers={"Host": f"{host}:{port}"})
                    response = conn.getresponse()
                    return response.status, json.loads(response.read())
                finally:
                    conn.close()
            try:
                checks = {"extractors": {"yt-dlp": "1", "gallery-dl": None}, "runtimes": {"node": None, "deno": None},
                          "ffmpeg": None, "captionLanguages": ["nl"]}
                proxy = network.LocalProxy(7689)
                with patch("app.configured_proxy", return_value=proxy), patch("app.proxy_status", return_value="unreachable"), \
                     patch("app.workspace_dependencies", return_value=checks), \
                     patch("app.lan_ipv4_addresses", return_value=["192.168.1.7"]), patch("app.wifi_qr", return_value=("01",)):
                    identity = app.workspace_identity(True, "", proxy)
                    self.assertEqual(app.existing_workspace((port,), identity), port)
                    self.assertIsNone(app.existing_workspace((port,), {**identity, "version": "0.6"}))
                    status, desktop = read("/api/connection")
                    self.assertEqual(status, 200)
                    self.assertEqual(desktop["access"], "computer")
                    self.assertEqual(desktop["proxy"], "unreachable")
                    self.assertEqual(desktop["phoneLinks"], [{"url": f"http://192.168.1.7:{port}/", "qr": ["01"]}])
                    self.assertIsNone(desktop["ffmpeg"])
                    self.assertEqual(desktop["captionLanguages"], ["nl"])
                    status, phone = read("/api/connection", "192.168.1.7")
                    self.assertEqual((status, phone["access"], phone["phoneLinks"]), (200, "lan", []))
                    self.assertEqual(read("/api/instance", "192.168.1.7")[0], 404)
            finally:
                server.shutdown()
                worker.join(timeout=5)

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
