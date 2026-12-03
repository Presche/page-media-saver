"""Exercise clip export through the HTTP server with real video and audio."""
from contextlib import contextmanager
from http.client import HTTPResponse
from io import BytesIO
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import app
from test_app import MemorySocket


class ClipSourceTest(unittest.TestCase):
    def test_clip_source_keeps_identifiers_and_drops_share_and_session_tokens(self):
        self.assertEqual(app.clip_source_url("https://youtu.be/iJHafIscEFM?si=some-share-token"),
                         "https://www.youtube.com/watch?v=iJHafIscEFM")
        self.assertEqual(app.clip_source_url("https://example.org/watch?viewkey=ab12&session=secret#time"),
                         "https://example.org/watch?viewkey=ab12")

    @unittest.skipUnless(app.ffmpeg_executable(), "FFmpeg is required")
    def test_range_export_keeps_original_resolution_and_reads_less_than_the_full_video(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "source.mp4"
            output = root / "selection.mp4"
            ffmpeg = app.ffmpeg_executable()
            subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=480x270:rate=24",
                            "-f", "lavfi", "-i", "sine=frequency=440", "-t", "90",
                            "-c:v", "libx264", "-preset", "ultrafast", "-threads", "2", "-g", "48",
                            "-minrate", "3M", "-maxrate", "3M", "-bufsize", "3M",
                            "-x264-params", "nal-hrd=cbr", "-c:a", "aac", str(source)], check=True)
            raw = source.read_bytes()
            url = "https://example.org/range.mp4"
            requests = []

            @contextmanager
            def origin(target, headers):
                self.assertEqual(target, url)
                start, end = app.requested_span(headers["Range"], len(raw))
                requests.append((start, end, headers.get("If-Range")))
                wire = (f'HTTP/1.1 206 Partial\r\nContent-Type: video/mp4\r\nETag: "sample"\r\n'
                        f"Content-Range: bytes {start}-{end}/{len(raw)}\r\n"
                        f"Content-Length: {end - start + 1}\r\n\r\n").encode() + raw[start:end+1]
                with HTTPResponse(MemorySocket(wire)) as response:
                    response.begin()
                    yield url, response

            item = app.Media(url, "video", "Range sample", suffix="mp4")
            with patch("app.fetch", origin), app.render_range_clip(item, 61000, 76000, "video") as result:
                _, mime, length, stream, source_bytes = result
                output.write_bytes(stream.read())
                self.assertEqual(output.stat().st_size, length)
                self.assertEqual(mime, "video/mp4")
            self.assertLess(source_bytes, len(raw) * 0.6)
            self.assertEqual(requests[0], (0, 0, None))
            self.assertTrue(all(tag == '"sample"' for _, _, tag in requests[1:]))
            decode = subprocess.run([ffmpeg, "-hide_banner", "-xerror", "-i", str(output),
                                     "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-"],
                                    check=True, capture_output=True, text=True)
            self.assertIn("Duration: 00:00:15.00", decode.stderr)
            self.assertIn("480x270", decode.stderr)

            def frame(path, second):
                return subprocess.check_output([ffmpeg, "-v", "error", "-ss", str(second), "-i", str(path),
                                                "-frames:v", "1", "-vf", "scale=32:18", "-threads", "1",
                                                "-f", "rawvideo", "-pix_fmt", "gray", "-"])

            reference = frame(source, 61)
            rendered = frame(output, 0)
            self.assertEqual(len(rendered), len(reference))
            self.assertLess(sum(abs(a - b) for a, b in zip(rendered, reference)) / len(reference), 2)


