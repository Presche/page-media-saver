from contextlib import contextmanager
from email.message import Message
from io import BytesIO
from unittest import TestCase
from unittest.mock import patch

import app
import providers


class InstagramPublicPhotoTests(TestCase):
    post = "https://www.instagram.com/p/5HTXKMoaFL/"
    photo = "https://scontent-test.cdninstagram.com/nasa/pluto.jpg?size=384"
    denied = {"error": "upstream_status", "detail": 401}

    def markup(self):
        return (f'<link rel="canonical" href="{self.post}">'
                '<meta property="og:url" content="https://www.instagram.com/nasa/p/5HTXKMoaFL/">'
                '<meta property="og:type" content="article">'
                '<meta property="og:title" content="NASA on Instagram: Gorgeous Pluto!">'
                '<meta property="og:description" content="NASA shares a photograph of Pluto">'
                f'<meta property="og:image" content="{self.photo}"><img src="/avatar.png">')

    def read(self, markup, *, url=None, final=None, issues=None):
        @contextmanager
        def fetch(_url):
            body = BytesIO(markup.encode())
            body.length = len(body.getvalue())
            body.headers = Message()
            body.headers["Content-Type"] = "text/html; charset=utf-8"
            yield final or self.post, body

        report = {"matched": True, "items": [], "issues": [self.denied] if issues is None else issues}
        with patch.object(providers, "resolve", return_value=report), patch.object(app, "fetch", side_effect=fetch) as request:
            _, items, source = app.inspect_source(1, url or self.post, "")
        return items, source, request.call_count

    def test_guest_post_has_verified_share_preview_and_original_access_status(self):
        items, source, calls = self.read(self.markup() + '<script>{"text": "This account is private"}</script>')
        self.assertEqual(calls, 1)
        self.assertEqual([(item.url, item.purpose, item.kind) for item in items],
                         [(self.photo, "image-preview", "image")])
        self.assertEqual(source["issues"], [self.denied])
        self.assertEqual(source["count"], 1)

    def test_unverified_pages_and_unrelated_images_keep_original_401(self):
        markup = self.markup()
        for document in (markup.replace("nasa/p/5HTXKMoaFL", "nasa/p/other"),
                         markup.replace(self.post, "https://www.instagram.com/"),
                         markup.replace("Gorgeous Pluto!", "This account is private"),
                         markup.replace("NASA on Instagram: Gorgeous Pluto!", "Login • Instagram"),
                         markup.replace(".cdninstagram.com", ".cdninstagram.com.example.org"),
                         markup.replace(self.photo, "/icon.png"), markup + '<meta property="og:video" content="/movie">',
                         markup + '<main>This account is private</main>', markup + '<form action="/accounts/login/"></form>',
                         '<img src="https://scontent-test.cdninstagram.com/avatar.jpg">'):
            with self.subTest(document=document):
                items, source, _ = self.read(document)
                self.assertEqual(items, [])
                self.assertEqual(source["issues"], [self.denied])
        for redirect in ("https://www.instagram.com/accounts/login/", "https://example.com/p/5HTXKMoaFL/"):
            self.assertEqual(self.read(markup, final=redirect)[0], [])

    def test_reels_explicit_restrictions_and_other_hosts_skip_fallback(self):
        for url, issues in (
            (self.post.replace("/p/", "/reel/"), [self.denied]),
            (self.post.replace("instagram.com", "example.org"), [self.denied]),
            (self.post, [{"error": "source_login_required"}]), (self.post, [{"error": "upstream_status", "detail": 429}]),
        ):
            with self.subTest(url=url, issues=issues):
                items, source, calls = self.read(self.markup(), url=url, issues=issues)
                self.assertEqual((items, calls, source["issues"]), ([], 0, issues))
