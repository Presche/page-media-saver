"""Integration tests with a controlled upstream page and media files."""

import base64
from contextlib import contextmanager, nullcontext
from http.client import HTTPResponse, IncompleteRead
import io
import json
from pathlib import Path
import socket
import sys
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import zipfile

import app
from public_network import LocalProxy, ProxyError


PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jFTsAAAAASUVORK5CYII="
)
VIDEO_BYTES = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"
PDF = b"%PDF-1.7\n%%EOF"
SEPARATE_VIDEO = VIDEO_BYTES + b"high-resolution"
SEPARATE_AUDIO = b"sample audio"
TS_ONE = b"G" + bytes(187)
TS_TWO = b"G" + bytes([1]) * 187
STORY = b"""<!doctype html>
<title>Example travel article</title>
<base href="/assets/">
<meta property="og:image" content="photo.png">
<img src="tiny.png" srcset="tiny.png 1x, photo.png 2x" alt="Mountain">
<img data-src="other/photo.png" alt="Lakeside">
<img src="missing.png" alt="Missing">
<video poster="photo.png"><source src="trip.mp4"><source src="trip.m3u8"></video>
<a href="trip.mp4">Save the video</a>
"""


class MemorySocket:
    def __init__(self, data=b""):
        self.data = data
        self.sent = io.BytesIO()

    def makefile(self, *_):
        return io.BytesIO(self.data)

    def sendall(self, data):
        self.sent.write(data)

    def settimeout(self, *_):
        pass

    def close(self):
        pass


class ExampleMedia(MemorySocket):
    def makefile(self, *_):
        path = self.sent.getvalue().split(b" ")[1]
        if path == b"/story":
            return io.BytesIO(
                b"HTTP/1.0 302 Found\r\nLocation: /articles/trip\r\nContent-Length: 0\r\n\r\n"
            )
        resources = {
            b"/articles/trip": ("text/html; charset=utf-8", STORY),
            b"/embedded": ("text/html", b'<title>Player</title><img src="/assets/photo.png">'
                            b'<iframe src="https://player.example.test/embed/clip"></iframe>'),
            b"/assets/photo.png": ("image/png", PNG),
            b"/assets/other/photo.png": ("image/png", PNG),
            b"/assets/trip.mp4": ("video/mp4", VIDEO_BYTES),
            b"/assets/2160.mp4": ("video/mp4", SEPARATE_VIDEO),
            b"/assets/sound.m4a": ("audio/mp4", SEPARATE_AUDIO),
            b"/assets/inline": ("video/mp4", VIDEO_BYTES),
            b"/guide.pdf": ("application/pdf", PDF),
            b"/player/master.m3u8": (
                "application/vnd.apple.mpegurl",
                b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=640x360\nlow.m3u8\n"
                b"#EXT-X-STREAM-INF:BANDWIDTH=2400000,RESOLUTION=1920x1080\nhigh.m3u8\n",
            ),
            b"/player/high.m3u8": (
                "application/vnd.apple.mpegurl",
                b"#EXTM3U\n#EXTINF:2.0,\n1.ts\n#EXTINF:2.0,\n2.ts\n#EXT-X-ENDLIST\n",
            ),
            b"/player/encrypted.m3u8": (
                "application/vnd.apple.mpegurl",
                b'#EXTM3U\n#EXT-X-KEY:METHOD=AES-128,URI="key"\n#EXTINF:2,\n1.ts\n#EXT-X-ENDLIST\n',
            ),
            b"/player/1.ts": ("video/mp2t", TS_ONE),
            b"/player/2.ts": ("video/mp2t", TS_TWO),
        }
        if path not in resources:
            return io.BytesIO(b"HTTP/1.0 404 Not Found\r\nContent-Length: 0\r\n\r\n")
        mime, data = resources[path]
        headers = f"HTTP/1.0 200 OK\r\nContent-Type: {mime}\r\nContent-Length: {len(data)}\r\n\r\n"
        return io.BytesIO(headers.encode("ascii") + data)


