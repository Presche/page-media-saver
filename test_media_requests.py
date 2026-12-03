"""Check media request metadata at the extractor and outbound HTTP boundaries."""
import json
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import app
import providers
import test_app


class MediaRequestTests(unittest.TestCase):
    setUp = test_app.AppTest.setUp
    request = test_app.AppTest.request
    wait_prepared = test_app.AppTest.wait_prepared

    def test_gallery_download_uses_file_specific_representation_and_no_private_headers(self):
        page, image = "https://example.test/story", "https://example.test/image.png"
        headers = {"Referer": None, "accept": "image/png", "Origin": "https://example.test",
                   "Accept-Language": "zh-CN", "cookie": "private", "Range": "bytes=10-20",
                   "Authorization": "private", "X-Test": "ignored", "User-Agent": b"bad\nheader"}
        messages = SimpleNamespace(Url=1, Queue=2)
        class Gallery:
            def initialize(self):
                pass
            def __iter__(self):
                yield 1, image, {"extension": "png", "_http_headers": headers}
                yield 1, image, {"extension": "png", "_http_method": "POST"}
        modules = {"gallery_dl": SimpleNamespace(extractor=SimpleNamespace(find=lambda url: Gallery())),
                   "gallery_dl.extractor.message": SimpleNamespace(Message=messages)}
        with patch.dict(sys.modules, modules):
            extracted = providers.gallery_items(page, {})
        self.assertEqual(len(extracted), 1)
        media = app.provider_media(extracted[0], page)
        with patch("providers.resolve", return_value={"items": extracted}):
            with self.request("/api/collect", {"urls": [page]}) as response:
                data = json.load(response)
        calls = []
        def origin(conn):
            wire = b"HTTP/1.1 200 OK\r\nContent-Type: image/png\r\nContent-Length: " + str(len(test_app.PNG)).encode()
            conn.sock = test_app.MemorySocket(wire + b"\r\n\r\n" + test_app.PNG)
            calls.append(conn.sock)
        with patch.object(app.OriginConnection, "connect", origin):
            with self.request(f'/api/file/{data["scan"]}/0') as response:
                self.assertEqual(response.read(), test_app.PNG)
        request = calls[0].sent.getvalue().decode("ascii")
        self.assertIn("\r\nAccept: image/png\r\n", request)
        self.assertIn("\r\nAccept-Language: zh-CN\r\n", request)
        self.assertEqual(dict(media.headers), {
            "Accept": "image/png", "Origin": "https://example.test", "Accept-Language": "zh-CN",
        })
        for forbidden in ("Authorization:", "Cookie:", "Range:", "Referer:", "bad\nheader"):
            self.assertNotIn(forbidden, request)

    def test_file_specific_bytes_referer_and_range_ownership(self):
        h = providers.request_headers({"_http_headers": {"Referer": b"https://example.test/public",
            "Range": "bytes=1-2", "Accept-Encoding": "br"}}, "https://example.test/album", gallery=True)
        self.assertEqual(h, {"Referer": "https://example.test/public"})

    def test_rate_limit_fails_immediately_and_ticket_reports_server_retry_interval(self):
        item = app.Media("https://example.test/image.png", "image", suffix="png")
        key = self.server.scans.put([item])
        for status, delay in [(429, 83), (503, 60), (429, None)]:
            calls = []
            def origin(conn):
                calls.append(conn.host)
                header = f"Retry-After: {delay}\r\n" if delay is not None else ""
                conn.sock = test_app.MemorySocket((f"HTTP/1.1 {status} Unavailable\r\n" + header +
                                                    "Content-Length: 0\r\n\r\n").encode("ascii"))
            with self.subTest(status=status, delay=delay), patch.object(app.OriginConnection, "connect", origin):
                with self.request(f"/api/prepare/{key}/0", {"format": 0}) as response:
                    ticket = json.load(response)["ticket"]
                error = self.wait_prepared(ticket)
                self.assertEqual(calls, ["example.test"])
                expected = {"error": "upstream_status", "detail": status}
                if delay is not None:
                    expected["retryAfter"] = delay
                self.assertEqual(error, expected)

    def test_rate_limit_header_also_survives_extractor_errors(self):
        error = RuntimeError("HTTP Error")
        error.response = SimpleNamespace(status_code=429, headers={"Retry-After": "45"})
        self.assertEqual(providers.extraction_issue(error, "yt-dlp"),
                         {"error": "upstream_status", "detail": 429, "retryAfter": 45})
        with patch("providers.time.time", return_value=1704067200.25):
            self.assertEqual(providers.retry_after_seconds("Mon, 01 Jan 2024 00:01:00 GMT"), 60)
            self.assertEqual(providers.retry_after_seconds("Sun, 31 Dec 2023 12:00:00 GMT"), 0)
        self.assertIsNone(providers.retry_after_seconds("tomorrow"))
