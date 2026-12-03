"""Local recovery must deliver the chosen language for the correct recording."""
from contextlib import contextmanager
from dataclasses import replace
from email.message import Message
from io import BytesIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

import app
import caption_translation as translation


BASE = "https://www.youtube.com/api/timedtext?v=Example1234&lang=en&kind=asr"
SOURCE = app.Media(BASE, "subtitle", label="English", suffix="vtt", language="en-orig")
TARGET = replace(SOURCE, url=BASE + "&tlang=zh-Hans", language="zh-Hans-en-nP7-2PuUl7o",
                 target_language="zh-Hans-en-nP7-2PuUl7o", translated=True)
VIDEO = app.Media("https://example.org/film.mp4", "video", suffix="mp4", subtitle_urls=(SOURCE.url, TARGET.url))
NATIVE = b"WEBVTT\n\n00:00:00.100 --> 00:00:00.900\nI am reading a beautiful book.\n"
LOCAL = NATIVE.replace(b"I am reading a beautiful book.", "我在读一本好书。".encode())


class CaptionRecoveryTest(unittest.TestCase):
    def setUp(self):
        self.enter = patch.object(app, "CAPTION_CACHE", app.CaptionCache())
        self.enter.start()
        self.addCleanup(self.enter.stop)

    def test_exact_origin_and_target_must_match(self):
        foreign = replace(SOURCE, url=SOURCE.url.replace("Example1234", "Another1234"))
        other_track = replace(SOURCE, url=SOURCE.url.replace("kind=asr", "name=commentary"))
        with patch.object(translation, "installed", side_effect=lambda target: target == "zh-Hans"):
            for candidate in (foreign, other_track, replace(SOURCE, translated=True)):
                self.assertIsNone(app.match_original_caption(TARGET, [candidate]).caption_source)
            self.assertIsNone(app.match_original_caption(TARGET, [SOURCE], [TARGET.url]).caption_source)
            self.assertIs(app.select_download([VIDEO, SOURCE, TARGET], 0, 0, 2).embedded_subtitle.caption_source, SOURCE)
            self.assertIs(app.select_download([VIDEO, SOURCE, TARGET], 2, 0).caption_source, SOURCE)
            self.assertIsNone(app.match_original_caption(replace(TARGET, target_language="zh-Hant"), [SOURCE]).caption_source)
            self.assertIsNone(app.match_original_caption(SOURCE, [SOURCE]).caption_source)
        with patch.object(translation, "installed", return_value=False):
            self.assertIsNone(app.match_original_caption(TARGET, [SOURCE]).caption_source)

    def origin(self, errors, data=NATIVE):
        requests = []
        @contextmanager
        def fetch(url, *args, **kwargs):
            requests.append(url)
            self.assertEqual(kwargs["source_stage"], "subtitle")
            if url in errors:
                raise app.AppError("upstream_status", 502, errors[url], 17, "subtitle")
            stream = BytesIO(data)
            stream.headers = Message()
            stream.headers["Content-Type"] = "text/vtt"
            stream.length = len(data)
            yield url, stream
        return requests, fetch

    def test_429_then_cached_vtt_and_ready_provenance(self):
        track = replace(TARGET, caption_source=SOURCE)
        requests, fetch = self.origin({TARGET.url: 429})
        def process(command, timeout, transfer):
            self.assertEqual(transfer.snapshot()["stage"], "translatingSubtitles")
            self.assertEqual(command[-3], "zh-Hans")
            self.assertEqual(Path(command[-2]).read_bytes(), NATIVE)
            Path(command[-1]).write_bytes(LOCAL)
        with patch("app.fetch_media", fetch), patch("app.run_media_process", side_effect=process) as translate:
            for stream in (True, False):
                transfer = app.Transfer()
                with app.media_file(track, app.MIB, stream=stream, transfer=transfer) as (_, mime, size, src):
                    self.assertEqual((mime, size, src.read()), ("text/vtt", len(LOCAL), LOCAL))
                self.assertEqual(transfer.snapshot()["captionTranslation"], "zh-Hans")
            translate.assert_called_once()
        self.assertEqual(requests, [TARGET.url, SOURCE.url])

    def test_official_success_and_non_rate_errors_do_not_start_translation(self):
        track = replace(TARGET, caption_source=SOURCE)
        for code in (200, 401, 403, 410):
            with self.subTest(code=code):
                requests, fetch = self.origin({} if code == 200 else {TARGET.url: code}, data=LOCAL)
                transfer = app.Transfer()
                with patch("app.fetch_media", fetch), patch("app.run_media_process") as worker:
                    if code == 200:
                        with app.media_file(track, app.MIB, transfer=transfer) as (_, _, _, src):
                            self.assertEqual(src.read(), LOCAL)
                    else:
                        with self.assertRaises(app.AppError) as caught, app.media_file(track, app.MIB):
                            pass
                        self.assertEqual(caught.exception.detail, code)
                    self.assertNotIn("captionTranslation", transfer.snapshot())
                    worker.assert_not_called()
                self.assertEqual(requests, [TARGET.url])

    def test_original_also_limited_keeps_the_real_wait_and_never_returns_plain_video(self):
        requests, fetch = self.origin({TARGET.url: 429, SOURCE.url: 429})
        with patch("app.fetch_media", fetch), patch("app.run_media_process") as worker:
            with self.assertRaises(app.AppError) as caught, app.media_file(replace(TARGET, caption_source=SOURCE), app.MIB):
                pass
            self.assertEqual(caught.exception.payload(), {
                "error": "upstream_status", "detail": 429, "retryAfter": 17, "sourceStage": "originalSubtitle"})
            worker.assert_not_called()
        self.assertEqual(requests, [TARGET.url, SOURCE.url])
        self.assertIsNone(app.CAPTION_CACHE.get(TARGET))

    def test_rolling_markers_and_line_breaks_keep_timing_and_text(self):
        original = (b"WEBVTT\nKind: captions\n\n00:01.000 --> 00:02.150 align:start\n \n"
                    b"Hello<00:01.200><c> world</c>\n\n00:02.150 --> 00:02.160\nHello world\n \n\n"
                    b"00:02.160 --> 00:03.500\nHello world\n1 &lt; 2\n")
        self.assertEqual(translation.read_cues(original), [
            ("00:01.000 --> 00:02.150", ["Hello world"]),
            ("00:02.150 --> 00:02.160", ["Hello world"]),
            ("00:02.160 --> 00:03.500", ["Hello world", "1 < 2"])])
        self.assertEqual(translation.read_cues(b"1\r\n00:00:01,250 --> 00:00:02,500\r\nTwo\r\nlines\r\n"),
                         [("00:00:01.250 --> 00:00:02.500", ["Two lines"])])
        self.assertEqual(translation.read_cues(b"WEBVTT\n\n00:01.250 --> 00:02.500\n\nThe next line\n"),
                         [("00:01.250 --> 00:02.500", ["The next line"])])
        self.assertEqual(translation.supported_target("nl-en-nP7-2PuUl7o"), "nl")
        self.assertIsNone(translation.supported_target("af"))
        self.assertIsNone(translation.supported_target("zh-Hant-en-nP7-2PuUl7o"))

    def test_model_installation_rejects_an_incomplete_package(self):
        with TemporaryDirectory() as folder, patch.object(translation, "MODEL_DIR", Path(folder)/"packs"):
            archive = Path(folder)/"incomplete"
            archive.write_bytes(b"not a language package")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                translation.install_model("nl", archive=archive)
            self.assertFalse(translation.model_path("nl").exists())

    def test_lyrics_keep_notation_out_of_model_input(self):
        self.assertEqual(translation.spoken_phrase("♪ I WAS ON THE TRAIN ♪"), ("♪ ", "I was on the train", " ♪"))
        self.assertEqual(translation.spoken_phrase("- COME WITH ME"), ("- ", "Come with me", ""))
        self.assertEqual(translation.spoken_phrase("♪ ♪"), ("", "♪ ♪", ""))
        self.assertEqual(translation.spoken_phrase("NASA"), ("", "NASA", ""))

    def test_substantial_english_output_is_not_marked_as_a_dutch_translation(self):
        lines = [f"I am testing the language of caption number {i}." for i in range(12)]
        module = MagicMock()
        identify = module.LanguageIdentifier.from_model_file.return_value.classify
        identify.return_value = ("en", 1.0)
        with patch.dict(sys.modules, {"py3langid.langid": module}):
            with self.assertRaisesRegex(ValueError, "selected language"):
                translation.verify_language(lines, lines, "nl")
            identify.reset_mock()
            translation.verify_language(["NASA"], ["NASA"], "nl")
            identify.assert_not_called()
