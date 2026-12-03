"""Diagnostics from the independent gallery and video readers of one public post."""
from urllib.error import HTTPError
from unittest import TestCase
from unittest.mock import patch

import providers


class InstagramDiagnosticsTests(TestCase):
    url = "https://www.instagram.com/reel/Dfc1mYxFevS/"

    def inspect(self, gallery_error=None, video_error=None, video_items=()):
        def gallery(url, state):
            state["matched"] = True
            if gallery_error:
                state["issue"] = gallery_error
            return []

        def video(url, state):
            state["matched"] = True
            if video_error:
                state["issue"] = video_error
            return list(video_items)

        with patch.object(providers, "gallery_items", gallery), patch.object(providers, "video_items", video):
            return providers.inspect_link(self.url)

    def test_format_error_does_not_mask_nested_unauthorized_response(self):
        err = RuntimeError("No video formats found")
        err.__cause__ = HTTPError(self.url, 401, "Unauthorized", {}, None)
        self.assertEqual(providers.extraction_issue(err, "yt-dlp"), {"error": "upstream_status", "detail": 401})
        self.assertEqual(providers.extraction_issue(RuntimeError("No video formats found"), "yt-dlp"),
                         {"error": "source_no_formats", "detail": "yt-dlp"})

    def test_report_distinguishes_access_failure_from_a_genuinely_empty_format_list(self):
        unauthorized = {"error": "upstream_status", "detail": 401}
        empty = {"error": "source_no_formats", "detail": "yt-dlp"}
        self.assertEqual(self.inspect(unauthorized, empty)["issues"], [unauthorized])
        self.assertEqual(self.inspect(unauthorized, unauthorized)["issues"], [unauthorized])
        self.assertEqual(self.inspect(None, empty)["issues"], [empty])
        unavailable = {"error": "upstream_status", "detail": 503, "retryAfter": 60}
        self.assertEqual(self.inspect(unauthorized, unavailable)["issues"], [unauthorized, unavailable])

    def test_access_error_on_one_reader_preserves_media_returned_by_the_other(self):
        denied = {"error": "upstream_status", "detail": 401}
        item = {"kind": "video", "url": "https://cdn.example.org/sample.mp4"}
        self.assertEqual(self.inspect(denied, video_items=[item])["items"], [item])
