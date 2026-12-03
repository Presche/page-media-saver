"""Extract embedded audio without re-encoding or downloading redundant video qualities."""

from contextlib import contextmanager
from email.message import Message
import io
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import app
import providers


PAGE = "https://www.youtube.com/watch?v=abcdefgh123"


def video(format_id="360", **metadata):
    return {"format_id": format_id, "url": f"https://example.test/{format_id}.mp4",
            "ext": "mp4", "vcodec": "h264", "acodec": "mp4a.40.2", "height": 360,
            "tbr": 512, **metadata}


def companion(formats):
    item = providers.best_media({"title": "Example", "formats": formats}, PAGE)
    return item and item.get("audio_item")


class MuxedAudioTests(unittest.TestCase):
    def test_equivalent_audio_uses_smallest_video_and_preserves_language_options(self):
        low = video("360", language="en", abr=128, language_preference=10)
        high = video("1080", tbr=2800, height=1080, language="en", abr=128, language_preference=10)
        other = video("alt", language="fr")
        raw = companion([high, low, other])
        media = app.provider_formats(raw, PAGE)
        self.assertEqual(media.tracks[0].format_id, "360")
        self.assertTrue(media.format_data()["extractAudio"])
        self.assertEqual(media.suffix, "m4a")
        self.assertEqual(media.select_format(1).language, "fr")
        self.assertEqual(media.select_format(1).bitrate, 0)
        updated = companion([{**low, "url": "https://example.test/fresh.mp4"}])
        with patch("app.providers.resolve", return_value={"items": [updated]}) as resolver:
            self.assertEqual(app.refresh_selected_video(media).tracks[0].url, "https://example.test/fresh.mp4")
            resolver.assert_called_once_with(PAGE, format_ids=("360",), check_cancelled=None)

    def test_no_audio_guesses_and_native_audio_takes_priority(self):
        for codec in ("none", "unknown", "other", None):
            self.assertIsNone(companion([video(acodec=codec)]))
        native = {"format_id": "140", "url": "https://example.test/song.m4a",
                  "ext": "m4a", "acodec": "aac", "vcodec": "none", "abr": 128}
        self.assertFalse(companion([video(), native]).get("extract_audio"))
        hls = video(url="https://example.test/stream.m3u8", protocol="m3u8_native")
        self.assertEqual(app.provider_media(companion([hls]), PAGE).format_data()["format"], "M4A")
        bad = dict(companion([video()]), suffix="jpg")
        self.assertIsNone(app.provider_media(bad, PAGE))

    @unittest.skipUnless(app.ffmpeg_executable(), "FFmpeg required for audio stream-copy test")
    def test_output_contains_original_aac_packets_without_video(self):
        ffmpeg = app.ffmpeg_executable()
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.mp4"
            target = Path(tmp) / "out.m4a"
            subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=s=32x32:r=4",
                            "-f", "lavfi", "-i", "sine=frequency=524", "-t", "0.5", "-c:v", "mpeg4",
                            "-c:a", "aac", str(source)], check=True, capture_output=True, timeout=15)
            data = source.read_bytes()

            @contextmanager
            def open_source(url, *args, **kwargs):
                with io.BytesIO(data) as response:
                    response.length = len(data)
                    response.headers = Message()
                    response.headers["Content-Type"] = "video/mp4"
                    yield url, response

            media = app.provider_formats(companion([video()]), PAGE)
            with patch("app.fetch_media", open_source):
                with app.media_file(media, app.MIB) as (name, mime, size, stream):
                    self.assertEqual((name, mime), ("Example.m4a", "audio/mp4"))
                    self.assertEqual(target.write_bytes(stream.read()), size)

            def aac_packets(path):
                return subprocess.check_output([ffmpeg, "-v", "error", "-i", str(path), "-map", "0:a:0",
                                                "-c:a", "copy", "-f", "adts", "pipe:1"], timeout=15)

            expected = aac_packets(source)
            self.assertTrue(expected)
            self.assertEqual(aac_packets(target), expected)
            probe = subprocess.run([ffmpeg, "-v", "error", "-i", str(target), "-map", "0:v:0",
                                    "-f", "null", "-"], capture_output=True, timeout=15)
            self.assertNotEqual(probe.returncode, 0)
            self.assertIn(b"matches no streams", probe.stderr)


if __name__ == "__main__":
    unittest.main()