class AppTest(unittest.TestCase):
    def setUp(self):
        self.server = SimpleNamespace(
            scans=app.Scans(), transfers=app.Transfers(), prepared=app.PreparedDownloads(), lan=False, server_port=8765,
            archives=threading.BoundedSemaphore(2), collections=threading.BoundedSemaphore(2),
        )
        self.addCleanup(self.server.prepared.close)
        resolve_public = app.public_addresses

        def resolve(host, port):
            if host == "example.test":
                return []
            return resolve_public(host, port)

        def connect(connection):
            connection.sock = ExampleMedia()

        for fixture in (
            patch("app.ORIGIN_COOLDOWNS", app.OriginCooldowns()),
            patch("app.public_addresses", side_effect=resolve),
            patch.object(app.OriginConnection, "connect", connect),
        ):
            fixture.start()
            self.addCleanup(fixture.stop)

    def request(self, path, data=None, origin=None, host="localhost:8765", authorization=None, byte_range=None):
        headers = [f"Host: {host}"]
        if byte_range:
            headers.append("Range: " + byte_range)
        body = b""
        method = "GET"
        if data is not None:
            method = "POST"
            body = json.dumps(data).encode()
            headers.extend(["Content-Type: application/json", f"Content-Length: {len(body)}"])
        if origin:
            headers.append(f"Origin: {origin}")
        if authorization:
            headers.append(f"Authorization: {authorization}")
        message = "\r\n".join([f"{method} {path} HTTP/1.0", *headers, "", ""])
        connection = MemorySocket(message.encode("ascii") + body)
        app.MediaHandler(connection, ("127.0.0.1", 0), self.server)
        response = HTTPResponse(MemorySocket(connection.sent.getvalue()))
        response.begin()
        return response

    def scan_story(self):
        with self.request("/api/scan", {"url": "http://example.test/story"}) as response:
            self.assertEqual(response.status, 200)
            return json.load(response)

    def test_scan_deduplicates_and_uses_original_size(self):
        result = self.scan_story()
        self.assertEqual(result["title"], "Example travel article")
        self.assertEqual(result["total"], 4)
        self.assertEqual([item["kind"] for item in result["items"]], ["image", "image", "image", "video"])
        self.assertEqual(result["items"][0]["name"], "Mountain")
        self.assertTrue(result["items"][3]["preview"])
        with self.request(f"/api/preview/{result['scan']}/3") as response:
            self.assertEqual(response.headers.get_content_type(), "image/png")
            self.assertEqual(response.read(), PNG)

    def test_direct_video_download(self):
        with self.request("/api/scan", {"url": "http://example.test/assets/inline"}) as response:
            result = json.load(response)
        self.assertEqual(result["items"][0]["kind"], "video")
        with self.request(f"/api/file/{result['scan']}/0") as response:
            self.assertEqual(response.headers.get_filename(), "inline.mp4")
            self.assertEqual(response.read(), VIDEO_BYTES)

    def test_metadata_audio_and_shared_poster(self):
        url = "https://example.test/album"
        page = app.PageMedia(url)
        page.feed('<meta property="og:audio" content="/music.webm">'
                  '<meta property="og:audio:secure_url" content="/music.webm">')
        _, tracks = page.result()
        self.assertEqual([(track.kind, track.suffix) for track in tracks], [("audio", "webm")])
        cover = app.Media(url + ".jpg", "image")
        cards = app.display_items([cover, app.Media(url + ".mp4", "video", poster=cover.url),
                                   app.Media(url + ".m4a", "audio", poster=cover.url), tracks[0]])
        self.assertEqual([card.get("posterImageId") for card in cards], [None, 0, 0, None])

    def test_linked_gallery_previews_thumbnail_and_downloads_original(self):
        page = app.PageMedia("http://example.test/story")
        page.feed('<a href="/assets/photo.png"><img src="/assets/other/photo.png" alt="Mountain"></a>'
                  '<a href="/unrelated"><img src="/assets/missing.png" alt="Independent"></a>')
        _, items = page.result()
        self.assertEqual([item.label for item in items], ["Mountain", "Independent"])
        self.assertTrue(items[0].display(0)["previewThumbnail"])
        self.assertFalse(items[1].display(1)["previewThumbnail"])
        token = self.server.scans.put(items)
        original = PNG
        thumbnail = PNG + b"smaller-image-fixture"
        @contextmanager
        def serve_image(item, *args, **kwargs):
            data = {items[0].url: original, items[0].poster: thumbnail}[item.url]
            yield "photo.png", "image/png", len(data), io.BytesIO(data)
        with patch("app.media_file", serve_image):
            for path, expected in [
                (f"/api/preview/{token}/0?thumbnail=1", thumbnail),
                (f"/api/preview/{token}/0", original),
                (f"/api/file/{token}/0", original),
            ]:
                with self.subTest(path=path), self.request(path) as response:
                    self.assertEqual(response.status, 200)
                    self.assertEqual(response.read(), expected)

    def wait_prepared(self, ticket):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            with self.request(ticket) as response:
                data = json.load(response)
                if response.status != 200 or data["state"] == "ready":
                    return data
            time.sleep(0.005)
        self.fail("File preparation did not finish")

    def test_expired_youtube_cdn_url_refreshes_only_the_selected_format(self):
        watch = "https://www.youtube.com/watch?v=AbCdEf_1234"
        def video(path, format_id="22"):
            url = f"https://cdn.googlevideo.com/{path}"
            return app.providers.best_media({"url": url, "height": 720, "ext": "mp4",
                                             "format_id": format_id, "acodec": "aac"}, watch)
        original = app.provider_formats(video("old"), watch)
        denied = app.AppError("upstream_status", 502, 403, origin_host="cdn.googlevideo.com")
        @contextmanager
        def expired_or_fresh(item, *args, **kwargs):
            if item.url == original.url:
                raise denied
            self.assertEqual(item.url, "https://cdn.googlevideo.com/new")
            yield "clip.mp4", "video/mp4", len(VIDEO_BYTES), io.BytesIO(VIDEO_BYTES)

        for format_id, expected in [("22", "ready"), ("different", None)]:
            cache_key = self.server.scans.put([original])
            with self.subTest(format_id=format_id), patch("app.media_file", expired_or_fresh), patch(
                "app.providers.resolve", return_value={"items": [video("new", format_id)]}
            ) as resolve:
                with self.request(f"/api/prepare/{cache_key}/0", {"format": 0}) as response:
                    ticket = json.load(response)["ticket"]
                result = self.wait_prepared(ticket)
                self.assertEqual(result.get("state"), expected)
                if expected:
                    with self.request(result["url"]) as response:
                        self.assertEqual(response.read(), VIDEO_BYTES)
                else:
                    self.assertEqual(result["detail"], 403)
                resolve.assert_called_once()
                self.assertEqual(resolve.call_args.args, (watch,))
                self.assertEqual(resolve.call_args.kwargs["format_ids"], ("22",))
                self.assertTrue(callable(resolve.call_args.kwargs["check_cancelled"]))

    def test_changed_source_restarts_once_from_zero_with_the_exact_format(self):
        watch = "https://www.youtube.com/watch?v=AbCdEf_1234"
        resource = app.providers.best_media({
            "url": "https://cdn.googlevideo.com/same-url", "height": 2160,
            "format_id": "22", "ext": "mp4", "acodec": "aac",
        }, watch)
        video = app.provider_formats(resource, watch)
        for repeat_change in (False, True):
            key = self.server.scans.put([video])
            stages = []
            discarded = []

            @contextmanager
            def media(item, limit, *, transfer):
                state = transfer.snapshot()
                stages.append((state["stage"], state["bytes"], state["segmentsDone"]))
                try:
                    if len(stages) == 1 or repeat_change:
                        transfer.advance(512)
                        transfer.segments(done=1)
                        raise app.AppError("source_changed", 409)
                    self.assertEqual(discarded, [True])
                    yield "finished.mp4", "video/mp4", len(VIDEO_BYTES), io.BytesIO(VIDEO_BYTES)
                finally:
                    discarded.append(True)

            with self.subTest(repeat_change=repeat_change), patch("app.media_file", media), patch(
                "app.providers.resolve", return_value={"items": [resource]}
            ) as resolver:
                with self.request(f"/api/prepare/{key}/0", {"format": 0}) as response:
                    ticket = json.load(response)["ticket"]
                data = self.wait_prepared(ticket)
                self.assertEqual(stages, [("preparing", 0, 0), ("restarting", 0, 0)])
                resolver.assert_called_once()
                self.assertEqual(resolver.call_args.kwargs["format_ids"], ("22",))
                if repeat_change:
                    self.assertEqual(data["error"], "source_changed")
                else:
                    with self.request(data["url"]) as response:
                        self.assertEqual(response.read(), VIDEO_BYTES)

    def test_browser_prepares_once_serves_named_file_and_resumes(self):
        result = self.scan_story()
        with self.request(f"/api/prepare/{result['scan']}/3", {"format": 0}) as response:
            self.assertEqual(response.status, 202)
            ticket = json.load(response)["ticket"]
        ready = self.wait_prepared(ticket)
        self.assertEqual(ready["name"], "trip.mp4")
        with self.request(ready["url"] + "?name=001-lecture.mp4") as response:
            self.assertEqual(response.headers.get_filename(), "001-lecture.mp4")
            self.assertEqual(response.read(), VIDEO_BYTES)
        with self.request(ready["url"] + "?name=..%2Frenamed.exe") as response:
            self.assertEqual(response.headers.get_filename(), "_renamed.exe.mp4")
        for requested, code, content in [(None, 200, VIDEO_BYTES), ("bytes=2-6", 206, VIDEO_BYTES[2:7]),
                                         ("bytes=-5", 206, VIDEO_BYTES[-5:]), ("bytes=4-", 206, VIDEO_BYTES[4:]),
                                         ("bytes=999999-", 416, b"")]:
            with self.subTest(requested=requested), self.request(ready["url"], byte_range=requested) as response:
                self.assertEqual(response.status, code)
                self.assertEqual(response.read(), content)
                if content:
                    self.assertEqual(response.headers.get_filename(), "trip.mp4")
                    self.assertEqual(response.headers.get("Accept-Ranges"), "bytes")
        with self.request(ticket, {}) as response:
            self.assertTrue(json.load(response)["released"])
        with self.request(ready["url"]) as response:
            self.assertEqual(response.status, 404)
            self.assertEqual(response.read(), b"")
            self.assertIsNone(response.headers.get_filename())

    def test_releasing_prepared_ticket_interrupts_stalled_hls_refresh(self):
        source = "https://cdn.googlevideo.com/playlist"
        piece = "https://cdn.googlevideo.com/videoplayback/id/v/itag/625/source/youtube/sgovp/k/govp/v/gosq/0"
        track = app.Track(source, "video", "mp4", "hls", (), (), "625")
        item = app.Media(source, "video", suffix="mp4", tracks=(track,),
                         source_page="https://www.youtube.com/watch?v=_GXoaAiBBts")
        playlist = app.HlsPlaylist((piece,), False, ("#EXTM3U", "#EXTINF:1", "#EXT-X-ENDLIST"))
        entered, exited = threading.Event(), threading.Event()

        def acquire_again(_item, check_cancelled):
            entered.set()
            try:
                for _ in range(200):
                    check_cancelled()
                    time.sleep(0.01)
                self.fail("Refresh did not observe the request cancellation")
            except app.AppError as error:
                self.assertEqual(error.code, "download_cancelled")
                exited.set()
                raise

        key = self.server.scans.put([item])
        with patch("app.load_hls_playlist", return_value=playlist), \
                patch("app.fetch_media", side_effect=app.AppError("source_timeout", 502)), \
                patch("app.refresh_selected_video", side_effect=acquire_again):
            with self.request(f"/api/prepare/{key}/0", {}) as response:
                ticket = json.load(response)["ticket"]
            self.assertTrue(entered.wait(2))
            with self.request(ticket, {}) as response:
                self.assertTrue(json.load(response)["released"])
            self.assertTrue(exited.wait(2))

    def test_browser_preparation_failure_remains_an_api_error(self):
        result = self.scan_story()
        with self.request(f"/api/prepare/{result['scan']}/2", {}) as response:
            ticket = json.load(response)["ticket"]
        self.assertEqual(self.wait_prepared(ticket), {"error": "upstream_status", "detail": 404})

    def test_prepared_consumers_share_one_artifact_and_cancel_independently(self):
        result = self.scan_story()
        path = f"/api/prepare/{result['scan']}/3"
        manager = self.server.prepared
        started, proceed = threading.Event(), threading.Event()
        calls = []
        original = app.media_file

        @contextmanager
        def source(media, limit, *, transfer):
            calls.append(media.url)
            started.set()
            self.assertTrue(proceed.wait(3))
            transfer.check()
            with original(media, limit, transfer=transfer) as output:
                yield output

        def start():
            with self.request(path, {"format": 0}) as response:
                self.assertEqual(response.status, 202)
                return json.load(response)["ticket"]

        with patch("app.media_file", source):
            first = start()
            self.assertTrue(started.wait(3))
            second = start()
            self.assertNotEqual(first, second)
            with self.request(first, {}) as response:
                self.assertTrue(json.load(response)["released"])
            with self.request(first) as response:
                self.assertEqual(response.status, 404)
            proceed.set()
            ready = self.wait_prepared(second)
            third = start()
            third_ready = self.wait_prepared(third)
            self.assertNotEqual(ready["url"], third_ready["url"])
            with self.request(second, {}), self.request(third_ready["url"], byte_range="bytes=4-") as response:
                self.assertEqual(response.read(), VIDEO_BYTES[4:])
            with self.request(third, {}):
                pass
            # Both clients released their tickets. A new click can still reuse the finished cache.
            fourth = start()
            with self.request(self.wait_prepared(fourth)["url"]) as response:
                self.assertEqual(response.read(), VIDEO_BYTES)
            self.assertEqual(len(calls), 1)
            with self.request(fourth, {}):
                pass
            with manager.lock:
                manager.jobs[0].last_use -= manager.ready_ttl + 1
            manager.maintain()
            self.assertFalse(manager.jobs)
            self.wait_prepared(start())
            self.assertEqual(len(calls), 2)

    def test_shared_preparation_excludes_failed_jobs_and_other_qualities(self):
        manager = self.server.prepared
        item = app.Media("http://example.test/assets/trip.mp4", "video")
        calls = []

        @contextmanager
        def source(_item, _limit, **_):
            calls.append(len(calls))
            if len(calls) == 1:
                raise app.AppError("source_timeout", 502)
            yield "trip.mp4", "video/mp4", len(VIDEO_BYTES), io.BytesIO(VIDEO_BYTES)

        with patch("app.media_file", source):
            def prepare(selection):
                return self.wait_prepared("/api/prepared/" + manager.start(item, selection))
            self.assertEqual(prepare(("scan", 0, 1))["error"], "source_timeout")
            self.assertEqual(prepare(("scan", 0, 1))["state"], "ready")
            self.assertEqual(prepare(("scan", 0, 2))["state"], "ready")
            self.assertEqual(prepare(("another-scan", 0, 1))["state"], "ready")
            self.assertEqual(len(calls), 4)

    def test_cache_pressure_keeps_a_new_consumer_even_if_prior_consumer_finished(self):
        manager = self.server.prepared
        manager.max_entries = 1
        item = app.Media("http://example.test/assets/trip.mp4", "video")
        first = manager.start(item, ("scan", 0, 0))
        ready = self.wait_prepared("/api/prepared/" + first)
        with self.request(ready["url"]) as response:
            self.assertEqual(response.read(), VIDEO_BYTES)
        second = manager.start(item, ("scan", 0, 0))
        with self.assertRaises(app.AppError) as busy:
            manager.start(item, ("other", 0, 0))
        self.assertEqual(busy.exception.code, "download_busy")
        with manager.lock:
            manager.entries[first].last_use -= manager.ready_ttl + 1
        manager.maintain()
        self.assertEqual(manager.status(second)["state"], "ready")
        self.assertNotIn(first, manager.entries)
        manager.release(second)
        self.wait_prepared("/api/prepared/" + manager.start(item, ("other", 0, 0)))
        self.assertEqual(len(manager.jobs), 1)

    def test_active_preparation_reclaims_idle_artifact_when_temp_disk_is_low(self):
        manager = self.server.prepared
        item = app.Media("http://example.test/assets/trip.mp4", "video")
        previous = manager.start(item, ("scan", 0, 0))
        self.wait_prepared("/api/prepared/" + previous)
        manager.release(previous)
        with patch("app.shutil.disk_usage", return_value=SimpleNamespace(free=200 * app.MIB)):
            next_ticket = manager.start(item, ("scan", 1, 0))
            self.wait_prepared("/api/prepared/" + next_ticket)
        self.assertEqual([job.selection for job in manager.jobs], [("scan", 1, 0)])

    def test_prepared_expiry_cancels_abandoned_work_and_keeps_active_reader(self):
        manager = self.server.prepared
        manager.max_active = 1
        first_started = threading.Event()
        allow_exit = threading.Event()
        item = app.Media("http://example.test/assets/trip.mp4", "video")
        original = app.media_file

        @contextmanager
        def source(media, limit, *, transfer):
            if not first_started.is_set():
                first_started.set()
                self.assertTrue(allow_exit.wait(3))
                transfer.check()
            with original(media, limit, transfer=transfer) as value:
                yield value

        with patch("app.media_file", source):
            first = manager.start(item, ("scan", 0, 0))
            self.assertTrue(first_started.wait(3))
            second = manager.start(item, ("scan", 1, 0))
            self.assertEqual(manager.status(second)["state"], "queued")
            with manager.lock:
                manager.entries[first].last_use -= manager.polling_ttl + 1
            manager.maintain()
            allow_exit.set()
            ready = self.wait_prepared(f"/api/prepared/{second}")

        with self.assertRaises(app.AppError):
            manager.status(first)
        with manager.read(second, ready["name"]) as job:
            manager.release(second)
            self.assertEqual(job.read_at(0, len(VIDEO_BYTES)), VIDEO_BYTES)
        self.assertFalse(manager.entries)

    def test_client_abort_while_writing_a_response_is_handled(self):
        body = b'{"urls":["invalid"]}'
        collect = (
            b"POST /api/collect HTTP/1.0\r\nHost: localhost:8765\r\n"
            b"Content-Type: application/json\r\nContent-Length: "
            + str(len(body)).encode("ascii") + b"\r\n\r\n" + body
        )
        missing = b"GET /missing HTTP/1.0\r\nHost: localhost:8765\r\n\r\n"
        for request in (collect, missing):
            with self.subTest(request=request):
                connection = MemorySocket(request)
                connection.sendall = Mock(side_effect=[None, ConnectionAbortedError(10053, "Client disconnected")])
                app.MediaHandler(connection, ("127.0.0.1", 0), self.server)
                self.assertEqual(connection.sendall.call_count, 2)

    def test_file_starts_sending_before_upstream_body_and_closes_on_short_read(self):
        url = "http://example.test/video.mp4"
        key = self.server.scans.put([app.Media(url, "video", suffix="mp4")])
        connection = MemorySocket(f"GET /api/file/{key}/0 HTTP/1.0\r\nHost: localhost:8765\r\n\r\n".encode())

        @contextmanager
        def fetch(source, _headers=()):
            raw = b"HTTP/1.0 200 OK\r\nContent-Type: video/mp4\r\nContent-Length: 8\r\n\r\n1234"
            with HTTPResponse(MemorySocket(raw)) as upstream:
                upstream.begin()
                read = upstream.read1

                def read_body(size):
                    self.assertIn(b"Content-Length: 8\r\n", connection.sent.getvalue())
                    return read(size)

                upstream.read1 = read_body
                yield source, upstream

        with patch("app.fetch", fetch):
            app.MediaHandler(connection, ("127.0.0.1", 0), self.server)
        with HTTPResponse(MemorySocket(connection.sent.getvalue())) as response:
            response.begin()
            self.assertEqual(response.status, 200)
            with self.assertRaises(IncompleteRead) as error:
                response.read()
            self.assertEqual(error.exception.partial, b"1234")

    def test_transfer_progress_and_cancellation_lifetime(self):
        key = "50753b0f-1591-4b25-b987-5bf38d08ce23"
        path = "/api/transfer/" + key
        with self.server.transfers.track(key) as transfer:
            transfer.set_stage("downloading")
            transfer.segments(total=4, done=2)
            transfer.advance(2048)
            with self.request(path) as response:
                self.assertEqual(json.load(response), {
                    "stage": "downloading", "bytes": 2048, "segmentsDone": 2, "segmentsTotal": 4,
                })
            with self.request(path, {}) as response:
                self.assertTrue(json.load(response)["cancelled"])
            with self.assertRaises(app.AppError) as error:
                transfer.advance(0)
            self.assertEqual(error.exception.code, "download_cancelled")
        with self.request(path) as response:
            self.assertEqual(response.status, 404)

    def test_parallel_segments_preserve_order_and_combined_size_limit(self):
        segments = ("http://example.test/first", "http://example.test/second")
        ready = threading.Barrier(2)
        transfer = app.Transfer()

        @contextmanager
        def fetch(url, _headers=()):
            ready.wait(2)
            body = b"first" if url == segments[0] else b"other"
            raw = b"HTTP/1.0 200 OK\r\nContent-Type: video/mp4\r\nContent-Length: 5\r\n\r\n" + body
            with HTTPResponse(MemorySocket(raw)) as response:
                response.begin()
                yield url, response

        with patch("app.fetch", fetch):
            output = io.BytesIO()
            deadline = app.time.monotonic() + 3
            self.assertEqual(app.copy_segments(segments, (), output, 10, deadline, transfer.advance, transfer), 10)
            self.assertEqual(output.getvalue(), b"firstother")
            self.assertEqual(transfer.snapshot()["segmentsDone"], 2)
            with self.assertRaises(app.AppError) as error:
                app.copy_segments(segments, (), io.BytesIO(), 8, deadline, None, None)
            self.assertEqual(error.exception.code, "too_large")

    def test_archive_keeps_duplicate_names_and_reports_failed_files(self):
        result = self.scan_story()
        with self.request(f"/api/archive/{result['scan']}", {"items": [0, 1, 2, 3]}) as response:
            self.assertEqual(response.headers["X-Saved-Count"], "3")
            self.assertEqual(response.headers["X-Skipped-Count"], "1")
            with zipfile.ZipFile(io.BytesIO(response.read())) as archive:
                self.assertEqual(archive.namelist(), ["photo.png", "photo-2.png", "trip.mp4",
                                                      "PAGE-MEDIA-SKIPPED.txt"])
                self.assertIsNone(archive.testzip())
                self.assertEqual(archive.read("trip.mp4"), VIDEO_BYTES)
                notes = archive.read("PAGE-MEDIA-SKIPPED.txt").decode()
                self.assertIn("Missing", notes)
                self.assertIn("upstream_status (HTTP 404)", notes)

    def test_private_sources_are_rejected(self):
        with self.request("/api/scan", {"url": "https://localhost/"}) as response:
            self.assertEqual(response.status, 400)
            self.assertEqual(json.load(response)["error"], "private_address")

    def test_dns_uses_only_public_candidates(self):
        private = (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("198.18.0.2", 443))
        public = (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("1.1.1.1", 443))
        with patch("app.socket.getaddrinfo", return_value=[private, public]):
            self.assertEqual(app.public_addresses("mixed.example", 443), [public[:3] + (public[4],)])
        with patch("app.socket.getaddrinfo", return_value=[private]):
            with self.assertRaises(app.AppError) as failure:
                app.public_addresses("reserved.example", 443)
        self.assertEqual(failure.exception.code, "reserved_dns_address")

    def test_extractor_preserves_reserved_address_failure(self):
        wrapped = OSError("Connection failed")
        wrapped.__cause__ = app.AddressBlocked("198.19.0.5")
        self.assertEqual(app.providers.extraction_issue(wrapped, "yt-dlp"),
                         {"error": "reserved_dns_address", "detail": "yt-dlp"})

    def test_proxy_tunnels_only_to_verified_public_addresses(self):
        proxy = LocalProxy(7689)
        sock = Mock()
        sock.family = socket.AF_INET
        sock.gettimeout.return_value = 4
        sock.recv.side_effect = io.BytesIO(b"HTTP/1.1 200 Connection Established\r\n\r\n").read
        dial = Mock()
        proxy.tunnel(sock, ("1.1.1.1", 443), dial)
        dial.assert_called_once_with(sock, ("127.0.0.1", 7689))
        sock.sendall.assert_called_once_with(b"CONNECT 1.1.1.1:443 HTTP/1.1\r\nHost: 1.1.1.1:443\r\n\r\n")
        dial.reset_mock()
        with self.assertRaises(app.AddressBlocked):
            proxy.tunnel(sock, ("127.0.0.1", 443), dial)
        dial.assert_not_called()

    def test_proxy_public_dns_fallback_validates_candidates(self):
        proxy = LocalProxy(7689)
        fake = (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("198.18.0.2", 443))
        public = (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("1.1.1.1", 443))
        lookup = Mock(side_effect=[[fake], [public]])
        with patch("public_network.cloudflare_answers", return_value=("10.0.0.2", "1.1.1.1")) as resolve:
            self.assertEqual(proxy.resolve("example.com", 443, lookup=lookup), [public])
        resolve.assert_called_once()
        self.assertEqual(lookup.call_args.args[0], "1.1.1.1")
        self.assertTrue(lookup.call_args.args[-1] & socket.AI_NUMERICHOST)

    def test_proxy_dns_leaves_internal_address_blocked(self):
        private = (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", 443))
        with patch("public_network.cloudflare_answers") as resolve:
            self.assertEqual(LocalProxy(7689).resolve("local.example", 443, lookup=Mock(return_value=[private])),
                             [private])
        resolve.assert_not_called()

    def test_proxy_failures_are_reported_to_libraries(self):
        error = TimeoutError("Extractor connection timed out")
        error.__cause__ = ProxyError("proxy_dns_failed")
        self.assertEqual(app.providers.extraction_issue(error, "yt-dlp"),
                         {"error": "proxy_dns_failed", "detail": "yt-dlp"})

    def test_video_extractor_retries_only_proxy_source_timeouts(self):
        url = "https://www.youtube.com/watch?v=AbCdEf_1234"
        reader = SimpleNamespace(ie_key=lambda: "Youtube", suitable=lambda link: link == url)
        extractor = SimpleNamespace(gen_extractor_classes=lambda: [reader])
        item = {
            "title": "Available video",
            "url": "https://example.test/video.mp4",
            "ext": "mp4",
        }
        for failure, retry in ((TimeoutError("read timed out"), True),
                               (ProxyError("proxy_dns_failed"), False)):
            with self.subTest(failure=type(failure).__name__):
                downloader = Mock()
                downloader.extract_info.side_effect = [failure, item]
                create = Mock(side_effect=lambda _: nullcontext(downloader))
                modules = {"yt_dlp": SimpleNamespace(YoutubeDL=create), "yt_dlp.extractor": extractor}
                with patch.dict(sys.modules, modules), patch("app.providers.configured_proxy", return_value=LocalProxy(7689)):
                    if retry:
                        self.assertEqual(len(app.providers.video_items(url, {})), 1)
                    else:
                        with self.assertRaises(ProxyError):
                            app.providers.video_items(url, {})
                self.assertEqual([call.args[0]["socket_timeout"] for call in create.call_args_list],
                                 [8, 16] if retry else [8])

    def test_extractor_reports_safe_http_status_and_site_verification(self):
        failure = RuntimeError("Unexpected response")
        failure.status = 429
        wrapped = RuntimeError("Extractor failed")
        wrapped.exc_info = (type(failure), failure, None)
        self.assertEqual(app.providers.extraction_issue(wrapped, "yt-dlp"),
                         {"error": "upstream_status", "detail": 429})
        challenge = RuntimeError("Sign in to confirm you’re not a bot.")
        self.assertEqual(app.providers.extraction_issue(challenge, "yt-dlp"),
                         {"error": "source_verification", "detail": "yt-dlp"})

    def test_collection_reports_effective_route_and_safe_failure(self):
        result = {
            "matched": True,
            "items": [],
            "issues": [{"error": "upstream_status", "detail": 403}],
        }
        with patch("app.configured_proxy", return_value=LocalProxy(7689)), patch(
            "app.providers.resolve", return_value=result
        ):
            with self.request("/api/collect", {"urls": ["https://youtu.be/AbCdEf_1234"]}) as response:
                data = json.load(response)
        self.assertEqual(data["networkRoute"], "proxy")
        self.assertEqual(data["items"], [])
        self.assertEqual(data["sources"][0]["issues"], [{"error": "upstream_status", "detail": 403}])

    def test_cross_origin_requests_are_rejected(self):
        with self.request("/api/scan", {}, origin="https://example.test") as response:
            self.assertEqual(response.status, 403)

    def test_hosted_access_requires_configured_credentials(self):
        host = "media.example.test"
        secret = "Basic " + base64.b64encode(b"media:example-only").decode("ascii")
        self.server.public_host = host
        self.server.public_origin = f"https://{host}"
        self.server.authorization = secret
        with self.request("/", host=host) as response:
            self.assertEqual(response.status, 401)
        with self.request("/", host=host, authorization=secret) as response:
            self.assertEqual(response.status, 200)

    def test_collection_accepts_mixed_links_and_keeps_partial_results(self):
        story_url = "http://example.test/story"
        video_url = "http://example.test/watch"
        source = {
            "matched": True,
            "items": [{
                "kind": "video", "url": "http://example.test/assets/trip.mp4", "suffix": "mp4",
                "label": "Full-quality trip", "width": 3840, "height": 2160,
            }],
        }
        with patch("app.providers.resolve", side_effect=lambda url: source if url == video_url else {}):
            with self.request("/api/collect", {"urls": [
                story_url, video_url, "http://example.test/guide.pdf", story_url, "invalid"
            ]}) as response:
                self.assertEqual(response.status, 200)
                result = json.load(response)
        self.assertEqual(result["total"], 5)
        self.assertEqual([report["index"] for report in result["sources"]], [1, 2, 3, 5])
        self.assertEqual(result["sources"][3]["issues"][0]["error"], "invalid_url")
        video = next(item for item in result["items"] if item["kind"] == "video")
        self.assertEqual(video["height"], 2160)
        pdf = next(item for item in result["items"] if item["kind"] == "file")
        with self.request(f"/api/archive/{result['scan']}", {"items": [0, pdf["id"]]}) as response:
            with zipfile.ZipFile(io.BytesIO(response.read())) as archive:
                self.assertEqual(archive.read("guide.pdf"), PDF)
                self.assertIsNone(archive.testzip())

    def test_hls_download_chooses_high_variant_and_keeps_packets(self):
        url = "http://example.test/player/master.m3u8"
        track = app.Track(url, "video", "mp4", "hls", (), ())
        item = app.Media(url, "video", "Original clip", suffix="mp4", tracks=(track,))
        with app.media_file(item, app.MIB) as (name, mime, size, file):
            self.assertEqual(name, "Original clip.ts")
            self.assertEqual(mime, "video/mp2t")
            self.assertEqual(size, 376)
            self.assertEqual(file.read(), TS_ONE + TS_TWO)

    def test_encrypted_stream_reports_unsupported(self):
        url = "http://example.test/player/encrypted.m3u8"
        track = app.Track(url, "video", "mp4", "hls", (), ())
        with self.assertRaises(app.AppError) as error:
            app.copy_track(track, io.BytesIO(), app.MIB, app.time.monotonic() + 10)
        self.assertEqual(error.exception.code, "stream_encrypted")

    def test_quality_picker_preserves_highest_video_and_separate_audio(self):
        sources = [
            {"url": "https://example.test/720.mp4", "height": 720, "ext": "mp4", "acodec": "aac"},
            {"url": "https://example.test/1080.mp4", "height": 1080, "ext": "mp4", "acodec": "none"},
            {"url": "https://example.test/2160.mp4", "height": 2160, "ext": "mp4", "acodec": "none"},
            {"url": "https://example.test/4320.mp4", "height": 4320, "ext": "mp4", "has_drm": True},
            {"url": "https://example.test/sound.m4a", "ext": "m4a", "vcodec": "none", "acodec": "aac"},
        ]
        item = app.providers.best_media({"formats": sources, "title": "Sample"}, "https://example.test/watch")
        self.assertEqual(item["height"], 2160)
        self.assertEqual(len(item["tracks"]), 2)
        self.assertEqual(item["tracks"][1]["url"], "https://example.test/sound.m4a")
        self.assertEqual(item["suffix"], "mp4")
        self.assertEqual([format["height"] for format in item["variants"]], [1080, 720])
        self.assertEqual([len(format["tracks"]) for format in item["variants"]], [2, 1])
        shown = app.provider_formats(item, "https://example.test/watch").display(0)
        self.assertEqual([format["height"] for format in shown["variants"]], [2160, 1080, 720])
        self.assertFalse(any(format["transcode"] for format in shown["variants"]))

    def test_segmented_quality_keeps_default_and_offers_matching_direct_video(self):
        watch = "https://www.youtube.com/watch?v=AbCdEf_1234"
        def video(id, **values):
            return {"format_id": id, "url": f"https://example.test/{id}", "width": 3840,
                    "height": 2160, "fps": 30, "vcodec": "vp9", "dynamic_range": "SDR",
                    "ext": "webm", "vbr": 17000, "acodec": "none", **values}

        hls = video("625", vcodec="vp09.00.50.08", protocol="m3u8_native", ext="mp4", vbr=19000)
        direct = video("313")
        audio = {"format_id": "sound", "url": "https://example.test/sound", "ext": "webm",
                 "vcodec": "none", "acodec": "opus"}
        choices = [hls, video("av1", vcodec="av01.0.12M.08", vbr=18500),
                   video("hdr", dynamic_range="HDR10", vbr=18500), video("unknown", dynamic_range=None),
                   video("narrow", width=3000), video("slow", fps=24), video("lower", vbr=8000), direct, audio]
        item = app.provider_formats(app.providers.best_media({"formats": choices, "title": "Example"}, watch), watch)
        default, alternate = (item, item.variants[0])
        self.assertEqual([track.format_id for track in default.tracks], ["625", "sound"])
        self.assertEqual([track.format_id for track in alternate.tracks], ["313", "sound"])
        self.assertEqual([default.suffix, alternate.suffix], ["mkv", "webm"])
        shown = [row for row in item.display(0)["variants"] if row["height"] == 2160]
        self.assertEqual([(row["directSource"], row["merge"]) for row in shown], [(False, True), (True, True)])

        renewed_direct = {**direct, "url": direct["url"] + "?fresh=yes"}
        refreshed = app.providers.best_media({"formats": [hls, renewed_direct, audio], "title": "Example"},
                                              watch, format_ids=("313", "sound"))
        with patch("app.providers.resolve", return_value={"items": [refreshed]}) as resolver:
            renewed = app.refresh_selected_video(alternate)
            self.assertEqual(renewed.format_data(), alternate.format_data())
            self.assertEqual(renewed.tracks[0].url, renewed_direct["url"])
            resolver.assert_called_once_with(watch, format_ids=("313", "sound"), check_cancelled=None)

        def local_tracks(tracks, paths, *_):
            for track, path in zip(tracks, paths):
                path.write_bytes(track.format_id.encode())
            return ["webm", "webm"]

        def mux(command, *_):
            Path(command[-1]).write_bytes(b"webm-fixture")

        key = self.server.scans.put([item])
        with patch("app.ffmpeg_executable", return_value="ffmpeg"), patch("app.run_media_process", mux), patch(
            "app.download_tracks", local_tracks
        ), self.request(f"/api/file/{key}/0?format=1") as response:
            self.assertEqual(response.headers.get_filename(), "Example.webm")
            self.assertEqual(response.headers.get_content_type(), "video/webm")
            self.assertEqual(response.read(), b"webm-fixture")
        muxed = video("complete", acodec="opus")
        raw = app.providers.best_media({"formats": [hls, muxed, audio]}, watch)
        self.assertEqual([opt["tracks"][0]["format_id"] for opt in [raw, *raw["variants"]]], ["625", "complete"])
        without_match = app.providers.best_media({"formats": [hls, video("avs", vcodec="av1"), audio]}, watch)
        self.assertFalse(without_match["variants"])

    def test_youtube_share_aliases_and_selected_format_downloads(self):
        video_id = "AbCdEf_1234"
        watch = f"https://www.youtube.com/watch?v={video_id}"
        base = "http://example.test/assets"
        available = app.providers.best_media({"formats": [
            {"url": f"{base}/trip.mp4", "height": 360, "ext": "mp4", "acodec": "aac"},
            {"url": f"{base}/2160.mp4", "height": 2160, "ext": "mp4", "acodec": "none"},
            {"url": f"{base}/sound.m4a", "ext": "m4a", "vcodec": "none", "acodec": "aac"},
        ]}, watch)
        with patch("app.ffmpeg_executable", return_value=None), patch(
            "app.providers.resolve", return_value={"matched": True, "items": [available]}
        ) as resolver:
            with self.request("/api/collect", {"urls": [
                f"https://youtu.be/{video_id}?si=example", watch, f"https://www.youtube.com/shorts/{video_id}"
            ]}) as response:
                self.assertEqual(response.status, 200)
                result = json.load(response)
        resolver.assert_called_once_with(watch)
        [video] = result["items"]
        best, generated1080, generated720, direct = video["variants"]
        self.assertFalse(result["ffmpeg"])
        self.assertEqual(best["height"], 2160)
        self.assertTrue(best["merge"])
        self.assertEqual([generated1080["height"], generated720["height"]], [1080, 720])
        self.assertTrue(generated1080["transcode"] and generated720["transcode"])
        self.assertEqual(direct["height"], 360)
        self.assertTrue(direct["direct"])
        self.assertFalse(direct["merge"])
        path = f"/api/file/{result['scan']}/{video['id']}"
        with self.request(f"{path}?format=3") as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers.get_content_type(), "video/mp4")
            self.assertEqual(response.read(), VIDEO_BYTES)
        with self.request(f"/api/archive/{result['scan']}", {"items": [0], "formats": {"0": 3}}) as response:
            self.assertEqual(response.status, 200)
            with zipfile.ZipFile(io.BytesIO(response.read())) as archive:
                [name] = archive.namelist()
                self.assertEqual(archive.read(name), VIDEO_BYTES)
        with self.request(f"{path}?format=9") as response:
            self.assertEqual(response.status, 400)
            self.assertEqual(json.load(response)["error"], "invalid_selection")
        with self.request(f"/api/archive/{result['scan']}", {"items": [0], "formats": {"0": True}}) as response:
            self.assertEqual(response.status, 400)

    def test_ffmpeg_copies_original_tracks_and_encodes_only_the_generated_quality(self):
        source = "http://example.test/watch"
        video = app.providers.best_media({"formats": [
            {"url": "http://example.test/assets/2160.mp4", "width": 3840, "height": 2160,
             "ext": "mp4", "acodec": "none"},
            {"url": "http://example.test/assets/sound.m4a", "ext": "m4a", "vcodec": "none", "acodec": "aac"},
        ]}, source)
        source_item = app.provider_formats(video, source)
        key = self.server.scans.put([source_item])

        def ffmpeg(command, **_):
            inputs = [Path(command[index + 1]).read_bytes() for index, flag in enumerate(command) if flag == "-i"]
            self.assertEqual(inputs, [SEPARATE_VIDEO, SEPARATE_AUDIO])
            Path(command[-1]).write_bytes(VIDEO_BYTES)

        with patch("app.ffmpeg_executable", return_value="ffmpeg"), patch("app.subprocess.run", side_effect=ffmpeg) as run:
            for index in (0, 1):
                with self.request(f"/api/file/{key}/0?format={index}") as response:
                    self.assertEqual(response.status, 200)
                    self.assertEqual(response.headers.get_content_type(), "video/mp4")
                    self.assertEqual(response.read(), VIDEO_BYTES)
        original, generated = [call.args[0] for call in run.call_args_list]
        self.assertIn("copy", original)
        self.assertNotIn("-vf", original)
        self.assertIn("1:a:0", generated)
        self.assertIn("scale=-2:1080", generated)
        self.assertIn("libx264", generated)

    def test_generic_html_extractor_adds_embedded_video_to_page_images(self):
        url = "http://example.test/embedded"
        item = app.providers.best_media({
            "url": "http://example.test/assets/trip.mp4", "ext": "mp4", "height": 720,
        }, url)
        with patch("app.providers.resolve", side_effect=[{}, {"matched": True, "items": [item]}]) as resolver:
            with self.request("/api/collect", {"urls": [url]}) as response:
                data = json.load(response)
        self.assertEqual([entry["kind"] for entry in data["items"]], ["image", "video"])
        self.assertEqual(data["items"][1]["height"], 720)
        self.assertEqual(resolver.call_args_list[0].args, (url,))
        resolver.assert_called_with(url, generic=True)

    def test_separate_audio_variants_prepare_play_and_download_without_video_or_ffmpeg(self):
        watch = "https://www.youtube.com/watch?v=AbCdEf_1234"
        base = "http://example.test/assets/"
        sound = {"format_id": "140", "url": base + "sound.m4a", "vcodec": "none",
                 "ext": "mp4", "acodec": "mp4a.40.2", "abr": 127.7, "audio_channels": 2,
                 "language": "en", "language_preference": 10}
        dub = {**sound, "format_id": "140-drc", "language": "fr", "language_preference": 0}
        video = {"url": base + "trip.mp4", "ext": "mp4", "acodec": "none", "height": 720}
        entry = app.providers.best_media({"formats": [dub, video, sound], "title": "Track"}, watch)
        companion = entry.pop("audio_item")
        with patch("app.providers.resolve", return_value={"items": [entry, companion]}), patch(
            "app.ffmpeg_executable", return_value=None
        ), self.request("/api/collect", {"urls": [watch]}) as response:
            result = json.load(response)
        self.assertTrue(result["audioTracks"])
        self.assertFalse(result["ffmpeg"])
        self.assertEqual([item["kind"] for item in result["items"]], ["video", "audio"])
        audio = result["items"][1]
        variants = audio["variants"]
        self.assertEqual([row["language"] for row in variants], ["en", "fr"])
        self.assertEqual([row["drc"] for row in variants], [False, True])
        self.assertEqual((audio["format"], audio["audioChannels"], audio["codec"], audio["bitrate"]),
                         ("M4A", 2, "mp4a.40.2", 128))
        self.assertFalse(any(row["merge"] or row["transcode"] for row in variants))
        with self.request(f"/api/prepare/{result['scan']}/{audio['id']}", {"format": 1}) as response:
            ready = self.wait_prepared(json.load(response)["ticket"])
        with self.request(ready["url"] + "?inline=1", byte_range="bytes=2-5") as response:
            self.assertEqual(response.status, 206)
            self.assertEqual(response.getheader("Content-Disposition"), "inline")
            self.assertEqual(response.headers.get_content_type(), "audio/mp4")
            self.assertEqual(response.read(), SEPARATE_AUDIO[2:6])
        with self.request(ready["url"]) as response:
            self.assertEqual(response.headers.get_filename(), "Track.m4a")
            self.assertEqual(response.read(), SEPARATE_AUDIO)
        selected = app.provider_formats(companion, watch).select_format(1)
        renewed = app.providers.best_media({"formats": [sound, {**dub, "url": base + "fresh", "abr": 126}]},
                                            watch, format_ids=("140-drc",))
        with patch("app.providers.resolve", return_value={"items": [renewed]}) as resolve:
            restored = app.refresh_selected_video(selected)
        self.assertEqual((restored.url, restored.language, restored.drc), (base + "fresh", "fr", True))
        resolve.assert_called_once_with(watch, format_ids=("140-drc",), check_cancelled=None)

    def test_pornhub_upstream_410_is_preserved(self):
        url = "https://cn.pornhub.com/view_video.php?viewkey=ph00000000000"
        missing = {"error": "upstream_status", "detail": 410}
        with patch("app.providers.resolve", return_value={"matched": True, "issues": [missing]}) as resolver:
            with self.request("/api/collect", {"urls": [url]}) as response:
                data = json.load(response)
        self.assertEqual(data["items"], [])
        self.assertEqual(data["sources"][0]["host"], "cn.pornhub.com")
        self.assertEqual(data["sources"][0]["issues"], [missing])
        resolver.assert_called_once_with(url)

    def test_youtube_dns_failure_is_reported_by_extractor(self):
        wrapper = RuntimeError("Resolution failed inside the extractor")
        wrapper.__cause__ = socket.gaierror(11001, "getaddrinfo failed")
        with patch("app.providers.video_items", side_effect=wrapper):
            result = app.providers.inspect_link("https://youtu.be/AbCdEf_1234?si=example")
        self.assertTrue(result["matched"])
        self.assertEqual(result["issues"], [{"error": "dns_failed", "detail": "yt-dlp"}])


if __name__ == "__main__":
    unittest.main()
