"""Test the app's download task API against controlled origin responses."""
from contextlib import contextmanager
from http.client import HTTPResponse
import json
import secrets
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

import app
from test_app import MemorySocket


class RecoverableDownloadsTest(unittest.TestCase):
    def setUp(self):
        self.server = app.MediaServer(("127.0.0.1", 0), False)
        worker = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        worker.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(worker.join)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.client = build_opener(ProxyHandler({}))
        self.task = secrets.token_urlsafe(16)
        self.ticket = "/api/prepared/" + self.task
        self.source = "https://example.com/sample.mp4"
        self.scan = self.server.scans.put([app.Media(self.source, "video", suffix="mp4")])

    def request(self, path, body=None, **headers):
        data = json.dumps(body).encode() if body is not None else None
        headers = {"Content-Type": "application/json", "Origin": self.base, **headers}
        return self.client.open(Request(self.base + path, data=data, headers=headers), timeout=6)

    def start(self, variant=0):
        with self.request(f"/api/prepare/{self.scan}/0", {"task": self.task, "format": variant}) as response:
            self.assertEqual(response.status, 202)
            self.assertEqual(json.load(response)["ticket"], self.ticket)

    def wait_for(self, state):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                with self.request(self.ticket) as response:
                    progress = json.load(response)
            except HTTPError as error:
                with error:
                    progress = {"state": "failed", **json.load(error)}
            if progress["state"] == state:
                return progress
            time.sleep(0.01)
        self.fail(f"Expected {state}, got {progress}")

    def exercise_retry(self, *, replaces_source):
        first = b"this is the first MP4 data"
        second = b"new!" + first[4:] if replaces_source else first
        split = 10
        connected = False
        calls = []
        real_fetch = app.fetch_media

        def no_inline_retry(*args, **options):
            return real_fetch(*args, **{**options, "read_retries": 0})

        @contextmanager
        def origin(url, headers):
            self.assertEqual(self.source, url)
            calls.append(dict(headers))
            tag = '"new"' if connected and replaces_source else '"old"'
            if not connected:
                span = f"200 OK\r\nContent-Length: {len(first)}"
                data = first[:split]
            elif headers.get("If-Range") == tag:
                span = (f"206 Partial\r\nContent-Range: bytes {split}-{len(second) - 1}/{len(second)}"
                        f"\r\nContent-Length: {len(second) - split}")
                data = second[split:]
            else:
                span = f"200 OK\r\nContent-Length: {len(second)}"
                data = second
            http = f"HTTP/1.1 {span}\r\nContent-Type: video/mp4\r\nETag: {tag}\r\n\r\n".encode() + data
            with HTTPResponse(MemorySocket(http)) as response:
                response.begin()
                yield url, response

        with patch("app.fetch", origin), patch("app.fetch_media", no_inline_retry):
            self.start()
            self.assertEqual(self.wait_for("failed")["error"], "upstream_failed")
            with self.server.prepared.lock:
                ticket = self.server.prepared.entries[self.task]
                self.assertEqual(ticket.job.transfer.checkpoint.offset, split)
                ticket.last_use -= self.server.prepared.polling_ttl + 1
            self.server.scans.entries.pop(self.scan)
            self.server.prepared.maintain()
            self.start()
            with self.assertRaises(HTTPError) as error:
                self.start(1)
            with error.exception:
                self.assertEqual(json.load(error.exception)["error"], "invalid_selection")
            connected = True
            with self.request(self.ticket, {"retry": True}) as response:
                self.assertEqual(response.status, 202)
            result = self.wait_for("ready")
            with self.request(result["url"]) as response:
                self.assertEqual(response.read(), second)
                etag = response.headers["ETag"]
            with self.request(result["url"], Range=f"bytes={split}-", **{"If-Range": etag}) as response:
                self.assertEqual(response.status, 206)
                self.assertEqual(response.read(), second[split:])
            with self.request(result["url"], Range=f"bytes={split}-", **{"If-Range": '"other"'}) as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(response.read(), second)
        self.assertEqual(calls[:2], [{}, {"Range": f"bytes={split}-", "If-Range": '"old"'}])
        self.assertEqual(calls[2:], [{}] if replaces_source else [])

    def test_retry_resumes_same_validated_file_after_the_scan_is_gone(self):
        self.exercise_retry(replaces_source=False)

    def test_retry_restarts_when_the_saved_prefix_no_longer_matches(self):
        self.exercise_retry(replaces_source=True)
