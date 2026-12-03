"""Verify the diagnostic against the local service's HTTP contract."""

from contextlib import contextmanager, redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO
import json
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch
import zlib

import check_download as check

SCAN = "A" * 22
KEY = "B" * 22
TICKET = "/api/prepared/" + KEY
DOWNLOAD = "/api/download/" + KEY + "/private-name.png"
SOURCE = "https://example.org/private-name?signature=do-not-log"


def png():
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    header = struct.pack(">2I5B", 1, 1, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(bytes(4))) + chunk(b"IEND", b"")


@contextmanager
def server(*, fail_collect=False, fail_prepare=False, content=None, size=None):
    body = png() if content is None else content
    size = len(body) if size is None else size
    calls = []
    item = {"kind": "image", "id": 0, "format": "PNG", "width": 1, "height": 1}
    queued = [True]

    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, data):
            if isinstance(data, dict):
                data = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append((self.path, payload))
            if self.path == "/api/collect":
                issues = [{"error": "upstream_status", "detail": 410, "message": SOURCE}] if fail_collect else []
                self.reply(200, {"scan": SCAN, "items": [] if fail_collect else [item], "networkRoute": "proxy",
                                 "ffmpeg": True, "sources": [{"issues": issues}]})
            elif self.path.startswith("/api/prepare/"):
                self.reply(202, {"ticket": TICKET})
            elif self.path == TICKET:
                self.reply(200, {"released": True})

        def do_GET(self):
            calls.append((self.path, None))
            if self.path == DOWNLOAD:
                self.reply(200, body)
            elif fail_prepare:
                self.reply(502, {"error": "upstream_status", "detail": 403, "message": SOURCE})
            elif queued:
                queued.pop()
                self.reply(200, {"state": "queued"})
            else:
                self.reply(200, {"state": "ready", "size": size, "url": DOWNLOAD})

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as instance:
        thread = threading.Thread(target=instance.serve_forever, kwargs={"poll_interval": .005})
        thread.start()
        try:
            yield check.LocalService(f"http://127.0.0.1:{instance.server_port}", 10), calls
        finally:
            instance.shutdown()
            thread.join()


