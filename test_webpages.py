"""Regression cases for media pages encountered during platform testing."""
from contextlib import contextmanager
from email.message import Message
from io import BytesIO
import unittest
from unittest.mock import patch

import app


class WebPageMediaTest(unittest.TestCase):
    demo_code = (
        '<pre><code>&lt;video controls&gt;'
        '&lt;source src="flower.webm" type="video/webm"&gt;'
        '<span>&lt;source</span> src="flower.mp4" type="video/mp4"&gt;'
        '&lt;track src="flower.en.vtt" srclang="en"&gt;'
        '&lt;a href="unrelated.mp4"&gt;example link&lt;/a&gt;'
        '&lt;source src="javascript:open()"&gt;&lt;source src="unknown"&gt;'
        '&lt;/video&gt;</code></pre>'
    )

    def test_live_editor_scans_explicit_media_in_escaped_example(self):
        parser = app.PageMedia("https://example.org/tutorial/video.html")
        parser.feed(self.demo_code + '<iframe id="output-iframe"></iframe><base href="/assets/">')
        parser.close()
        _, items = parser.result()
        self.assertEqual([item.url for item in items], [
            "https://example.org/assets/flower.webm", "https://example.org/assets/flower.mp4",
            "https://example.org/assets/flower.en.vtt",
        ])
        self.assertEqual(app.display_items(items)[1]["subtitleIds"], [2])

    def test_article_embeds_and_real_players_take_precedence_over_quoted_code(self):
        for frame in ["", '<iframe id="ad"></iframe>', '<iframe id="preview" src="/player"></iframe>',
                      '<iframe id="output" srcdoc="HTML"></iframe>']:
            with self.subTest(frame=frame):
                parser = app.PageMedia("https://example.org/article")
                parser.feed(self.demo_code + frame)
                self.assertEqual(parser.result()[1], [])
        parser = app.PageMedia("https://example.org/tutorial")
        parser.feed(self.demo_code + '<iframe name="result"></iframe><video src="/real.mp4"></video>')
        self.assertEqual([item.url for item in parser.result()[1]], ["https://example.org/real.mp4"])

    def test_unbounded_or_script_examples_do_not_become_media(self):
        parser = app.PageMedia("https://example.org/editor")
        parser.feed('<iframe title="Live preview"></iframe>'
                    '<pre><code>const tag = \'&lt;video src="/js.mp4"&gt;\';</code></pre>'
                    '<pre><code>&lt;video src="/photo.jpg" poster="/poster.jpg"&gt;'
                    '&lt;source src="/document.pdf"&gt;&lt;/video&gt;</code></pre>'
                    '<pre><code>&lt;video src="/huge.mp4"&gt;' + "A" * 65536 + '</code></pre>')
        self.assertEqual(parser.result()[1], [])

    def test_description_page_excludes_navigation_and_prioritizes_original(self):
        page = "https://commons.wikimedia.org/wiki/File:Test_1_(1).webm"
        original = "https://upload.wikimedia.org/wikipedia/commons/4/4c/Test_1_%281%29.webm"
        derivative = original + ".240p.vp9.webm"
        document = (
            '<a href="#file"></a>'
            '<a href="/wiki/File%3ATest_1_%281%29.webm?uselang=de"></a>'
            '<a href="/wiki/TimedText:Test_1_(1).webm"></a>'
            '<meta property="og:video" content="/wiki/File:Test_1_(1).webm">'
            '<video><source src="' + derivative + '"></video>'
            '<a href="' + original + '">Original file</a>'
        )

        @contextmanager
        def page_response(url):
            self.assertEqual(url, page)
            response = BytesIO(document.encode())
            response.length = len(response.getvalue())
            response.headers = Message()
            response.headers["Content-Type"] = "text/html"
            yield page, response

        with patch("app.fetch", page_response):
            _, _, media, needs_embed = app.scan_page(page)
        self.assertEqual([(item.kind, item.url) for item in media], [("video", original), ("video", derivative)])
        self.assertFalse(needs_embed)

    def test_description_link_does_not_replace_its_visible_image(self):
        parser = app.PageMedia("https://en.wikipedia.org/wiki/Sample")
        parser.feed('<a href="/wiki/File:Pixel.png"><img src="//upload.wikimedia.org/pixel.png"></a>'
                    '<a href="https://commons.wikimedia.org/wiki/Special:FilePath/Original.png">Original</a>'
                    '<a href="https://commons.wikimedia.org/wiki/Special:Redirect/file/Second.png">Another original</a>')
        _, items = parser.result()
        self.assertEqual([item.url for item in items], [
            "https://upload.wikimedia.org/pixel.png",
            "https://commons.wikimedia.org/wiki/Special:FilePath/Original.png",
            "https://commons.wikimedia.org/wiki/Special:Redirect/file/Second.png",
        ])

    def test_generic_page_filters_self_and_explicit_html_but_preserves_real_links(self):
        parser = app.PageMedia("https://example.org/album.png")
        parser.feed('<base href="https://example.org/">'
                    '<a href="./album.png#gallery"><img src="./photo.jpg"></a>'
                    '<a href="/about.mp4" type="text/html; charset=utf-8"></a>'
                    '<a href="/wiki/movie.mp4">Get movie</a>'
                    '<a href="album.png?download=1">Full file</a>')
        _, items = parser.result()
        self.assertEqual([item.url for item in items], [
            "https://example.org/photo.jpg", "https://example.org/wiki/movie.mp4",
            "https://example.org/album.png?download=1",
        ])

    def test_generic_extractor_failure_preserves_specific_source_report(self):
        page = "https://example.org/watch/1"
        specific = {"error": "source_no_formats"}
        generic = {"error": "provider_failed"}
        with patch("app.scan_page", return_value=(page, "Public video", [], True)), \
             patch("providers.resolve", side_effect=[{"matched": True, "issues": [specific]}, {"issues": [generic]}]):
            _, items, report = app.inspect_source(0, page, "")
        self.assertEqual(items, [])
        self.assertEqual(report["issues"], [specific])
