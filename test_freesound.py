import unittest

import app


class PublishedAudioTests(unittest.TestCase):
    def test_freesound_exposes_only_advertised_previews_and_skips_login_download(self):
        page = "https://freesound.org/people/BaggoNotes/sounds/721502/"
        stem = "https://cdn.freesound.org/previews/721/721502_15107322-"
        parser = app.PageMedia(page)
        parser.feed(
            f'<meta property="og:audio" content="https://freesound.org{stem}lq.mp3">'
            f'<meta name="twitter:player:stream" content="{stem}lq.mp3">'
            f'<div data-mp3="{stem}lq.mp3" data-ogg="{stem}lq.ogg"></div>'
            '<a href="/people/BaggoNotes/sounds/721502/download/button.wav">Login to download</a>'
            f'<div data-static-file-url="{stem}hq.mp3"></div>'
        )
        _, items = parser.result()
        self.assertEqual([(item.url, item.kind, item.purpose) for item in items], [
            (stem + quality, "audio", "audio-preview") for quality in ("hq.mp3", "lq.mp3", "lq.ogg")
        ])

    def test_generic_twitter_audio_video_and_ordinary_wav_link(self):
        parser = app.PageMedia("https://example.org/people/test/sounds/721502/")
        parser.feed(
            '<meta name="twitter:player:stream" content="https://[invalid">'
            '<meta name="twitter:player:stream" content="/advertised.mp3">'
            '<meta name="twitter:player:stream" content="/movie.mp4">'
            '<a href="/people/test/sounds/721502/download/free.wav">Download</a>'
            '<div data-static-file-url="/unrelated.mp3"></div>'
        )
        self.assertEqual([(item.kind, item.url.rsplit("/", 1)[-1], item.purpose)
                          for item in parser.result()[1]], [
            ("audio", "advertised.mp3", ""), ("video", "movie.mp4", ""), ("audio", "free.wav", "")
        ])

    def test_wrapped_audio_in_live_demo(self):
        parser = app.PageMedia("https://example.org/interactive/audio")
        parser.feed('<pre><code>&lt;figure>&lt;figcaption>Demo&lt;/figcaption>'
                    '&lt;audio controls src="/audio/voice.mp3">&lt;/audio>'
                    '&lt;a href="/unrelated.wav">Link&lt;/a>&lt;/figure></code></pre>'
                    '<iframe id="output-iframe"></iframe>')
        self.assertEqual([item.url for item in parser.result()[1]], ["https://example.org/audio/voice.mp3"])


if __name__ == "__main__":
    unittest.main()