@unittest.skipUnless(app.ffmpeg_executable() and shutil.which("ffprobe"), "FFmpeg and ffprobe are required")
class ClipExportTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.server = app.MediaServer(("127.0.0.1", 0), False)
        thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)
        self.base = "http://127.0.0.1:" + str(self.server.server_port)
        self.origin = "https://www.youtube.com/watch?v=iJHafIscEFM"

    def request(self, path, data=None, **headers):
        body = json.dumps(data).encode() if data is not None else None
        headers = {"Content-Type": "application/json", "Origin": self.base, **headers}
        return urlopen(Request(self.base + path, data=body, headers=headers), timeout=15)

    def prepare(self, audio):
        source = Path(self.folder.name, "source.mp4")
        command = [app.ffmpeg_executable(), "-loglevel", "error", "-y", "-f", "lavfi",
                   "-i", "testsrc2=size=128x72:rate=25"]
        if audio:
            command.extend(["-f", "lavfi", "-i", "sine=frequency=440", "-c:a", "aac"])
        subprocess.run(command + ["-t", "4", "-c:v", "libx264", "-threads", "1", str(source)], check=True)
        raw = source.read_bytes()
        @contextmanager
        def prepared_media(*args, **kwargs):
            yield "test.mp4", "video/mp4", len(raw), BytesIO(raw)
        item = app.Media("https://example.org/test.mp4", "video", suffix="mp4", origin_page=self.origin)
        scan = self.server.scans.put([item])
        with patch("app.media_file", prepared_media):
            with self.request(f"/api/prepare/{scan}/0", {"format": 0}) as response:
                self.assertEqual(response.status, 202)
                ticket = json.load(response)["ticket"]
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                with self.request(ticket) as response:
                    state = json.load(response)
                if state.get("state") == "ready":
                    return raw, state["url"], ticket.replace("/prepared/", "/clip/")
                time.sleep(0.01)
            self.fail(f"Source preparation timed out: {state}")

    def export(self, route, mode):
        with self.request(route, {"startMs": 500, "endMs": 2500, "mode": mode}) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers.get_content_type(), "video/mp4" if mode == "video" else "audio/mp4")
            self.assertIn("0.500-2.500s", response.headers["Content-Disposition"])
            path = Path(self.folder.name, "export." + ("mp4" if mode == "video" else "m4a"))
            path.write_bytes(response.read())
        probe = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
            "stream=codec_name:format=duration:format_tags=comment", "-of", "json", str(path)]))
        self.assertAlmostEqual(float(probe["format"]["duration"]), 2.0, delta=0.06)
        self.assertEqual(probe["format"]["tags"]["comment"], "Source: " + self.origin + "\nRange: 0.500-2.500s")
        return [stream["codec_name"] for stream in probe["streams"]]

    def test_preview_clip_both_formats_and_original_download(self):
        raw, source, route = self.prepare(True)
        with self.request(source + "?inline=1", Range="bytes=0-31") as response:
            self.assertEqual(response.status, 206)
            self.assertEqual(response.headers["Content-Disposition"], "inline")
            self.assertEqual(response.read(), raw[:32])
        self.assertEqual(self.export(route, "video"), ["h264", "aac"])
        def frame(path, seconds):
            return subprocess.check_output([app.ffmpeg_executable(), "-v", "error", "-ss", str(seconds),
                "-i", str(Path(self.folder.name, path)), "-frames:v", "1", "-vf", "scale=32:18",
                "-threads", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"])
        first_frame = frame("export.mp4", 0)
        expected = frame("source.mp4", 0.5)
        beginning = frame("source.mp4", 0)
        self.assertEqual(len(first_frame), 32 * 18)
        def difference(reference):
            return sum(abs(a - b) for a, b in zip(first_frame, reference)) / len(first_frame)
        self.assertLess(difference(expected), 2)
        self.assertLess(difference(expected), difference(beginning))
        self.assertEqual(self.export(route, "audio"), ["aac"])
        for start, end in [(1000, 500), (0, 300001), (4000, 4500), (3500, 5000)]:
            with self.subTest(start=start, end=end), self.assertRaises(HTTPError) as ctx:
                self.request(route, {"startMs": start, "endMs": end, "mode": "video"})
            self.assertEqual(ctx.exception.code, 422)
            self.assertEqual(json.load(ctx.exception)["error"], "clip_range")
        with self.request(source) as response:
            self.assertEqual(response.read(), raw)

    def test_silent_video_and_missing_audio(self):
        _, _, route = self.prepare(False)
        self.assertEqual(self.export(route, "video"), ["h264"])
        with self.assertRaises(HTTPError) as ctx:
            self.request(route, {"startMs": 500, "endMs": 2500, "mode": "audio"})
        self.assertEqual(ctx.exception.code, 422)
        self.assertEqual(json.load(ctx.exception)["error"], "clip_no_audio")
