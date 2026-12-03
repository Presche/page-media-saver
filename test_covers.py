import io
import unittest
from contextlib import contextmanager
from email.message import Message
from unittest.mock import patch

import app
import providers


class CoverTests(unittest.TestCase):
    def test_provider_cover_preserves_the_original_asset_and_download_name(self):
        page = "https://www.example.org/watch"
        image = "https://cdn.example.org/photo.jpg"
        raw = providers.best_media({
            "url": "https://cdn.example.org/movie.mp4", "ext": "mp4", "title": "Holiday",
            "thumbnails": [{"url": image, "width": 1000, "height": 500},
                           {"url": "https://cdn.example.org/small.jpg", "width": 320, "height": 180}],
        }, page)
        with patch("providers.resolve", return_value={"items": [raw]}):
            _, items, reports = app.scan_collection([page])
        video, cover = items
        self.assertEqual((video.poster, cover.url, cover.headers), (image, image, video.headers))
        self.assertEqual((cover.display(1)["purpose"], cover.kind, cover.suffix), ("cover", "image", "jpg"))
        self.assertEqual(reports[0]["count"], 2)

        @contextmanager
        def fetch_cover(url, headers, *_args, **_kwargs):
            self.assertEqual((url, headers), (image, cover.headers))
            response = io.BytesIO(b"original cover")
            response.headers = Message()
            response.headers["Content-Type"] = "image/jpeg"
            response.length = len(response.getvalue())
            yield url, response

        with patch("app.fetch_media", fetch_cover):
            for preview in (True, False):
                with app.media_file(cover, app.PREVIEW_LIMIT, preview) as (name, mime, _, file):
                    self.assertEqual((name, mime, file.read()), ("Holiday.jpg", "image/jpeg", b"original cover"))

    def test_html_keeps_distinct_posters_even_when_the_video_is_dynamic(self):
        page = app.PageMedia("https://www.example.org/article")
        page.feed('<base href="/assets/"><video poster="dynamic.webp" title="Clip"></video>'
                  '<video poster="shared.png" src="movie.mp4"></video><img alt="Original" src="shared.png">')
        _, items = page.result()
        self.assertEqual([(item.kind, item.purpose, item.label) for item in items],
                         [("video", "", ""), ("image", "", "Original"), ("image", "cover", "Clip")])
        self.assertEqual(items[2].url, "https://www.example.org/assets/dynamic.webp")
        self.assertEqual(items[2].headers, (("Referer", page.page),))

    def test_cover_from_first_page_does_not_displace_media_from_later_pages(self):
        video = app.Media("https://cdn.example.org/clip.mp4", "video", poster="https://cdn.example.org/cover.jpg")
        pictures = [app.Media(f"https://cdn.example.org/{i}.png", "image") for i in range(app.MAX_ITEMS - 1)]
        pages = ["https://www.example.org/video", "https://www.example.org/gallery"]
        with patch("providers.resolve", return_value={}), patch("app.scan_page", side_effect=lambda url: (
                url, "Page", [video] if url == pages[0] else pictures, False)):
            _, items, _ = app.scan_collection(pages)
        self.assertEqual(items[:app.MAX_ITEMS], [app.replace(video, origin_page=pages[0]), *pictures])
        self.assertEqual(items[-1].purpose, "cover")

    def test_collection_prioritizes_primary_media_and_deduplicates_cover_urls(self):
        page = "https://www.example.org/watch"
        shared = "https://cdn.example.org/same.png"
        primary = [app.Media(f"https://cdn.example.org/{i}.mp4", "video", poster=shared)
                   for i in range(app.MAX_ITEMS)]
        sources = {page: (page, "Videos", primary, False),
                   shared: (shared, "Image", [app.Media(shared, "image", label="Standalone")], False)}
        with patch("providers.resolve", return_value={}), patch("app.scan_page", side_effect=sources.__getitem__):
            _, items, reports = app.scan_collection([page, shared])
        self.assertEqual(len(items), app.MAX_ITEMS + 1)
        self.assertTrue(all(item.kind == "video" for item in items[:app.MAX_ITEMS]))
        self.assertEqual((items[-1].label, items[-1].purpose), ("Standalone", ""))
        self.assertEqual([report["count"] for report in reports], [app.MAX_ITEMS + 1, 1])


if __name__ == "__main__":
    unittest.main()
