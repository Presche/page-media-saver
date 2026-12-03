"""Exercise interrupted media reads without a network dependency."""

from contextlib import contextmanager
from dataclasses import replace
import errno
from http.client import HTTPResponse
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import threading
import time
import unittest
from unittest.mock import patch

import app
from test_app import MemorySocket


URL = "https://example.test/sample"


def scripted_fetch(replies, requests, targets=None):
    replies = iter(replies)

    @contextmanager
    def fetch(url, headers):
        requests.append(dict(headers))
        if targets is not None:
            targets.append(url)
        reply = next(replies)
        if isinstance(reply, Exception):
            raise reply
        final, status, fields, body = reply
        wire = f"HTTP/1.1 {status} TEST\r\n{fields}\r\n\r\n".encode() + body
        with HTTPResponse(MemorySocket(wire)) as response:
            response.begin()
            yield final, response

    return patch("app.fetch", fetch)


class TransferRecoveryTests(unittest.TestCase):
    def test_relocated_googlevideo_range_is_discarded_until_prefix_verifies(self):
        source = "https://origin.googlevideo.com/signed"
        first = "https://edge1.googlevideo.com/video"
        other = "https://edge2.googlevideo.com/video"
        fields = 'Content-Type: video/webm\r\nETag: "a"\r\n'
        for prefix in (b"abc", b"bad"):
            replies = [(first, 206, fields + "Content-Range: bytes 0-2/8\r\nContent-Length: 3", b"abc"),
                       (other, 206, fields + "Content-Range: bytes 3-7/8\r\nContent-Length: 5", b"WRONG"),
                       (other, 200, 'Content-Type: application/octet-stream\r\nETag: "b"\r\nContent-Length: 8', prefix + b"defgh")]
            requests, targets, output = [], [], io.BytesIO()
            with self.subTest(prefix=prefix), scripted_fetch(replies, requests, targets):
                with app.fetch_media(source, {}, time.monotonic() + 5, direct_track=True) as (_, reader):
                    if prefix == b"abc":
                        app.copy_bounded(reader, output, 8)
                        self.assertEqual(output.getvalue(), b"abcdefgh")
                    else:
                        with self.assertRaises(app.AppError) as result:
                            app.copy_bounded(reader, output, 8)
                        self.assertEqual((result.exception.code, result.exception.detail), ("source_changed", "prefix"))
                        self.assertEqual(output.getvalue(), b"abc")
            self.assertEqual(targets, [source, first, source])
            self.assertEqual(requests[-2:], [{"Range": "bytes=3-7", "If-Range": '"a"'}, {}])

    def test_conditional_range_can_omit_original_representation_headers(self):
        headers = 'Content-Type: audio/mp4\r\nETag: "one"'
        replies = [(URL, 200, headers + "\r\nContent-Length: 8", b"abc"),
                   (URL, 206, "Content-Range: bytes 3-7/8\r\nContent-Length: 5", b"defgh")]
        requests, output = [], io.BytesIO()
        with scripted_fetch(replies, requests):
            with app.fetch_media(URL, {}, time.monotonic() + 5) as (_, reader):
                app.copy_bounded(reader, output, 8)
        self.assertEqual(requests[1], {"Range": "bytes=3-", "If-Range": '"one"'})
        self.assertEqual(output.getvalue(), b"abcdefgh")

    def test_whole_replay_with_chunked_framing_still_checks_final_length(self):
        for body in (b"abcde", b"abcdef"):
            replies = [(URL, 200, 'Content-Type: video/mp4\r\nContent-Length: 5\r\nETag: "v1"', b"ab"),
                       (URL, 200, 'Content-Type: video/mp4\r\nTransfer-Encoding: chunked\r\nETag: "v2"',
                        f"{len(body):X}\r\n".encode() + body + b"\r\n0\r\n\r\n")]
            output = io.BytesIO()
            with self.subTest(body=body), scripted_fetch(replies, []):
                with app.fetch_media(URL, {}, time.monotonic() + 5) as (_, reader):
                    if body == b"abcde":
                        app.copy_bounded(reader, output, 5)
                        self.assertEqual(output.getvalue(), body)
                    else:
                        with self.assertRaises(app.AppError) as result:
                            app.copy_bounded(reader, output, 5)
                        self.assertEqual(result.exception.detail, "length")

    def hls_source(self, edge):
        pieces = tuple(f"https://{edge}.googlevideo.com/videoplayback/id/opaque/itag/625/source/youtube/"
                       f"sgovp/common/govp/g{i}/gosq/{i}/file/seg.mp4" for i in range(10))
        playlist = app.HlsPlaylist(pieces, True, ("#EXTM3U", "#EXT-X-MAP", "#EXTINF:2", "#EXT-X-ENDLIST"))
        track = app.Track(f"https://{edge}.googlevideo.com/playlist", "video", "mp4", "hls", (), (), "625")
        audio = app.Track("https://media.example/sound.m4a", "audio", "m4a", "file", (), (), "140")
        item = app.Media(track.url, "video", suffix="mp4", tracks=(track, audio),
                         source_page="https://www.youtube.com/watch?v=_GXoaAiBBts")
        return item, playlist

    def test_refresh_stalled_hls_piece_preserves_prior_pieces_audio_and_partial_prefix(self):
        old, first = self.hls_source("old")
        fresh, second = self.hls_source("fresh")
        payloads = [b"\x00\x00\x00\x18ftyp" + bytes([i]) * 25 for i in range(10)]
        stalled = 8
        called = []

        @contextmanager
        def fetch_media(url, _headers, _deadline, _progress, **_options):
            called.append(url)
            audio = url == old.tracks[1].url
            piece = None if audio else (first.segments if url in first.segments else second.segments).index(url)
            body = b"sound" if audio else payloads[piece]
            mime = "audio/mp4" if audio else "video/mp4"
            wire = f"HTTP/1.0 200 OK\r\nContent-Type: {mime}\r\nContent-Length: {len(body)}\r\n\r\n".encode()
            with HTTPResponse(MemorySocket(wire + body)) as response:
                response.begin()
                if url == first.segments[stalled]:
                    read = response.read1
                    def read_then_stall(size):
                        if response.length != len(body):
                            raise app.AppError("source_timeout", 502)
                        return read(min(size, 4))
                    response.read1 = read_then_stall
                yield url, SimpleNamespace(headers=response.headers, length=len(body), read1=response.read1)

        playlists = {old.tracks[0].url: first, fresh.tracks[0].url: second}
        transfer = app.Transfer()
        with TemporaryDirectory() as root, patch("app.fetch_media", fetch_media), \
                patch("app.load_hls_playlist", side_effect=lambda url, *_a, **_k: playlists[url]), \
                patch("app.refresh_selected_video", return_value=fresh) as refresh:
            paths = [Path(root) / "video", Path(root) / "audio"]
            size = sum(map(len, payloads)) + 5
            app.download_tracks(old.tracks, paths, size, time.monotonic() + 5, transfer, old)
            self.assertEqual(paths[0].read_bytes(), b"".join(payloads))
            self.assertEqual(paths[1].read_bytes(), b"sound")
            self.assertEqual(transfer.bytes, size)
        refresh.assert_called_once()
        self.assertEqual(called.count(old.tracks[1].url), 1)
        for i in range(stalled):
            self.assertEqual(called.count(first.segments[i]) + called.count(second.segments[i]), 1)
        self.assertEqual(called.count(first.segments[stalled]), 1)
        self.assertEqual(called.count(second.segments[stalled]), 1)
        self.assertEqual((transfer.segments_done, transfer.segments_total), (10, 10))

    def test_refresh_rejects_changed_hls_timeline_or_media_identity(self):
        old, first = self.hls_source("old")
        fresh, second = self.hls_source("fresh")
        different_id = list(second.segments)
        different_id[4] = different_id[4].replace("gosq/4", "gosq/5")
        for changed in (replace(second, timeline=("#EXT-X-MEDIA-SEQUENCE:42",)),
                        replace(second, segments=tuple(different_id))):
            renewal = app.RenewableHls(first, old.tracks[0], old)
            with patch("app.refresh_selected_video", return_value=fresh), patch("app.load_hls_playlist", return_value=changed):
                with self.assertRaises(app.AppError) as result:
                    renewal.renew(renewal.current, 4, app.AppError("source_timeout", 502), lambda _: None, None)
            self.assertEqual(result.exception.code, "source_changed")
            self.assertEqual(renewal.current[0], first.segments)

    def test_hls_duration_precision_and_display_titles_do_not_change_timeline(self):
        def timeline(duration):
            body = ("#EXTM3U\n#EXT-X-MEDIA-SEQUENCE:7\n" + duration + "\npart.ts\n#EXT-X-ENDLIST\n").encode()
            reply = (URL, 200, f"Content-Type: application/vnd.apple.mpegurl\r\nContent-Length: {len(body)}", body)
            with scripted_fetch([reply], []):
                return app.load_hls_playlist(URL, {}).timeline
        self.assertEqual(timeline("#EXTINF:6.20,segment title"), timeline("#EXTINF:6.20000,"))
        self.assertNotEqual(timeline("#EXTINF:6.20,"), timeline("#EXTINF:6.20001,"))

    def test_googlevideo_direct_audio_reads_contiguous_bounded_ranges(self):
        source = "https://cdn.googlevideo.com/signed"
        window = 2 * app.MIB
        total = window + 17
        common = ("Content-Type: audio/webm\r\nDate: Wed, 02 Dec 2026 10:00:00 GMT\r\n"
                  "Last-Modified: Mon, 02 Nov 2026 10:00:00 GMT")
        blocks = [b"a" * window, b"b" * 17]
        replies = [
            (source, 206, f"{common}\r\nContent-Range: bytes 0-{window - 1}/{total}\r\nContent-Length: {window}", blocks[0]),
            (source, 206, f"{common}\r\nContent-Range: bytes {window}-{total - 1}/{total}\r\nContent-Length: 17", blocks[1]),
        ]
        requests, output = [], io.BytesIO()
        with scripted_fetch(replies, requests):
            with app.fetch_media(source, {}, time.monotonic() + 5, direct_track=True) as (_, response):
                self.assertEqual(response.length, total)
                self.assertEqual(app.copy_bounded(response, output, total), total)
        self.assertEqual(requests, [{"Range": f"bytes=0-{window - 1}"},
                                    {"Range": f"bytes={window}-{total - 1}",
                                     "If-Range": "Mon, 02 Nov 2026 10:00:00 GMT"}])
        self.assertEqual(output.getvalue(), b"".join(blocks))

    def test_ranged_prefix_without_validator_restarts_as_whole_file(self):
        source = "https://cdn.googlevideo.com/signed"
        window = 2 * app.MIB
        total = window + 1
        response = b"a" * total
        replies = [
            (source, 206, f"Content-Type: video/mp4\r\nContent-Range: bytes 0-{window - 1}/{total}\r\nContent-Length: {window}", response[:-1]),
            (source, 200, f"Content-Type: video/mp4\r\nContent-Length: {total}", response),
        ]
        requests, output = [], io.BytesIO()
        with scripted_fetch(replies, requests):
            with app.fetch_media(source, {}, time.monotonic() + 5, direct_track=True) as (_, body):
                self.assertEqual(app.copy_bounded(body, output, total), total)
        self.assertEqual(requests, [{"Range": f"bytes=0-{window - 1}"}, {}])
        self.assertEqual(output.getvalue(), response)

    def test_range_rejected_uses_normal_request_once_and_preserves_origin_denial(self):
        source = "https://cdn.googlevideo.com/signed"
        denied = app.AppError("upstream_status", 502, 403)
        good = (source, 200, "Content-Type: audio/webm\r\nContent-Length: 3", b"ogg")
        for second in (good, denied):
            requests = []
            with self.subTest(second=second), scripted_fetch([denied, second], requests):
                if second is denied:
                    with self.assertRaises(app.AppError) as result:
                        with app.fetch_media(source, {}, time.monotonic() + 2, direct_track=True):
                            self.fail("Expected the normal GET to remain forbidden")
                    self.assertEqual(result.exception.detail, 403)
                else:
                    with app.fetch_media(source, {}, time.monotonic() + 2, direct_track=True) as (_, body):
                        self.assertEqual(body.read1(3), b"ogg")
            self.assertEqual(requests, [{"Range": f"bytes=0-{2 * app.MIB - 1}"}, {}])

    def test_audio_track_resumes_exact_remaining_range(self):
        requests = []
        headers = 'Content-Type: audio/mp4\r\nETag: "version-one"'
        responses = [(URL, 200, headers + "\r\nContent-Length: 8", b"abc"),
                     (URL, 206, headers + "\r\nContent-Range: bytes 3-7/8\r\nContent-Length: 5", b"defgh")]
        track = app.Track(URL, "audio", "m4a", "file", (), ())
        output = io.BytesIO()
        transfer = app.Transfer()
        with scripted_fetch(responses, requests):
            suffix, _, size = app.copy_track(track, output, 8, time.monotonic() + 5, transfer.advance)
        self.assertEqual((suffix, size, output.getvalue()), ("m4a", 8, b"abcdefgh"))
        self.assertEqual(requests, [{}, {"Range": "bytes=3-", "If-Range": '"version-one"'}])
        self.assertEqual(transfer.snapshot()["bytes"], 8)

    def test_partial_chunked_segment_retry_without_validator_counts_bytes_once(self):
        headers = "Content-Type: video/mp4\r\nTransfer-Encoding: chunked"
        responses = [(URL, 200, headers, b"3\r\nabc\r\n"),
                     (URL, 200, headers, b"8\r\nabcdefgh\r\n0\r\n\r\n")]
        requests, output, transfer = [], io.BytesIO(), app.Transfer()
        with scripted_fetch(responses, requests):
            size = app.copy_segments([URL], (), output, 8, time.monotonic() + 5, transfer.advance, transfer)
        self.assertEqual(requests, [{}, {}])
        self.assertEqual((size, output.getvalue()), (8, b"abcdefgh"))
        self.assertEqual((transfer.bytes, transfer.segments_done), (8, 1))

    def test_recovery_rejects_changed_content_and_invalid_ranges(self):
        basic = "Content-Type: video/mp4\r\nContent-Length: 8"
        strong = basic + '\r\nETag: "one"'
        correct = 'Content-Type: video/mp4\r\nETag: "one"\r\nContent-Length: 5\r\nContent-Range: bytes 3-7/8'
        for first, second in (
            (basic, (URL, 200, basic, b"BADdefgh")),
            (strong, (URL, 206, correct.replace("3-7", "2-6"), b"defgh")),
            (strong, (URL, 206, correct.replace('"one"', '"two"'), b"defgh")),
            (strong, ("https://other.test/sample", 206, correct, b"defgh")),
        ):
            with self.subTest(second=second[:2]), scripted_fetch([(URL, 200, first, b"abc"), second], []):
                with self.assertRaises(app.AppError) as result:
                    with app.fetch_media(URL, {}, time.monotonic() + 4) as (_, source):
                        app.copy_bounded(source, io.BytesIO(), 8)
                self.assertEqual(result.exception.code, "source_changed")

    def test_buffered_file_releases_origin_connection_before_ready(self):
        slot = threading.BoundedSemaphore(1)
        reply = (URL, 200, "Content-Type: video/mp4\r\nContent-Length: 5", b"video")
        with patch("app.MEDIA_CONNECTIONS", slot), scripted_fetch([reply], []):
            with app.media_file(app.Media(URL, "video"), 5) as (_, _, _, ready):
                self.assertTrue(slot.acquire(blocking=False))
                slot.release()
                self.assertEqual(ready.read(), b"video")

    def test_full_disk_error_survives_transfer_context(self):
        class FullDisk(io.BytesIO):
            def write(self, _):
                raise OSError(errno.ENOSPC, "disk full")

        reply = (URL, 200, "Content-Type: video/mp4\r\nContent-Length: 5", b"video")
        with scripted_fetch([reply], []), patch("app.SpooledTemporaryFile", return_value=FullDisk()):
            with self.assertRaises(app.AppError) as result:
                with app.media_file(app.Media(URL, "video"), 5):
                    self.fail("An incomplete download must not become ready")
        self.assertEqual((result.exception.code, result.exception.status), ("disk_full", 507))
