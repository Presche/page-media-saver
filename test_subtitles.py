"""Subtitle discovery and attachment delivery without any third-party network requests."""
from contextlib import contextmanager
from email.message import Message
from io import BytesIO
import json
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch
import zipfile

import app
import providers
import test_app


class SubtitleTest(unittest.TestCase):
    setUp = test_app.AppTest.setUp
    request = test_app.AppTest.request

    def test_html_track_scan_download_and_zip(self):
        page = "https://example.test/page"
        vtt = b"WEBVTT\n\n00:00:01.000 --> 00:00:02.500\nHello\n"
        body = (b'<video src="/film.mp4"><track src="/caption?lang=en" srclang="en" label="English">'
                b'<track kind="metadata" src="/stats.vtt"><track src="/restricted.m3u8"></video>')

        @contextmanager
        def fixture(url, *args, **kwargs):
            content, mime = (body, "text/html") if url == page else (vtt, "text/plain")
            response = BytesIO(content)
            response.length = len(content)
            response.headers = Message()
            response.headers["Content-Type"] = mime
            yield url, response

        with patch("app.fetch", fixture), patch("app.fetch_media", fixture), patch("providers.resolve", return_value={}):
            with self.request("/api/collect", {"urls": [page]}) as response:
                data = json.load(response)
            subtitles = [item for item in data["items"] if item["kind"] == "subtitle"]
            self.assertEqual(len(subtitles), 1)
            sub = subtitles[0]
            self.assertEqual((sub["name"], sub["language"], sub["format"]), ("English", "en", "VTT"))
            with self.request(f'/api/file/{data["scan"]}/{sub["id"]}') as response:
                self.assertEqual(response.status, 200)
                self.assertIn("English.vtt", response.headers["Content-Disposition"])
                self.assertEqual(response.read(), vtt)
            output = BytesIO()
            app.build_archive([self.server.scans.get(data["scan"])[sub["id"]]], output)
            with zipfile.ZipFile(output) as archive:
                self.assertEqual(archive.read("English.vtt"), vtt)

    def test_provider_manual_preferred_and_remaining_auto_languages_exportable(self):
        base = "https://example.test/"
        renditions = lambda ext: [{"ext": ext, "url": base + "sub." + ext}]
        info = {"title": "Talk", "subtitles": {"en": renditions("srt") + renditions("vtt")},
                "automatic_captions": {"en": renditions("vtt"), "zh": renditions("srt"),
                                       "fr": renditions("ttml"), "live_chat": renditions("vtt"),
                                       "de": [{"url": base + "seg", "ext": "vtt", "protocol": "m3u8_native"}]}}
        items = [app.provider_formats(raw, base) for raw in providers.subtitle_items(info, base)]
        self.assertEqual([(i.language, i.suffix, i.automatic) for i in items],
                         [("en", "vtt", False), ("zh", "srt", True)])
        self.assertEqual(items[1].display(1)["language"], "zh")
        self.assertEqual(items[1].display(1)["name"], "Talk - zh")

    def test_youtube_original_and_common_languages_survive_optional_caption_limit(self):
        page = "https://www.youtube.com/watch?v=AbCdEf_1234"
        source = "https://www.youtube.com/api/timedtext?lang=en&kind=asr"
        translations = {f"x-{i}": [{"ext": "vtt", "url": f"{source}&tlang=x-{i}"}] for i in range(110)}
        info = {"automatic_captions": {**translations,
            "en-orig": [{"ext": "vtt", "url": source}],
            "zh-Hans": [{"ext": "vtt", "url": source + "&tlang=zh-Hans"}],
            "nl": [{"ext": "vtt", "url": source + "&tlang=nl"}],
        }}
        captions = [app.provider_formats(raw, page) for raw in providers.subtitle_items(info, page)]
        original, chinese = (caption.display(i) for i, caption in enumerate(captions[:2]))
        self.assertEqual((len(captions), original["language"], chinese["targetLanguage"]), (100, "en-orig", "zh-Hans"))
        self.assertTrue(original["originalAutomatic"])
        self.assertFalse(original["translated"])
        self.assertTrue(chinese["translated"])
        self.assertFalse(chinese["originalAutomatic"])
        report = {"count": len(captions), "issues": []}
        # The global cap must prioritize common subtitles even if a source reports extras first.
        source_items = [captions[2], *captions[:2]]
        with patch("app.MAX_ITEMS", 2):
            _, ranked, _ = app.ranked_collection({1: ("Talk", source_items, report)})
        self.assertEqual({item.language for item in ranked[:2]}, {"en-orig", "zh-Hans"})


class ExtractorIntegrationTest(unittest.TestCase):
    def test_video_items_surfaces_subtitle_only_provider_entry(self):
        base = "https://example.test/watch"
        info = {"title": "Lecture", "subtitles": {"en": [
            {"url": "https://cdn.example.test/en.vtt", "ext": "vtt"}]}}
        reader = SimpleNamespace(ie_key=lambda: "Example", suitable=lambda url: url == base)
        downloader = MagicMock()
        downloader.return_value.__enter__.return_value.extract_info.return_value = info
        modules = {"yt_dlp": SimpleNamespace(YoutubeDL=downloader),
                   "yt_dlp.extractor": SimpleNamespace(gen_extractor_classes=lambda: [reader])}
        with patch.dict(sys.modules, modules), patch("providers.configured_proxy", return_value=None):
            items = providers.video_items(base, {})
        self.assertTrue(downloader.call_args.args[0]["writesubtitles"])
        self.assertTrue(downloader.call_args.args[0]["writeautomaticsub"])
        self.assertEqual([(item["kind"], item["language"]) for item in items], [("subtitle", "en")])
