"""Verify one download through a running Page Media Saver instance."""

import argparse
import http.client
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
from urllib.parse import urlsplit

KINDS = {"video": "视频", "audio": "音频", "image": "图片"}
REASONS = {
    "stream_encrypted": "来源对这个分段流使用了加密，无法保存此版本。",
    "source_timeout": "连接来源网站超时", "proxy_failed": "服务的代理连接失败",
    "proxy_dns_failed": "通过代理解析域名失败", "dns_failed": "无法解析来源域名",
    "reserved_dns_address": "DNS 返回了 Fake-IP，请启动本机 HTTP 代理后用自动模式重启下载器",
    "source_no_formats": "来源没有返回可用档位", "no_media": "未找到素材",
    "ffmpeg_required": "服务需要 FFmpeg", "unsupported_media": "来源未返回所选类型的文件",
    "too_large": "文件超过下载器的大小限制", "empty_media": "来源文件为空",
    "download_expired": "临时下载已过期", "private_address": "来源地址未通过公网地址检查",
}


class DiagnosticError(Exception):
    pass


class DecoderUnavailable(Exception):
    pass


class ArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        # argparse otherwise repeats input (including links) for unexpected arguments.
        super().error(re.sub(r"https?://\S+", "[链接已省略]", message, flags=re.IGNORECASE))


def safe_reason(payload, status=None):
    code = payload.get("error")
    detail = payload.get("detail")
    if code == "upstream_status" and type(detail) is int and 100 <= detail <= 599:
        reason = f"来源 HTTP {detail}"
    elif isinstance(code, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,48}", code):
        reason = REASONS.get(code, code)
        if status is not None:
            reason += f"（下载服务 HTTP {status}）"
    elif status is not None:
        reason = f"下载服务 HTTP {status}"
    else:
        reason = "下载服务未提供详细原因"
    seconds = payload.get("retryAfter")
    if type(seconds) is int and seconds >= 0:
        reason += f"，建议在 {seconds} 秒后重试"
    return reason


def media_option(items, kind, ffmpeg):
    kinds = (kind,) if kind != "auto" else ("video", "audio", "image")
    for target in kinds:
        choices = []
        for item in items:
            if item["kind"] != target or (kind == "auto" and item.get("purpose") == "cover"):
                continue
            for index, option in enumerate(item.get("variants") or [item]):
                if option.get("transcode"):
                    continue
                needs_encoder = option.get("merge") or option.get("extractAudio")
                rank = (not item.get("purpose"), bool(ffmpeg or not needs_encoder), not option.get("videoOnly"),
                        option.get("height") or 0, option.get("width") or 0, option.get("bitrate") or 0)
                choices.append((rank, item, index, option))
        if choices:
            _, item, index, option = max(choices, key=lambda choice: choice[0])
            return item, index, option
    return None


def option_label(item, index, option):
    labels = [KINDS[item["kind"]], f"原生档位 {index + 1}/{len(item.get('variants') or [item])}"]
    fmt = option.get("format")
    if isinstance(fmt, str) and re.fullmatch(r"[A-Z0-9]{1,8}", fmt.upper()):
        labels.append(fmt.upper())
    width, height, bitrate = (option.get(key) for key in ("width", "height", "bitrate"))
    if type(height) is int and height > 0:
        labels.append(f"{width} × {height}" if type(width) is int and width > 0 else f"{height}p")
    if type(bitrate) is int and bitrate > 0:
        labels.append(f"{bitrate} kb/s")
    if item.get("purpose") == "cover":
        labels.append("封面")
    if option.get("videoOnly"):
        labels.append("无音轨")
    if option.get("merge"):
        labels.append("合并音视频轨")
    if option.get("extractAudio"):
        labels.append("提取原音轨")
    return " · ".join(labels)


def ffmpeg_path():
    # The app also checks imageio-ffmpeg installed in the active Python environment.
    executable = shutil.which("ffmpeg")
    if executable is None and Path(__file__).with_name("app.py").is_file():
        from app import ffmpeg_executable
        executable = ffmpeg_executable()
    if executable and shutil.which(executable):
        return executable
    # Windows launcher may use the project's .venv while this command runs under system Python.
    binaries = Path(__file__).resolve().parent / ".venv" / "Lib" / "site-packages" / "imageio_ffmpeg" / "binaries"
    return next((str(path) for path in sorted(binaries.glob("ffmpeg-win*.exe")) if path.is_file()), None)


def response_json(response):
    raw = response.read(4 * 1024 * 1024 + 1)
    if len(raw) <= 4 * 1024 * 1024:
        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                return data
        except (ValueError, UnicodeError):
            pass
    return {}


