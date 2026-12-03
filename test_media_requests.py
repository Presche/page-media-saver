"""Check media request metadata at the extractor and outbound HTTP boundaries."""
import json
import sys
import time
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

    def test_outbound_host_omits_the_default_port_for_both_schemes(self):
        for scheme in ("http", "https"):
            origin = test_app.MemorySocket(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n")

            def connect(connection):
                connection.sock = origin

            with self.subTest(scheme=scheme), patch.object(app.OriginConnection, "connect", connect):
                with app.fetch(f"{scheme}://example.test/") as (_, response):
                    self.assertEqual(response.status, 200)
                self.assertIn(b"\r\nHost: example.test\r\n", origin.sent.getvalue())

    def test_download_response_names_and_content_types_survive_scan_and_prepare(self):
        cases = [
            ("files?id=42", "application/octet-stream",
             "attachment; filename=download.zip; filename*=UTF-8''folder%2F%E6%8A%A5%E5%91%8A.zip",
             "file", "报告.zip", "application/zip"),
            ("a.zip", "application/x-zip-compressed", "", "file", "a.zip", "application/zip"),
            ("hello.ogg", "application/ogg", "", "audio", "hello.ogg", "audio/ogg"),
            ("film.ogv", "application/ogg", "", "video", "film.ogv", "video/ogg"),
        ]
        payload = b"test asset payload"
        for path, mime, disposition, kind, name, expected_mime in cases:
            def origin(conn):
                extra = f"Content-Disposition: {disposition}\r\n" if disposition else ""
                wire = (f"HTTP/1.1 200 OK\r\nContent-Type: {mime}\r\n{extra}"
                        f"Content-Length: {len(payload)}\r\n\r\n").encode("ascii")
                conn.sock = test_app.MemorySocket(wire + payload)
            with self.subTest(path=path), patch.object(app.OriginConnection, "connect", origin), \
                 patch("providers.resolve", return_value={"items": []}):
                with self.request("/api/collect", {"urls": ["https://example.test/" + path]}) as response:
                    data = json.load(response)
                self.assertEqual([(item["kind"], item["name"]) for item in data["items"]], [(kind, name)])
                with self.request(f'/api/prepare/{data["scan"]}/0', {"format": 0}) as response:
                    ticket = json.load(response)["ticket"]
                ready = self.wait_prepared(ticket)
                self.assertEqual(ready["name"], name)
                with self.request(ready["url"]) as response:
                    self.assertEqual(response.headers.get_content_type(), expected_mime)
                    self.assertEqual(response.read(), payload)
                with self.request(ticket, {}) as response:
                    self.assertEqual(response.status, 200)

    def test_html_attachment_is_not_reported_as_a_zip(self):
        def origin(conn):
            conn.sock = test_app.MemorySocket(
                b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: 16\r\n"
                b"Content-Disposition: attachment; filename=document.zip\r\n\r\n<p>Try again</p>"
            )
        with patch.object(app.OriginConnection, "connect", origin), patch("providers.resolve", return_value={}):
            with self.request("/api/collect", {"urls": ["https://example.test/download"]}) as response:
                self.assertEqual(json.load(response)["items"], [])

    def test_preparing_a_video_reports_that_the_source_sent_a_web_page(self):
        url = "https://example.test/video.mp4"
        item = app.Media(url, "video", suffix="mp4", tracks=(app.Track(url, "video", "mp4", "file", (), ()),))
        key = self.server.scans.put([item])

        def origin(connection):
            connection.sock = test_app.MemorySocket(
                b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: 0\r\n\r\n"
            )

        with patch.object(app.OriginConnection, "connect", origin):
            with self.request(f"/api/prepare/{key}/0", {"format": 0}) as response:
                ticket = json.load(response)["ticket"]
            self.assertEqual(self.wait_prepared(ticket), {
                "error": "unsupported_media", "detail": {"expected": "video", "received": "text/html"},
            })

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

    def test_long_rate_limit_reports_interval_and_suppresses_a_second_request(self):
        item = app.Media("https://example.test/image.png", "image", suffix="png")
        key = self.server.scans.put([item])
        for status, delay in [(429, 83), (503, 60)]:
            calls = []
            def origin(conn):
                calls.append(conn.host)
                header = f"Retry-After: {delay}\r\n" if delay is not None else ""
                conn.sock = test_app.MemorySocket((f"HTTP/1.1 {status} Unavailable\r\n" + header +
                                                    "Content-Length: 0\r\n\r\n").encode("ascii"))
            with self.subTest(status=status), patch("app.ORIGIN_COOLDOWNS", app.OriginCooldowns()), \
                 patch.object(app.OriginConnection, "connect", origin):
                for _ in range(2 if status == 429 else 1):
                    with self.request(f"/api/prepare/{key}/0", {"format": 0}) as response:
                        ticket = json.load(response)["ticket"]
                    error = self.wait_prepared(ticket)
                    self.assertEqual(error, {"error": "upstream_status", "detail": status, "retryAfter": delay})
                self.assertEqual(calls, ["example.test"])

    def test_video_can_retry_on_the_same_ticket_with_upstream_wait(self):
        video = app.Media("https://example.test/movie.mp4", "video", suffix="mp4")
        scan = self.server.scans.put([video])
        payload = b"video payload"
        calls = []

        def origin(connection):
            calls.append(time.monotonic())
            wire = (b"HTTP/1.1 429 Too Many Requests\r\nRetry-After: 1\r\nContent-Length: 0\r\n\r\n"
                    if len(calls) == 1 else b"HTTP/1.1 200 OK\r\nContent-Type: video/mp4\r\n\r\n" + payload)
            connection.sock = test_app.MemorySocket(wire)

        with patch.object(app.OriginConnection, "connect", origin):
            with self.request(f"/api/prepare/{scan}/0", {"format": 0}) as response:
                ticket = json.load(response)["ticket"]
            seen = None
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                with self.request(ticket) as response:
                    snapshot = json.load(response)
                if seen is None and snapshot["stage"] == "rateLimited":
                    seen = snapshot
                if snapshot["state"] == "ready":
                    break
                time.sleep(0.01)
            self.assertIsNotNone(seen)
            self.assertEqual(seen["sourceStage"], "video")
            self.assertEqual(seen["retryAfter"], 1)
            self.assertEqual(len(calls), 2)
            self.assertGreaterEqual(calls[1] - calls[0], 1)
            with self.request(snapshot["url"]) as response:
                self.assertEqual(response.read(), payload)

    def test_only_one_attempt_is_retried_when_the_source_remains_rate_limited(self):
        video = app.Media("https://example.test/movie.mp4", "video", suffix="mp4")
        scan = self.server.scans.put([video])
        calls = []

        def origin(connection):
            calls.append(connection.host)
            connection.sock = test_app.MemorySocket(
                b"HTTP/1.1 429 Too Many Requests\r\nRetry-After: 0\r\nContent-Length: 0\r\n\r\n"
            )

        with patch.object(app.OriginConnection, "connect", origin):
            with self.request(f"/api/prepare/{scan}/0", {"format": 0}) as response:
                ticket = json.load(response)["ticket"]
            self.assertEqual(self.wait_prepared(ticket), {
                "error": "upstream_status", "detail": 429, "retryAfter": 0, "sourceStage": "video",
            })
        self.assertEqual(len(calls), 2)

    def test_caption_429_stops_automatically_and_only_reports_actual_upstream_timing(self):
        caption = app.Media("https://example.test/nl.vtt", "subtitle", suffix="vtt")
        video = app.Media("https://example.test/movie.mp4", "video", suffix="mp4", subtitle_urls=(caption.url,))
        scan = self.server.scans.put([video, caption])
        for header in (b"", b"Retry-After: 5\r\n"):
            calls = []

            def origin(connection):
                connection.sock = test_app.MemorySocket(
                    b"HTTP/1.1 429 Too Many Requests\r\n" + header + b"Content-Length: 0\r\n\r\n"
                )
                calls.append(connection.sock)

            with self.subTest(header=header), patch("app.ORIGIN_COOLDOWNS", app.OriginCooldowns()), \
                 patch("app.ffmpeg_executable", return_value="ffmpeg"), \
                 patch.object(app.OriginConnection, "connect", origin):
                for index, subtitle in ((0, 1), (1, None)):
                    request = {"format": 0, "subtitle": subtitle}
                    with self.request(f"/api/prepare/{scan}/{index}", request) as response:
                        ticket = json.load(response)["ticket"]
                    error = self.wait_prepared(ticket)
                    if header:
                        delay = error.pop("retryAfter")
                        self.assertIn(delay, range(1, 6))
                        if index == 0:
                            self.assertEqual(delay, 5)
                    self.assertEqual(error, {"error": "upstream_status", "detail": 429, "sourceStage": "subtitle"})
                self.assertEqual(len(calls), 1 if header else 2)
                self.assertTrue(all(call.sent.getvalue().startswith(b"GET /nl.vtt HTTP/1.1\r\n") for call in calls))

    def test_video_does_not_wait_or_retry_429_without_an_upstream_hint(self):
        video = app.Media("https://example.test/movie.mp4", "video", suffix="mp4")
        scan = self.server.scans.put([video])
        calls = []

        def origin(connection):
            calls.append(connection.host)
            connection.sock = test_app.MemorySocket(
                b"HTTP/1.1 429 Too Many Requests\r\nContent-Length: 0\r\n\r\n"
            )

        with patch.object(app.OriginConnection, "connect", origin):
            with self.request(f"/api/prepare/{scan}/0", {"format": 0}) as response:
                ticket = json.load(response)["ticket"]
            self.assertEqual(self.wait_prepared(ticket), {
                "error": "upstream_status", "detail": 429, "sourceStage": "video",
            })
        self.assertEqual(len(calls), 1)

    def test_only_one_probe_can_contact_a_source_when_its_cooldown_ends(self):
        limits = app.OriginCooldowns()
        host = "captions.example.test"
        with patch("app.time.monotonic", return_value=10):
            limits.defer(host, 7)
            self.assertIsNone(limits.claim("video.example.test"))
            with self.assertRaises(app.AppError) as blocked:
                limits.claim(host)
            self.assertEqual(blocked.exception.retry_after, 7)
        with patch("app.time.monotonic", return_value=17):
            probe = limits.claim(host)
            self.assertIsNotNone(probe)
            with self.assertRaises(app.AppError) as busy:
                limits.claim(host)
            self.assertIsNone(busy.exception.retry_after)
            limits.release(host, probe)
            self.assertIsNone(limits.claim(host))

    def test_rate_limit_header_also_survives_extractor_errors(self):
        error = RuntimeError("HTTP Error")
        error.response = SimpleNamespace(status_code=429, headers={"Retry-After": "45"})
        self.assertEqual(providers.extraction_issue(error, "yt-dlp"),
                         {"error": "upstream_status", "detail": 429, "retryAfter": 45})
        with patch("providers.time.time", return_value=1704067200.25):
            self.assertEqual(providers.retry_after_seconds("Mon, 01 Jan 2024 00:01:00 GMT"), 60)
            self.assertEqual(providers.retry_after_seconds("Sun, 31 Dec 2023 12:00:00 GMT"), 0)
        self.assertIsNone(providers.retry_after_seconds("tomorrow"))
