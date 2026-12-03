"""Vimeo source errors and publicly available formats."""

from contextlib import contextmanager
import io
import unittest
from unittest.mock import patch

import app

import providers


class VimeoTests(unittest.TestCase):
    def test_web_login_error_is_actionable(self):
        error = RuntimeError("The web client only works when logged-in.")
        self.assertEqual(providers.extraction_issue(error, "yt-dlp"),
                         {"error": "source_login_required", "detail": "yt-dlp"})

    def test_hls_key_tag_rejection_never_requests_a_key_or_segment(self):
        playlist = "https://example.org/stream.m3u8"
        for tag, expected in [
            ('#EXT-X-KEY:METHOD=SAMPLE-AES,URI="test.key"', "stream_encrypted"),
            ('#EXT-X-SESSION-KEY:URI="test.key",METHOD=SAMPLE-AES-CTR', "stream_encrypted"),
            ('#EXT-X-KEY:URI="test.key"', "stream_unsupported"),
            ('#EXT-X-BYTERANGE:120@0', "stream_unsupported"),
            ('#EXT-X-KEY:METHOD=NONE', None),
        ]:
            record = f"#EXTM3U\n{tag}\n#EXTINF:2.0,\none.ts\n#EXT-X-ENDLIST\n".encode()
            @contextmanager
            def read(url, *args, **options):
                self.assertEqual(url, playlist)
                response = io.BytesIO(record)
                response.length = len(record)
                yield url, response
            with self.subTest(tag=tag), patch.object(app, "fetch_media", side_effect=read) as fetch:
                if expected:
                    with self.assertRaises(app.AppError) as caught:
                        app.load_hls_playlist(playlist, {})
                    self.assertEqual(caught.exception.code, expected)
                else:
                    self.assertEqual(app.load_hls_playlist(playlist, {}).segments, ("https://example.org/one.ts",))
                self.assertEqual(fetch.call_count, 1)
