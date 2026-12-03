"""Only explicit video-to-track references may be selected for preview or clipping."""
import json
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

import app
import providers


class CaptionLinksTest(unittest.TestCase):
    def html_items(self, url, markup):
        parser = app.PageMedia(url)
        parser.feed(markup)
        parser.close()
        return parser.result()[1]

    def test_sibling_tracks_and_multiple_sources_share_only_their_own_captions(self):
        items = self.html_items("https://example.org/page", """
            <base href="/folder/">
            <a href="a.mp4">Other reference to first video</a>
            <a href="a.vtt?access=ephemeral">Subtitle download</a>
            <video><track kind="captions" src="a.vtt?access=ephemeral" srclang="en">
              <source src="a.mp4"><source src="a.webm"><track kind="metadata" src="meta.vtt"></video>
            <audio src="radio.mp3"><track src="radio.vtt" srclang="en"></audio>
            <video src="b.mp4"><track src="b.vtt" srclang="en"></video>
            <video src="c.mp4"></video><a href="loose.vtt">Other subtitles</a>""")
        cards = app.display_items(items)
        def bindings(url):
            video = next(c for c in cards if items[c["id"]].url.endswith("/" + url))
            return [items[i].url for i in video["subtitleIds"]]
        self.assertEqual(bindings("a.mp4"), ["https://example.org/folder/a.vtt?access=ephemeral"])
        self.assertEqual(bindings("a.webm"), bindings("a.mp4"))
        self.assertEqual(next(card["language"] for card in cards if card["kind"] == "subtitle" and
                              items[card["id"]].url.endswith("access=ephemeral")), "en")
        self.assertEqual(bindings("b.mp4"), ["https://example.org/folder/b.vtt"])
        self.assertEqual(bindings("c.mp4"), [])
        self.assertNotIn("ephemeral", json.dumps(cards))

    def test_extractor_playlist_entry_and_quality_variant_bindings(self):
        def entry(name):
            return {"title": "Same title", "formats": [
                {"url": f"https://cdn.example.org/{name}-{size}.mp4", "height": size,
                 "vcodec": "h264", "acodec": "aac", "ext": "mp4", "format_id": str(size)}
                for size in (720, 360)],
                "subtitles": {"en": [{"ext": "vtt", "url": f"https://cdn.example.org/{name}.vtt"}]}}
        reader = SimpleNamespace(ie_key=lambda: "Example", suitable=lambda url: True)
        downloader = MagicMock()
        first = entry("a")
        first["automatic_captions"] = {
            f"auto-{i}": [{"ext": "vtt", "url": f"https://cdn.example.org/a-{i}.vtt"}]
            for i in range(providers.MAX_ITEMS)
        }
        downloader.return_value.__enter__.return_value.extract_info.return_value = {"entries": [first, entry("b")]}
        modules = {"yt_dlp": SimpleNamespace(YoutubeDL=downloader),
                   "yt_dlp.extractor": SimpleNamespace(gen_extractor_classes=lambda: [reader])}
        source = "https://example.org/playlist"
        with patch.dict(sys.modules, modules), patch("providers.configured_proxy", return_value=None):
            raw = providers.video_items(source, {})
        items = [app.provider_formats(item, source) for item in raw]
        cards = app.display_items(items)
        videos = 0
        for card in cards:
            if card["kind"] == "video":
                videos += 1
                item = items[card["id"]]
                if item.url.endswith("b-720.mp4"):
                    # Automatic translations on entry A must not crowd B's authored caption off the list.
                    self.assertEqual(len(card["subtitleIds"]), 1)
                else:
                    self.assertGreater(len(card["subtitleIds"]), 1)
                sub = items[card["subtitleIds"][0]]
                self.assertEqual(sub.url, item.url.replace("-720.mp4", ".vtt"))
                self.assertIn(sub.url, item.select_format(1).subtitle_urls)
        self.assertEqual(videos, 2)

    def test_two_sources_shared_video_and_subtitle_stable_ids_and_server_membership(self):
        pages = ("https://example.org/pt/page", "https://example.org/es/page")
        # Both pages refer to the same main video. The second page separately embeds another video.
        markup = '<video src="/movie.mp4"><track src="captions.vtt" srclang="en"><track src="/shared.vtt"></video>'
        left = self.html_items(pages[0], markup)
        right = self.html_items(pages[1], markup + '<video src="/extra.mp4"><track src="extra.vtt"></video>')
        completed = {1: ("Left", left, {"index": 1}), 2: ("Right", right, {"index": 2})}
        _, ranked, _ = app.ranked_collection(completed)
        self.assertEqual(sum(item.url.endswith("/shared.vtt") for item in ranked), 1)
        store = app.Scans()
        published = [next(item for item in left if item.kind == "video")]
        scan = store.put(published, active=True)
        store.extend(scan, [item for item in ranked if item.url != published[0].url])
        items = store.update_subtitles(scan, ranked)
        self.assertEqual(items, store.get(scan))
        cards = app.display_items(items)
        root = cards[0]
        self.assertEqual(root["id"], 0)
        self.assertEqual([items[i].url for i in root["subtitleIds"]], [
            "https://example.org/pt/captions.vtt", "https://example.org/shared.vtt", "https://example.org/es/captions.vtt"])
        other = next(card for card in cards if card["kind"] == "video" and card["id"] != 0)
        self.assertEqual([items[i].url for i in other["subtitleIds"]], ["https://example.org/es/extra.vtt"])
        self.assertNotIn(items[other["subtitleIds"][0]].url, items[0].subtitle_urls)
        self.assertEqual(app.display_items([items[0]])[0]["subtitleIds"], [])