class LocalService:
    def __init__(self, base, timeout):
        self.base = urlsplit(base)
        self.timeout = timeout
        if (self.base.scheme not in ("http", "https") or not self.base.hostname
                or self.base.username is not None or self.base.password is not None
                or self.base.path not in ("", "/") or self.base.query or self.base.fragment):
            raise ValueError("base")
        self.port = self.base.port

    def request(self, path, data=None, destination=None, expected=None, timeout=None):
        connect = http.client.HTTPSConnection if self.base.scheme == "https" else http.client.HTTPConnection
        conn = connect(self.base.hostname, self.port, timeout=self.timeout if timeout is None else timeout)
        try:
            body = None if data is None else json.dumps(data).encode()
            headers = {"Origin": f"{self.base.scheme}://{self.base.netloc}", "Content-Type": "application/json"}
            conn.request("GET" if body is None else "POST", path, body, headers)
            response = conn.getresponse()
            if response.status >= 300:
                raise DiagnosticError(safe_reason(response_json(response), response.status))
            if destination is None:
                return response_json(response)
            length = response.getheader("Content-Length")
            if length is not None and (not length.isdecimal() or int(length) != expected):
                raise DiagnosticError("响应声明的大小与准备好的文件不一致")
            count = 0
            deadline = time.monotonic() + self.timeout
            with destination.open("wb") as out:
                while chunk := response.read(256 * 1024):
                    count += len(chunk)
                    if count > expected:
                        raise DiagnosticError(f"实际传输已超过声明的 {expected:,} 字节")
                    out.write(chunk)
                    if time.monotonic() > deadline:
                        raise DiagnosticError(f"传输超时，已收取 {count:,} 字节")
            if count != expected or not count:
                raise DiagnosticError(f"仅收取 {count:,} / {expected:,} 字节")
            return count
        finally:
            conn.close()


def iso_image(path):
    # AVIF/HEIF and MP4 can all be read by FFmpeg's mov demuxer. Identify image brands
    # only inside an actual ftyp box, excluding its four-byte minor version.
    with path.open("rb") as stream:
        head = stream.read(4096)
    if len(head) < 16 or head[4:8] != b"ftyp":
        return False
    size = int.from_bytes(head[:4], "big")
    offset = 8
    if size == 1 and len(head) >= 24:
        size = int.from_bytes(head[8:16], "big")
        offset = 16
    end = min(size or len(head), len(head))
    if end < offset + 8:
        return False
    brands = [head[offset:offset+4], *(head[i:i+4] for i in range(offset + 8, end - 3, 4))]
    return any(brand in {b"avif", b"avis", b"heic", b"heix", b"heim", b"heis", b"hevc",
                         b"hevx", b"hevm", b"hevs", b"mif1", b"msf1"} for brand in brands)


def decode(path, kind, executable, timeout):
    # A single PNG also has a FFmpeg video stream. Require the right input container
    # before mapping streams, including the special case of ISO BMFF images.
    is_iso_image = iso_image(path)
    if is_iso_image and kind != "image":
        raise DiagnosticError(f"所选素材为{KINDS[kind]}，收到的是 AVIF 或 HEIF 图片容器")
    demuxers = {
        "video": "mov,matroska,webm,mpegts,mpeg,avi,flv,ogg",
        "audio": "mov,matroska,webm,mpegts,ogg,aac,mp3,flac,wav",
        "image": "mov,avif,heif" if is_iso_image else "png_pipe,jpeg_pipe,gif,gif_pipe,webp_pipe,bmp_pipe,ico,svg_pipe",
    }
    tracks = ["-map", {"audio": "0:a", "video": "0:V", "image": "0:v"}[kind]]
    if kind == "video":
        tracks += ["-map", "0:a?"]
    command = [executable, "-nostdin", "-v", "error", "-xerror", "-abort_on", "empty_output_stream",
               "-protocol_whitelist", "file", "-format_whitelist", demuxers[kind], "-i", str(path),
               *tracks, "-f", "null", "-"]
    result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE, timeout=timeout)
    if result.returncode:
        message = result.stderr.lower()
        if re.search(rb"decoder[^\n]*(?:not found|not available)|no decoder (?:could be |was )?found|"
                     rb"unknown decoder|unrecognized option|decoding requested, but no decoder", message):
            raise DecoderUnavailable
        if b"not on whitelist" in message or b"matches no streams" in message:
            raise DiagnosticError(f"文件容器或媒体轨与所选{KINDS[kind]}类型不符")
        raise DiagnosticError("FFmpeg 未能完整解码所选类型的媒体")


