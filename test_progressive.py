"""Progressive collection through the actual HTTP API, with deterministic source timing."""
from collections import Counter
from contextlib import contextmanager
from io import BytesIO
import json
from pathlib import Path
import socket
import subprocess
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import app


class ProgressiveCollectionTest(unittest.TestCase):
    def setUp(self):
        self.server = app.MediaServer(("127.0.0.1", 0), False)
        worker = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        worker.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(worker.join)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def request(self, path, body=None, origin=None):
        headers = {"Content-Type": "application/json", "Origin": origin or self.base}
        data = json.dumps(body).encode() if body is not None else None
        return urlopen(Request(self.base + path, data=data, headers=headers), timeout=5)

    def test_saves_fast_source_while_first_source_is_still_running(self):
        blocked = threading.Event()
        first = app.Media("https://example.org/slow.jpg", "image", label="Slow")
        second = app.Media("https://example.org/fast.jpg", "image", label="Fast")
        def inspect(index, url, fragment, *, check_cancelled=None):
            if index == 1:
                if not blocked.wait(4):
                    raise TimeoutError("stalled test")
            return "Source", [first if index == 1 else second], {"index": index, "count": 1, "issues": [], "host": "example.org"}

        @contextmanager
        def media_file(item, *_args, **_kwargs):
            self.assertEqual(item, second)
            yield "fast.jpg", "image/jpeg", 4, BytesIO(b"fast")

        with patch.object(app, "inspect_source", inspect), patch.object(app, "media_file", media_file):
            with self.request("/api/collect", {"urls": [first.url, second.url], "stream": True}) as response:
                self.assertEqual(response.headers.get_content_type(), "application/x-ndjson")
                try:
                    initial = json.loads(response.readline())
                    self.assertFalse(initial["done"])
                    self.assertEqual((initial["sourceCount"], initial["completedSources"]), (2, 1))
                    self.assertEqual([s["index"] for s in initial["sources"]], [2])
                    self.assertEqual([(m["id"], m["name"]) for m in initial["items"]], [(0, "Fast")])
                    scan = initial["scan"]
                    original_snapshot = self.server.scans.get(scan)
                    with self.request(f"/api/prepare/{scan}/0", {"format": 0}) as prepared:
                        ticket = json.load(prepared)["ticket"]
                    for _ in range(50):
                        with self.request(ticket) as state:
                            ready = json.load(state)
                        if ready["state"] == "ready":
                            break
                        time.sleep(.01)
                    with self.request(ready["url"]) as downloaded:
                        self.assertEqual(downloaded.read(), b"fast")
                    with self.request(ticket, {}):
                        pass
                finally:
                    blocked.set()
                final = json.loads(response.readline())
                self.assertEqual(response.read(), b"")
                self.assertTrue(final["done"])
                self.assertEqual(final["scan"], scan)
                self.assertEqual(final["completedSources"], 2)
                self.assertEqual([m["name"] for m in final["items"]], ["Fast", "Slow"])
                self.assertEqual([m["id"] for m in final["items"]], [0, 1])
                self.assertEqual([s["index"] for s in final["sources"]], [1, 2])
                self.assertEqual(original_snapshot, (second,))
                self.assertEqual(self.server.scans.get(scan), (second, first))

    def test_fair_cap_for_bulk_and_progressive_and_prioritizes_subtitles(self):
        def inspect(index, url, fragment, *, check_cancelled=None):
            video = app.Media(url + "/movie.mp4", "video", label=f"Video {index}")
            items = [video]
            if index == 1:
                items += [app.Media(url + f"/{i}.vtt", "subtitle", automatic=True) for i in range(100)]
                items += [app.Media(url + "/authored.vtt", "subtitle", label="Manual"),
                          app.Media(url + "/cover.jpg", "image", purpose="cover")]
            return "Page", items, {"index": index, "count": len(items), "issues": [], "host": "example.org"}

        urls = [f"https://example.org/{i}" for i in range(8)]
        with patch.object(app, "inspect_source", inspect):
            for streamed in (False, True):
                with self.subTest(stream=streamed), self.request("/api/collect", {"urls": urls, "stream": streamed}) as response:
                    if streamed:
                        events = [json.loads(line) for line in response]
                        self.assertTrue(events[-1]["done"])
                        for before, after in zip(events, events[1:]):
                            self.assertEqual(before["items"], after["items"][:len(before["items"])])
                        data = events[-1]
                    else:
                        data = json.load(response)
                    counts = Counter(item["kind"] for item in data["items"])
                    self.assertEqual(data["total"], 110)
                    self.assertEqual(len(data["items"]), 100)
                    self.assertEqual(counts["video"], 8)
                    self.assertIn("Manual", [m["name"] for m in data["items"]])
                    self.assertIn("cover", [m["purpose"] for m in data["items"]])

    def test_empty_failures_duplicates_and_guards(self):
        with self.request("/api/collect", {"urls": ["invalid"], "stream": True}) as response:
            events = [json.loads(line) for line in response]
        self.assertEqual(len(events), 1)
        self.assertTrue(events[0]["done"])
        self.assertIsNone(events[0]["scan"])
        self.assertEqual(events[0]["sources"][0]["issues"], [{"error": "invalid_url"}])
        with patch.object(app, "inspect_source", side_effect=OSError("example")) as inspector:
            url = "https://example.org/a"
            with self.request("/api/collect", {"urls": [url, url, "bad"], "stream": True}) as response:
                final = [json.loads(line) for line in response][-1]
            self.assertTrue(final["done"])
            self.assertEqual((final["sourceCount"], final["completedSources"]), (2, 2))
            self.assertEqual([s["index"] for s in final["sources"]], [1, 3])
            inspector.assert_called_once()
        with self.assertRaises(HTTPError) as error:
            self.request("/api/collect", {"urls": [url], "stream": True}, "http://example.org")
        self.assertEqual(error.exception.code, 403)
        for _ in range(2):
            self.server.collections.acquire()
            self.addCleanup(self.server.collections.release)
        with self.assertRaises(HTTPError) as error:
            self.request("/api/collect", {"urls": [url], "stream": True})
        self.assertEqual(error.exception.code, 503)
        self.assertEqual(json.load(error.exception)["error"], "collection_busy")

    def test_two_full_galleries_share_display_limit(self):
        def inspect(index, url, fragment, *, check_cancelled=None):
            images = [app.Media(url + f"/{i}.jpg", "image", label=str(index)) for i in range(100)]
            return "Gallery", images, {"index": index, "host": "example.org", "count": len(images), "issues": []}
        with patch.object(app, "inspect_source", inspect):
            for streaming in (True, False):
                with self.request("/api/collect", {"urls": ["https://example.org/a", "https://example.org/b"],
                                                    "stream": streaming}) as response:
                    data = [json.loads(line) for line in response][-1] if streaming else json.load(response)
                    self.assertEqual(data["total"], 200)
                    self.assertEqual(Counter(m["name"] for m in data["items"]), {"1": 50, "2": 50})

    def test_closing_two_streams_immediately_admits_a_new_scan_and_cancels_providers(self):
        slow = [f"https://example.org/slow{i}" for i in range(2)]
        started = {url: threading.Event() for url in slow}
        processes = {}
        popen = subprocess.Popen

        def launch(command, **options):
            process = popen(command, **options)
            if command[-1] in started:
                processes[command[-1]] = process
                started[command[-1]].set()
            return process

        with TemporaryDirectory() as directory:
            worker = Path(directory, "worker.py")
            worker.write_text(
                "import sys, time\nif '/slow' in sys.argv[1]: time.sleep(30)\n"
                """print('{"items":[{"url":"https://example.org/fast.jpg","kind":"image","suffix":"jpg"}]}')""",
                encoding="utf-8")
            with patch.object(app.providers, "WORKER", worker), patch.object(subprocess, "Popen", launch):
                responses = []
                try:
                    for url in slow:
                        responses.append(self.request("/api/collect", {"urls": [url], "stream": True}))
                        self.assertTrue(started[url].wait(2))
                    for response in responses:
                        response.close()
                    with self.request("/api/collect", {"urls": ["https://example.org/fast"], "stream": True}) as fresh:
                        event = json.loads(fresh.readline())
                        self.assertTrue(event["done"])
                        self.assertEqual(len(event["items"]), 1)
                    for process in processes.values():
                        self.assertNotEqual(process.wait(timeout=2), 0)
                finally:
                    for response in responses:
                        response.close()
                    for process in processes.values():
                        if process.poll() is None:
                            process.kill()
                            process.wait()

    def test_client_can_half_close_request_and_still_read_entire_response(self):
        blocked = threading.Event()

        def inspect(index, url, fragment, *, check_cancelled=None):
            blocked.wait(2)
            check_cancelled()
            return "Ready", [], {"index": index, "host": "example.org", "count": 0, "issues": []}

        body = json.dumps({"urls": ["https://example.org/a"], "stream": True}).encode()
        with patch.object(app, "inspect_source", inspect), socket.create_connection(self.server.server_address, 3) as client:
            client.sendall((f"POST /api/collect HTTP/1.0\r\nHost: 127.0.0.1:{self.server.server_port}\r\n"
                            f"Origin: {self.base}\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n").encode() + body)
            client.shutdown(socket.SHUT_WR)
            with client.makefile("rb") as response:
                self.assertIn(b"200", response.readline())
                while response.readline().strip():
                    pass
                try:
                    self.assertEqual(response.read(1), b" ")
                finally:
                    blocked.set()
                self.assertTrue(json.loads(response.readline())["done"])

    def test_abandoned_blocking_sources_are_bounded_and_queued_sources_are_skipped(self):
        entered = []
        lock = threading.Lock()
        initial_started = threading.Event()
        fresh_started = threading.Event()
        unblock = threading.Event()

        def inspect(index, url, fragment, *, check_cancelled=None):
            if url.endswith("/new"):
                fresh_started.set()
            else:
                with lock:
                    entered.append(url)
                    if len(entered) == app.SOURCE_CONCURRENCY:
                        initial_started.set()
                unblock.wait(4)
            return "Ready", [], {"index": index, "host": "example.org", "count": 0, "issues": []}

        with patch.object(app, "inspect_source", inspect):
            try:
                scans = [self.request("/api/collect", {"urls": [f"https://example.org/{group}/{i}" for i in range(8)],
                                                       "stream": True}) for group in ("a", "b")]
                self.assertTrue(initial_started.wait(2))
                for response in scans:
                    response.close()
                # Collection admission returns immediately even though all eight origin reads are still blocked.
                with self.request("/api/collect", {"urls": ["https://example.org/new"], "stream": True}) as fresh:
                    self.assertFalse(fresh_started.wait(.15))
                    unblock.set()
                    self.assertTrue(json.loads(fresh.readline())["done"])
                self.assertTrue(fresh_started.is_set())
                self.assertEqual(len(entered), app.SOURCE_CONCURRENCY)
            finally:
                unblock.set()

    def test_disconnect_unpins_but_preserves_issued_scan_for_active_downloads(self):
        handler = object.__new__(app.MediaHandler)
        handler.server = self.server
        handler.start_response = lambda *args: None
        received = []
        class Disconnect:
            def write(self, line):
                received.append(json.loads(line))
                raise ConnectionResetError()
        handler.wfile = Disconnect()
        with patch.object(app, "inspect_source", return_value=(
                "Page", [app.Media("https://example.org/a.jpg", "image")], {"index": 1, "count": 1, "issues": []})):
            with self.assertRaises(ConnectionResetError):
                handler.stream_collection(["https://example.org/page"], {})
        token = received[0]["scan"]
        self.assertEqual(len(self.server.scans.get(token)), 1)
        self.assertNotIn(token, self.server.scans.pinned)

    def test_active_token_survives_cache_turnover(self):
        scans = app.Scans()
        token = scans.put(("fast",), active=True)
        for i in range(50):
            scans.put((i,))
        old = scans.get(token)
        scans.extend(token, ("next",))
        self.assertEqual(old, ("fast",))
        self.assertEqual(scans.get(token), ("fast", "next"))
        scans.finish(token)
        self.assertNotIn(token, scans.pinned)