class DiagnosticTests(unittest.TestCase):
    def run_check(self, service):
        output = StringIO()
        with redirect_stdout(output), patch.object(check.time, "sleep"):
            result = check.diagnose(SOURCE, service, "image")
        self.assertNotIn("private-name", output.getvalue())
        self.assertNotIn("do-not-log", output.getvalue())
        return result, output.getvalue()

    @unittest.skipUnless(check.ffmpeg_path(), "FFmpeg needed to decode the fixture")
    def test_real_download_and_decode(self):
        with server() as (service, calls):
            code, text = self.run_check(service)
        self.assertEqual(code, 0)
        self.assertIn("FFmpeg 验证通过", text)
        self.assertIn("PNG", text)
        self.assertIn(f"已收取 {len(png())} 字节", text)
        self.assertIn(("/api/collect", {"urls": [SOURCE]}), calls)
        self.assertIn((f"/api/prepare/{SCAN}/0", {"format": 0}), calls)
        self.assertEqual(calls.count((TICKET, None)), 2)
        self.assertEqual(calls[-1], (TICKET, {}))

    def test_stage_and_source_status_preserved(self):
        for kwargs, stage, status in [({"fail_collect": True}, "识别素材", 410), ({"fail_prepare": True}, "准备文件", 403)]:
            with self.subTest(stage=stage), server(**kwargs) as (service, calls):
                code, text = self.run_check(service)
                self.assertEqual(code, 1)
                self.assertRegex(text, rf"{stage} · [^\n]+来源 HTTP {status}")
                if stage == "准备文件":
                    self.assertEqual(calls[-1], (TICKET, {}))

    def test_no_ffmpeg_distinguished_from_broken_transfer(self):
        with patch.object(check, "ffmpeg_path", return_value=None):
            with server() as (service, _):
                code, text = self.run_check(service)
            self.assertEqual(code, 3)
            self.assertIn("仅已验收字节数", text)
            with server(size=len(png()) + 2) as (service, calls):
                code, text = self.run_check(service)
            self.assertEqual(code, 1)
            self.assertRegex(text, "传输文件 · [^\n]+大小")
            self.assertEqual(calls[-1], (TICKET, {}))

    @unittest.skipUnless(check.ffmpeg_path(), "FFmpeg needed to reject the fixture")
    def test_decode_failure_is_not_success(self):
        with server(content=b"this is not an image") as (service, _):
            code, text = self.run_check(service)
        self.assertEqual(code, 1)
        self.assertRegex(text, "完整解码 · [^\n]+失败")

    @unittest.skipUnless(check.ffmpeg_path(), "FFmpeg needed to verify the media type")
    def test_real_image_and_mp4_cannot_pass_for_each_other(self):
        ffmpeg = check.ffmpeg_path()
        with tempfile.TemporaryDirectory() as folder:
            image = Path(folder) / "fixture.png"
            image.write_bytes(png())
            with self.assertRaises(check.DiagnosticError):
                check.decode(image, "video", ffmpeg, 10)
            video = Path(folder) / "fixture.mp4"
            subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                            "color=s=16x16:d=0.1", "-c:v", "mpeg4", "-threads", "1", str(video)], check=True)
            check.decode(video, "video", ffmpeg, 10)
            with self.assertRaises(check.DiagnosticError):
                check.decode(video, "image", ffmpeg, 10)

    @unittest.skipUnless(check.ffmpeg_path(), "FFmpeg needed to verify AVIF")
    def test_real_avif_is_an_image_even_with_a_mov_demuxer(self):
        ffmpeg = check.ffmpeg_path()
        with tempfile.TemporaryDirectory() as folder:
            avif = Path(folder) / "fixture.avif"
            encoder = subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                                      "color=s=16x16", "-frames:v", "1", "-c:v", "libaom-av1", "-threads",
                                      "1", str(avif)], stderr=subprocess.PIPE)
            if encoder.returncode:
                self.skipTest("Installed FFmpeg cannot make an AVIF sample")
            self.assertTrue(check.iso_image(avif))
            check.decode(avif, "image", ffmpeg, 10)
            with self.assertRaises(check.DiagnosticError):
                check.decode(avif, "video", ffmpeg, 10)

    def test_unavailable_decoder_yields_a_byte_only_result(self):
        missing = subprocess.CompletedProcess([], 1, stderr=b"Decoding requested, but no decoder found")
        with server() as (service, _), patch.object(check, "ffmpeg_path", return_value="ffmpeg"), \
                patch.object(check.subprocess, "run", return_value=missing):
            code, text = self.run_check(service)
        self.assertEqual(code, 3)
        self.assertIn("解码器", text)

    def test_windows_project_venv_ffmpeg_under_system_python(self):
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "check_download.py"
            binary = script.parent / ".venv/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win64.exe"
            binary.parent.mkdir(parents=True)
            binary.touch()
            with patch.object(check, "__file__", str(script)), patch.object(check.shutil, "which", return_value=None):
                self.assertEqual(Path(check.ffmpeg_path()), binary.resolve())

    def test_extra_signed_url_is_redacted_from_usage_errors(self):
        output = StringIO()
        with redirect_stderr(output), self.assertRaises(SystemExit) as stopped:
            check.ArgumentParser().parse_args([SOURCE])
        self.assertEqual(stopped.exception.code, 2)
        self.assertNotIn("do-not-log", output.getvalue())

    def test_native_selection_ignores_covers_and_transcodes(self):
        video = {"kind": "video", "id": 4, "variants": [
            {"height": 720}, {"height": 2160, "merge": True}, {"height": 4320, "transcode": True},
            {"height": 4320, "videoOnly": True}]}
        cover = {"id": 2, "kind": "image", "purpose": "cover", "height": 2160}
        image = {"id": 3, "kind": "image", "height": 720}
        self.assertEqual(check.media_option([cover, video], "auto", True)[:2], (video, 1))
        self.assertEqual(check.media_option([cover, video], "video", False)[:2], (video, 0))
        self.assertEqual(check.media_option([cover, image], "image", False)[:2], (image, 0))
        self.assertIsNone(check.media_option([cover], "auto", True))


if __name__ == "__main__":
    unittest.main()
