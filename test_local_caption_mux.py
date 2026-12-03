"""Exercise importing a user-owned full-length subtitle in a prepared video."""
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

import app
import test_app


CAPTION = "WEBVTT\n\n00:00:00.100 --> 00:00:00.500\nA local subtitle\n\n"


class LocalCaptionMuxTest(unittest.TestCase):
    setUp = test_app.AppTest.setUp
    request = test_app.AppTest.request
    wait_prepared = test_app.AppTest.wait_prepared

    video = app.Media("https://example.test/default.mp4", "video", "Movie", suffix="mp4", height=1080)

    def test_collection_advertises_local_caption_import(self):
        with patch("app.scan_collection", return_value=("Movie", [self.video], [])):
            with self.request("/api/collect", {"urls": [self.video.url]}) as response:
                self.assertTrue(json.load(response)["localCaptionImport"])

    def test_validation_precedes_preparation_and_preserves_other_body_limits(self):
        audio = app.Media("https://example.test/song.mp3", "audio", "Song", suffix="mp3")
        scan = self.server.scans.put([self.video, audio])
        prepare = f"/api/prepare/{scan}/0"
        invalid = [
            (prepare, {"localCaption": CAPTION, "subtitle": None}, 400, "invalid_selection"),
            (f"/api/prepare/{scan}/1", {"localCaption": CAPTION}, 400, "invalid_selection"),
            (prepare, {"localCaption": "file:///private/secret.vtt"}, 400, "captionInvalid"),
            (prepare, {"localCaption": "WEBVTT\n\n"}, 400, "captionInvalid"),
            (prepare, {"localCaption": CAPTION.replace("00:00:00.500", "00:00:00.001")}, 400, "captionInvalid"),
            (prepare, {"localCaption": CAPTION.replace("A local subtitle", "<b>unsafe markup</b>")}, 400, "captionInvalid"),
            (prepare, {"localCaption": CAPTION.replace("subtitle", "\x00")}, 400, "captionInvalid"),
            (prepare, {"localCaption": CAPTION.replace("subtitle", "\ud800")}, 400, "captionInvalid"),
            (prepare, {"localCaption": CAPTION + "x" * app.LOCAL_CAPTION_LIMIT}, 413, "captionTooLarge"),
            ("/api/collect", {"localCaption": CAPTION + "x" * app.JSON_BODY_LIMIT}, 400, "invalid_input"),
            (prepare, {"unused": "x" * app.JSON_BODY_LIMIT}, 400, "invalid_input"),
        ]
        with patch.object(self.server.prepared, "start") as start:
            for path, body, status, code in invalid:
                with self.subTest(path=path, status=status, code=code):
                    with self.request(path, body) as response:
                        self.assertEqual((response.status, json.load(response)["error"]), (status, code))
            start.assert_not_called()

    def test_prepare_accepts_valid_subtitle_above_the_general_json_limit(self):
        scan = self.server.scans.put([self.video])
        large = CAPTION + (CAPTION.split("\n\n", 1)[1].replace("A local subtitle", "x" * 30000) * 4)
        with patch.object(self.server.prepared, "start", return_value="fixture") as start:
            with self.request(f"/api/prepare/{scan}/0", {"localCaption": large}) as response:
                self.assertEqual((response.status, json.load(response)["ticket"]), (202, "/api/prepared/fixture"))
            self.assertGreater(len(start.call_args.args[0].embedded_subtitle.content), app.JSON_BODY_LIMIT)

    def test_local_subtitle_cap_is_utf8_bytes(self):
        with self.assertRaises(app.AppError) as invalid:
            app.local_subtitle(CAPTION.replace("A local subtitle", "é" * (app.LOCAL_CAPTION_LIMIT // 2)))
        self.assertEqual(invalid.exception.code, "captionTooLarge")

    @unittest.skipUnless(app.ffmpeg_executable(), "FFmpeg is required")
    def test_remux_preserves_selected_variant_and_does_not_request_remote_captions(self):
        variant = replace(self.video, url="https://example.test/chosen.mp4", height=72)
        scan = self.server.scans.put([replace(self.video, variants=(variant,))])
        command = [app.ffmpeg_executable(), "-nostdin", "-v", "error"]
        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "source.mp4"
            subprocess.run(command + ["-f", "lavfi", "-i", "testsrc2=size=128x72:rate=25",
                           "-f", "lavfi", "-i", "sine=frequency=440", "-c:v", "libx264", "-threads", "1",
                           "-c:a", "aac", "-t", "1", str(source)], check=True)
            content = source.read_bytes()

            @contextmanager
            def origin(url, *args, **kwargs):
                self.assertEqual(url, variant.url)
                stream = BytesIO(content)
                stream.headers = Message()
                stream.headers["Content-Type"] = "video/mp4"
                stream.length = len(content)
                yield url, stream

            tickets = []
            second = CAPTION.replace("A local subtitle", "Another local subtitle")
            with patch("app.fetch_media", side_effect=origin) as fetch:
                for caption in (CAPTION, CAPTION, second):
                    with self.request(f"/api/prepare/{scan}/0", {"format": 1, "localCaption": caption}) as response:
                        self.assertEqual(response.status, 202)
                        tickets.append(json.load(response)["ticket"])
                jobs = [self.server.prepared.entries[ticket.rsplit("/", 1)[1]].job for ticket in tickets]
                self.assertIs(jobs[0], jobs[1])
                self.assertIsNot(jobs[0], jobs[2])
                original_hashes = subprocess.check_output(command + ["-i", str(source), "-map", "0:v:0", "-map", "0:a:0",
                                                                     "-c", "copy", "-f", "streamhash", "-"])
                for i, (ticket, line) in enumerate(zip((tickets[0], tickets[2]), (b"A local subtitle", b"Another local subtitle"))):
                    ready = self.wait_prepared(ticket)
                    output = root / f"output-{i}.mp4"
                    with self.request(ready["url"]) as response:
                        self.assertEqual(response.headers.get_content_type(), "video/mp4")
                        output.write_bytes(response.read())
                    caption = subprocess.check_output(command + ["-i", str(output), "-map", "0:s:0", "-f", "webvtt", "-"])
                    self.assertIn(line, caption)
                    self.assertIn(b"00:00.100 --> 00:00.500", caption)
                    self.assertEqual(subprocess.check_output(command + ["-i", str(output), "-map", "0:v:0", "-map", "0:a:0",
                                                                       "-c", "copy", "-f", "streamhash", "-"]), original_hashes)
                self.assertEqual([result.args[0] for result in fetch.call_args_list], [variant.url, variant.url])
