"""Exercise subtitle selection and server-side remux without contacting an origin."""
from contextlib import contextmanager
from dataclasses import replace
from email.message import Message
from io import BytesIO
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import app
import test_app


CAPTION = b"WEBVTT\n\n00:00:00.100 --> 00:00:00.500\nA subtitle track\n"


class SubtitleMuxTest(unittest.TestCase):
    setUp = test_app.AppTest.setUp
    request = test_app.AppTest.request
    wait_prepared = test_app.AppTest.wait_prepared

    video = app.Media("https://example.test/movie.mp4", "video", "Movie", suffix="mp4", height=720,
                      subtitle_urls=("https://example.test/en.vtt",))
    caption = app.Media("https://example.test/en.vtt", "subtitle", suffix="vtt", language="en")

    def test_validation_uses_scan_membership_and_applies_to_variant(self):
        video = replace(self.video, variants=(replace(self.video, suffix="webm", height=1080, subtitle_urls=()),))
        foreign = replace(self.caption, url="https://example.test/other.vtt")
        items = [video, self.caption, foreign]
        scan = self.server.scans.put(items)
        self.assertEqual(app.display_items(items)[0]["variants"][1]["subtitleFormat"], "WEBM")
        self.assertEqual(app.select_download(items, 0, 1, 1).embedded_subtitle, self.caption)
        for selection in (-1, 0, 2, 999, True, "1"):
            with self.subTest(selection=selection):
                with self.request(f"/api/prepare/{scan}/0", {"format": 1, "subtitle": selection}) as response:
                    self.assertEqual((response.status, json.load(response)["error"]), (400, "invalid_selection"))
        for mapping in ({"0": 2}, {"1": 1}):
            with self.request(f"/api/archive/{scan}", {"items": [0], "subtitles": mapping}) as response:
                self.assertEqual((response.status, json.load(response)["error"]), (400, "invalid_selection"))

    def test_mistyped_subtitle_fails_before_downloading_large_video(self):
        subtitle = replace(self.caption, url="https://example.test/mistyped.vtt")
        video = replace(self.video, subtitle_urls=(subtitle.url,))
        scan = self.server.scans.put([video, subtitle])
        origin = self.origin({subtitle.url: ("text/vtt", b"WEBVTT\n\n")})
        with patch("app.fetch_media", side_effect=origin) as fetch, patch("app.ffmpeg_executable", return_value="unused"):
            ticket = self.start(scan, subtitle=1)
            self.assertEqual(self.wait_prepared(ticket)["error"], "subtitle_merge_failed")
        self.assertEqual([call.args[0] for call in fetch.call_args_list], [subtitle.url])

    def start(self, scan, **options):
        with self.request(f"/api/prepare/{scan}/0", options) as response:
            self.assertEqual(response.status, 202)
            return json.load(response)["ticket"]

    @staticmethod
    def origin(responses):
        @contextmanager
        def fetch(url, *args, **kwargs):
            mime, data = responses[url]
            stream = BytesIO(data)
            stream.headers = Message()
            stream.headers["Content-Type"] = mime
            stream.length = len(data)
            yield url, stream
        return fetch

    @unittest.skipUnless(app.ffmpeg_executable(), "FFmpeg is required")
    def test_mp4_contains_selectable_caption_and_unchanged_media_streams(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "source.mp4"
            command = [app.ffmpeg_executable(), "-nostdin", "-v", "error"]
            subprocess.run(command + ["-f", "lavfi", "-i", "testsrc2=size=128x72:rate=25",
                           "-f", "lavfi", "-i", "sine=frequency=440", "-c:v", "libx264", "-threads", "1",
                           "-c:a", "aac", "-t", "1", str(source)], check=True)
            original = source.read_bytes()
            scan = self.server.scans.put([self.video, self.caption])
            responses = {self.video.url: ("video/mp4", original), self.caption.url: ("text/vtt", CAPTION)}
            with patch("app.fetch_media", side_effect=self.origin(responses)):
                ticket = self.start(scan, subtitle=1)
                repeated = self.start(scan, subtitle=1)
                plain = self.start(scan)
                jobs = self.server.prepared.entries
                self.assertIs(jobs[ticket.rsplit("/", 1)[1]].job, jobs[repeated.rsplit("/", 1)[1]].job)
                self.assertIsNot(jobs[ticket.rsplit("/", 1)[1]].job, jobs[plain.rsplit("/", 1)[1]].job)
                ready = self.wait_prepared(ticket)
                with self.request(ready["url"]) as response:
                    self.assertEqual(response.headers.get_content_type(), "video/mp4")
                    merged = response.read()
                with self.request(self.wait_prepared(plain)["url"]) as response:
                    self.assertEqual(response.read(), original)
                with self.request(f"/api/archive/{scan}", {"items": [0], "subtitles": {"0": 1}}) as response:
                    with ZipFile(BytesIO(response.read())) as archive:
                        self.assertEqual(archive.namelist(), [ready["name"]])
                        self.assertEqual(archive.read(ready["name"]), merged)
            output = root / ready["name"]
            output.write_bytes(merged)
            subtitle = subprocess.check_output(command + ["-i", str(output), "-map", "0:s:0", "-f", "webvtt", "-"])
            self.assertIn(b"A subtitle track", subtitle)
            self.assertIn(b"00:00.100 --> 00:00.500", subtitle)
            def hashes(path):
                return subprocess.check_output(command + ["-i", str(path), "-map", "0:v:0", "-map", "0:a:0",
                                                         "-c", "copy", "-f", "streamhash", "-"])
            self.assertEqual(hashes(source), hashes(output))