def diagnose(url, service, kind="auto"):
    start = time.monotonic()
    stage, since, ticket = "识别素材", start, None

    def report(message):
        print(f"{stage} · {time.monotonic()-since:.1f} 秒 · {message}", flush=True)

    try:
        data = service.request("/api/collect", {"urls": [url]})
        if not isinstance(data.get("items"), list):
            raise DiagnosticError("下载服务响应异常，请确认端口和版本")
        route = {"proxy": "代理", "direct": "直连"}.get(data.get("networkRoute"), "未知")
        version = data.get("version")
        if isinstance(version, str) and re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){1,2}", version):
            print(f"正在运行的下载服务 · v{version}")
        print(f"服务出网方式 · {route}　服务端 FFmpeg · {'可用' if data.get('ffmpeg') else '未检测到'}")
        choice = media_option(data["items"], kind, data.get("ffmpeg"))
        if not choice:
            reasons = [safe_reason(issue) for source in data.get("sources", []) for issue in source.get("issues", [])]
            raise DiagnosticError("未取得所选类型的原生素材" + (" · " + " / ".join(dict.fromkeys(reasons)) if reasons else ""))
        item, index, option = choice
        report(option_label(item, index, option))
        stage, since = "准备文件", time.monotonic()
        if not re.fullmatch(r"[A-Za-z0-9_-]{22}", str(data.get("scan"))) or type(item["id"]) is not int:
            raise DiagnosticError("识别响应缺少有效的素材编号")
        prepared = service.request(f"/api/prepare/{data['scan']}/{item['id']}", {"format": index})
        if not re.fullmatch(r"/api/prepared/[A-Za-z0-9_-]{22}", str(prepared.get("ticket"))):
            raise DiagnosticError("准备响应缺少有效的任务编号")
        ticket = prepared["ticket"]
        while True:
            status = service.request(ticket)
            if status.get("state") == "ready":
                break
            if status.get("state") not in ("queued", "working"):
                raise DiagnosticError(safe_reason(status))
            if time.monotonic() - since >= service.timeout:
                raise DiagnosticError("等待准备文件超时")
            time.sleep(0.5)
        size = status.get("size")
        prefix = "/api/download/" + ticket.rsplit("/", 1)[1] + "/"
        path = status.get("url")
        if type(size) is not int or size < 1 or not isinstance(path, str) or not path.startswith(prefix):
            raise DiagnosticError("准备响应缺少文件大小或站内下载地址")
        report(f"{size:,} 字节")
        stage, since = "传输文件", time.monotonic()
        with tempfile.TemporaryDirectory(prefix="page-media-check-") as directory:
            file = Path(directory) / "media"
            received = service.request(path, destination=file, expected=size)
            report(f"已收取 {received:,} 字节，与服务声明一致")
            stage, since = "完整解码", time.monotonic()
            executable = ffmpeg_path()
            if not executable:
                report("仅已验收字节数，本机未检测到 FFmpeg")
                return 3
            try:
                decode(file, item["kind"], executable, service.timeout)
            except DecoderUnavailable:
                report("本机 FFmpeg 缺少所需的解码器或选项，仅已验收字节数")
                return 3
            except subprocess.TimeoutExpired:
                report("验证超时，仅已验收字节数")
                return 3
            report("FFmpeg 验证通过")
            return 0
    except DiagnosticError as exc:
        report(f"失败 · {exc}")
    except (ConnectionError, http.client.HTTPException):
        report("失败 · 与下载服务的连接未建立或已中断，请确认本机服务仍在运行")
    except TimeoutError:
        report("失败 · 等待下载服务超时")
    except OSError as exc:
        report(f"失败 · 本机系统错误 {exc.errno or '?'}")
    except (KeyError, TypeError, ValueError, AttributeError):
        report("失败 · 下载服务响应格式异常")
    finally:
        if ticket:
            try:
                service.request(ticket, {}, timeout=min(3, service.timeout))
            except (OSError, http.client.HTTPException, DiagnosticError):
                pass
        print(f"总耗时 · {time.monotonic()-start:.1f} 秒", flush=True)
    return 1


def main():
    parser = ArgumentParser(description="通过正在运行的下载服务诊断一条素材，完成后自动删除临时文件。")
    parser.add_argument("url", metavar="URL", help="要测试的单条网页或媒体链接")
    parser.add_argument("-b", "--base", default="http://127.0.0.1:8766", help="下载服务根地址（默认本机 8766 端口）")
    parser.add_argument("-k", "--kind", choices=("auto", *KINDS), default="auto", help="要测试的素材类型")
    parser.add_argument("-t", "--timeout", type=int, default=600, help="单阶段等待秒数（默认 600）")
    args = parser.parse_args()
    try:
        parsed = urlsplit(args.url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname or any(c.isspace() for c in args.url):
            parser.error("请输入一条完整的 HTTP(S) 链接")
        service = LocalService(args.base, args.timeout)
        if args.timeout <= 0:
            parser.error("等待时间须为正整数")
    except ValueError:
        parser.error("请核对链接和服务地址，服务地址仅包含协议、主机及端口")
    try:
        return diagnose(args.url, service, args.kind)
    except KeyboardInterrupt:
        print("已停止诊断")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
