"""Read public image galleries and video metadata using installed extractors."""

from collections import defaultdict
from collections.abc import Mapping
from contextlib import redirect_stdout
from email.utils import parsedate_to_datetime
import errno
import math
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import socket
import ssl
import subprocess
import sys
import time
from urllib.parse import parse_qs, urljoin, urlsplit

from public_network import AddressBlocked, ProxyError, configured_proxy, is_public_ip


WORKER = Path(__file__).resolve()
MAX_ITEMS = 100
MAX_SEGMENTS = 1600
MAX_FORMATS = 32
IMAGE_TYPES = {"avif", "bmp", "gif", "heic", "jpeg", "jpg", "png", "svg", "webp"}
MEDIA_TYPES = {
    "video": {"avi", "flv", "m4v", "mkv", "mov", "mp4", "mpeg", "ogv", "ts", "webm"},
    "audio": {"aac", "flac", "m4a", "mp3", "ogg", "opus", "wav", "webm"},
}
HLS_PROTOCOLS = {"m3u8", "m3u8_native"}
HTTP_PROTOCOLS = {"http", "https", "http_dash_segments"}
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",
                 "youtube-nocookie.com", "www.youtube-nocookie.com"}


def resolve(url, *, generic=False, format_ids=(), check_cancelled=None):
    options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    command = [sys.executable, "-E", "-B", str(WORKER), url]
    if generic:
        command.append("generic")
    elif format_ids:
        command.extend(("formats", *format_ids))
    try:
        with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, **options) as process:
            deadline = time.monotonic() + 45
            try:
                while True:
                    if check_cancelled:
                        check_cancelled()
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise subprocess.TimeoutExpired(command, 45)
                    try:
                        output, _ = process.communicate(timeout=min(remaining, 0.5) if check_cancelled else remaining)
                        break
                    except subprocess.TimeoutExpired:
                        continue
                if process.returncode:
                    raise subprocess.CalledProcessError(process.returncode, command)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.communicate()
        if len(output) <= 6 * 1024 * 1024:
            payload = json.loads(output)
            if isinstance(payload, dict):
                return payload
    except subprocess.TimeoutExpired:
        return {"issues": [{"error": "provider_timeout"}]}
    except subprocess.CalledProcessError as error:
        return {"issues": [{"error": "provider_process_failed", "detail": error.returncode}]}
    except OSError:
        return {"issues": [{"error": "provider_start_failed"}]}
    except ValueError:
        pass
    return {"issues": [{"error": "provider_output_invalid"}]}


def youtube_watch_url(url):
    parts = urlsplit(url)
    path = parts.path.strip("/")
    if parts.hostname in {"youtu.be", "www.youtu.be"}:
        identifier = path
    elif parts.hostname in YOUTUBE_HOSTS:
        if path == "watch":
            identifier = parse_qs(parts.query).get("v", [""])[0]
        else:
            section, _, identifier = path.partition("/")
            if section not in {"shorts", "live", "embed", "v"}:
                return ""
    else:
        return ""
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", identifier):
        return f"https://www.youtube.com/watch?v={identifier}"
    return ""


def reported_issue(message):
    message = message.casefold().replace("’", "'")
    patterns = (
        ("source_verification", ("confirm you're not a bot", "unusual traffic")),
        ("source_age_restricted", ("confirm your age", "age-restricted", "age restricted")),
        ("source_login_required", ("this video is private", "private video", "members-only",
                                   "only available to members", "login required", "only works when logged-in")),
        ("source_region_restricted", ("not available in your country", "not available in your region",
                                      "geo-restricted")),
        ("source_unavailable", ("video unavailable", "this video has been removed",
                                "this video is not available", "video does not exist")),
        ("provider_javascript", ("no supported javascript runtime", "javascript runtime is not available",
                                 "challenge solver script distribution")),
        ("source_no_formats", ("no video formats found", "requested format is not available")),
    )
    return next((code for code, phrases in patterns if any(phrase in message for phrase in phrases)), "")


def retry_after_seconds(value):
    value = value.strip() if isinstance(value, str) else ""
    if re.fullmatch(r"[0-9]{1,10}", value):
        return int(value)
    if not value or len(value) > 128:
        return None
    try:
        date = parsedate_to_datetime(value)
        if date.tzinfo is not None:
            return max(0, math.ceil(date.timestamp() - time.time()))
    except (ValueError, TypeError, OSError, OverflowError):
        pass
    return None


def extraction_issue(error, provider):
    pending = [error]
    seen = set()
    messages = []
    status = None
    retry_after = None
    timed_out = False
    disconnected = False
    leaf_name = type(error).__name__
    while pending and len(seen) < 20:
        item = pending.pop()
        if not isinstance(item, BaseException) or id(item) in seen:
            continue
        if isinstance(item, (AddressBlocked, ProxyError)):
            return {"error": item.code, "detail": provider}
        if isinstance(item, socket.gaierror):
            return {"error": "dns_failed", "detail": provider}
        if isinstance(item, ssl.SSLCertVerificationError):
            return {"error": "source_certificate_failed", "detail": provider}
        if isinstance(item, ssl.SSLError):
            return {"error": "source_tls_failed", "detail": provider}
        timed_out |= isinstance(item, TimeoutError)
        disconnected |= isinstance(item, ConnectionError)
        seen.add(id(item))
        leaf_name = type(item).__name__
        response = getattr(item, "response", None)
        for number in (getattr(item, "status", None), getattr(item, "code", None),
                       getattr(response, "status_code", None), getattr(response, "status", None)):
            if type(number) is int and 400 <= number < 600 and status is None:
                status = number
            if number == status and status in (429, 503) and retry_after is None:
                headers = getattr(response, "headers", None) or getattr(item, "headers", None)
                if hasattr(headers, "get"):
                    retry_after = retry_after_seconds(headers.get("Retry-After"))
        messages.append(str(item)[:1400])
        for attr in ("__cause__", "__context__", "cause", "reason"):
            pending.append(getattr(item, attr, None))
        info = getattr(item, "exc_info", ())
        if isinstance(info, tuple) and len(info) > 1:
            pending.append(info[1])
    if timed_out:
        return {"error": "source_timeout", "detail": provider}
    if disconnected:
        return {"error": "source_connection_failed", "detail": provider}
    message = " ".join(messages)
    category = reported_issue(message)
    if category and category != "source_no_formats":
        return {"error": category, "detail": provider}
    if status is None:
        match = re.search(r"\bHTTP(?: Error| status)? ([45]\d{2})\b", message, re.IGNORECASE)
        status = int(match[1]) if match else None
    if status is not None:
        result = {"error": "upstream_status", "detail": status}
        if retry_after is not None:
            result["retryAfter"] = retry_after
        return result
    if category:
        return {"error": category, "detail": provider}
    return {"error": "provider_failed", "detail": f"{provider} · {leaf_name[:40]}"}


class ExtractorMessages:
    def __init__(self):
        self.issue = ""

    def debug(self, _):
        pass

    def warning(self, message):
        self.issue = reported_issue(message) or self.issue

    error = warning


def restrict_worker_network():
    for name in list(os.environ):
        if name.lower() in {"http_proxy", "https_proxy", "all_proxy", "no_proxy"}:
            os.environ.pop(name, None)
    os.environ["NO_PROXY"] = "*"
    proxy = configured_proxy()
    native_connect = socket.socket.connect
    native_connect_ex = socket.socket.connect_ex
    native_lookup = socket.getaddrinfo

    def check(sock, address):
        if sock.family in (socket.AF_INET, socket.AF_INET6) and not is_public_ip(address[0]):
            raise AddressBlocked(address[0])

    def connect(sock, address):
        check(sock, address)
        if proxy and sock.family in (socket.AF_INET, socket.AF_INET6) and sock.type == socket.SOCK_STREAM:
            return proxy.tunnel(sock, address, dial=native_connect)
        return native_connect(sock, address)

    def connect_ex(sock, address):
        if proxy and sock.family in (socket.AF_INET, socket.AF_INET6) and sock.type == socket.SOCK_STREAM:
            try:
                connect(sock, address)
                return 0
            except OSError as error:
                return error.errno or errno.EIO
        check(sock, address)
        return native_connect_ex(sock, address)

    def lookup(host, port, family=0, type=0, proto=0, flags=0):
        return proxy.resolve(host, port, family, type, proto, flags, lookup=native_lookup)

    if proxy:
        socket.getaddrinfo = lookup
    socket.socket.connect = connect
    socket.socket.connect_ex = connect_ex
    # The optional native HTTP transport does not use Python sockets.
    sys.modules["curl_cffi"] = None


def http_url(value):
    return isinstance(value, str) and len(value) <= 8192 and value.startswith(("http://", "https://"))


def url_extension(url):
    parts = urlsplit(url)
    return (PurePosixPath(parts.path).suffix.removeprefix(".")
            or parse_qs(parts.query).get("format", [""])[0]).lower()


MEDIA_REQUEST_HEADERS = frozenset({"Accept", "Accept-Language", "Origin", "Referer", "User-Agent"})


def request_headers(data, referer, *, gallery=False):
    headers = {"Referer": referer.split("#", 1)[0]}
    # gallery-dl's per-file HTTP metadata uses a different key from yt-dlp.
    inputs = [data.get("http_headers")]
    if gallery:
        inputs.append(data.get("_http_headers"))
    for supplied in inputs:
        if not isinstance(supplied, Mapping):
            continue
        for key, value in supplied.items():
            name = key.title() if isinstance(key, str) else ""
            if name not in MEDIA_REQUEST_HEADERS:
                continue
            if value is None:
                headers.pop(name, None)
                continue
            if isinstance(value, bytes):
                try:
                    value = value.decode("ascii")
                except UnicodeDecodeError:
                    continue
            if (isinstance(value, str) and 0 < len(value) <= 2048
                    and all(32 <= ord(char) < 127 for char in value)):
                headers[name] = value
    return headers


def gallery_items(url, state):
    from gallery_dl import extractor
    from gallery_dl.extractor.message import Message

    root = extractor.find(url)
    if root is None:
        return []
    state["matched"] = True
    found = []
    pending = [(root, url, 0)]
    visited = {url}
    for source, referer, depth in pending:
        source.initialize()
        for message, address, data in source:
            if not http_url(address) or not isinstance(data, dict):
                continue
            if message == Message.Queue and depth < 2 and len(pending) < 8 and address not in visited:
                visited.add(address)
                child = extractor.find(address)
                if child:
                    pending.append((child, address, depth + 1))
            if message != Message.Url or data.get("_http_method", "GET") != "GET" or data.get("_http_data"):
                continue
            suffix = str(data.get("extension") or url_extension(address)).lower()
            if suffix in IMAGE_TYPES:
                kind = "image"
            elif suffix in MEDIA_TYPES["video"]:
                kind = "video"
            elif suffix in MEDIA_TYPES["audio"]:
                kind = "audio"
            else:
                continue
            found.append({
                "kind": kind, "url": address, "suffix": suffix,
                "poster": source_thumbnail(data) if kind in {"image", "video"} else "",
                "width": dimension(data, "width"), "height": dimension(data, "height"),
                "headers": request_headers(data, referer, gallery=True),
            })
            if len(found) >= MAX_ITEMS:
                return found
    return found


def video_entries(item, depth=0):
    if not isinstance(item, dict) or depth >= 3:
        return
    if item.get("entries") is None:
        yield item
        return
    for entry in item["entries"]:
        yield from video_entries(entry, depth + 1)


def dimension(info, key):
    value = info.get(key)
    return value if isinstance(value, int) and 0 < value <= 32768 else 0


def source_thumbnail(info):
    for key in ("thumbnail", "thumbnail_url", "poster"):
        if http_url(info.get(key)):
            return info[key]
    thumbnails = info.get("thumbnails")
    if not isinstance(thumbnails, (list, tuple)):
        return ""
    available = (thumb for thumb in thumbnails if isinstance(thumb, dict) and http_url(thumb.get("url")))
    best = max(available, key=lambda thumb: dimension(thumb, "width") * dimension(thumb, "height"), default=None)
    return best["url"] if best else ""


def number(info, key):
    value = info.get(key)
    return value if isinstance(value, (int, float)) and 0 < value < 1e10 else 0


def available_track(info, kind, referer):
    url = info.get("url")
    if not http_url(url) or info.get("has_drm"):
        return None
    suffix = info.get("ext")
    if kind == "audio":
        suffix = {"mp4": "m4a", "weba": "webm"}.get(suffix, suffix)
    protocol = info.get("protocol") or urlsplit(url).scheme
    if protocol not in HTTP_PROTOCOLS | HLS_PROTOCOLS:
        return None
    mode = "file"
    fragments = []
    if protocol in HLS_PROTOCOLS or url_extension(url) == "m3u8":
        mode = "hls"
    elif info.get("fragments"):
        base = info.get("fragment_base_url") or url
        if protocol != "http_dash_segments" or len(info["fragments"]) > MAX_SEGMENTS:
            return None
        for part in info["fragments"]:
            address = part.get("url") or part.get("path")
            if part.get("range") or not isinstance(address, str):
                return None
            address = urljoin(base, address)
            if not http_url(address):
                return None
            fragments.append(address)
        mode = "segments"
    elif protocol == "http_dash_segments":
        return None
    if suffix not in MEDIA_TYPES[kind]:
        return None
    return {
        "url": url, "kind": kind, "mode": mode, "suffix": suffix, "format_id": info.get("format_id"),
        "headers": request_headers(info, referer), "fragments": fragments,
    }


def video_quality(info):
    return (
        dimension(info, "height"), dimension(info, "width"), number(info, "fps"),
        number(info, "vbr") or number(info, "tbr"),
    )


def audio_quality(info):
    return (number(info, "abr") or number(info, "tbr"), number(info, "asr"))


def audio_metadata(candidate):
    return {
        "bitrate": round(audio_quality(candidate)[0]),
        "language": str(candidate.get("language") or "")[:40],
        "codec": str(candidate.get("acodec") or "")[:40],
        "audio_channels": dimension(candidate, "audio_channels"),
        "drc": bool(re.search(r"\bdrc\b", str(candidate.get("format_note") or ""), re.I)
                    or str(candidate.get("format_id") or "").endswith("-drc")),
    }


def describe_audio_choices(info, choices):
    if not choices:
        return None
    # Prefer the source's original language when the extractor identifies it.
    def priority(choice):
        quality, candidate, track = choice
        preference = candidate.get("language_preference")
        return (preference if isinstance(preference, (int, float)) else -1,
                quality, track["mode"] == "file")

    options = []
    seen = set()
    for _, candidate, track in sorted(choices, key=priority, reverse=True):
        key = (track["format_id"], track["url"])
        if key in seen:
            continue
        seen.add(key)
        options.append({**describe_media(info, candidate, [track]), **audio_metadata(candidate)})
        if len(options) == MAX_FORMATS:
            break
    return {**options[0], "variants": options[1:]}


def extracted_audio_suffix(codec):
    codec = str(codec or "").lower()
    if re.fullmatch(r"mp4a\.40\.(?:1|2|3|4|5|17|23|29|39)", codec):
        return "m4a"
    return {"aac": "m4a", "alac": "m4a", "mp3": "mp3", "opus": "opus",
            "vorbis": "ogg", "flac": "flac"}.get(codec)


def muxed_audio_options(info, video):
    # Muxed tbr includes video. Only abr describes the sound the user will get.
    choices = {}
    for candidates in video.values():
        for _, candidate, track in candidates:
            metadata = audio_metadata(candidate)
            suffix = extracted_audio_suffix(metadata["codec"])
            if not suffix or not (candidate.get("vcodec") not in (None, "", "unknown", "none")
                                  or dimension(candidate, "height")):
                continue
            metadata["bitrate"] = round(number(candidate, "abr"))
            identity = (metadata["language"], metadata["codec"], metadata["audio_channels"],
                        metadata["bitrate"], metadata["drc"])
            # Among equivalent audio tracks, prefer the cheaper video to fetch.
            preference = candidate.get("language_preference")
            rank = (preference if isinstance(preference, (int, float)) else -1, metadata["bitrate"],
                    metadata["audio_channels"], not metadata["drc"],
                    -(number(candidate, "tbr") or float("inf")),
                    -(number(candidate, "filesize") or number(candidate, "filesize_approx") or float("inf")),
                    -(dimension(candidate, "height") or float("inf")), track["mode"] == "file")
            if identity not in choices or rank > choices[identity][0]:
                option = {**describe_media(info, candidate, [track]), **metadata, "kind": "audio",
                          "suffix": suffix, "width": 0, "height": 0, "muxed": False, "extract_audio": True}
                choices[identity] = rank, option
    if not choices:
        return None
    options = [option for _, option in sorted(choices.values(), key=lambda choice: choice[0], reverse=True)]
    return {**options[0], "variants": options[1:MAX_FORMATS]}


def video_characteristics(info):
    codec = str(info.get("vcodec") or "").lower().partition(".")[0]
    family = {
        "vp09": "vp9", "vp9": "vp9", "vp08": "vp8", "vp8": "vp8", "av01": "av1", "av1": "av1",
        "avc1": "h264", "avc3": "h264", "h264": "h264", "hvc1": "hevc", "hev1": "hevc",
        "hevc": "hevc", "h265": "hevc",
    }.get(codec)
    dynamic_range = str(info.get("dynamic_range") or "").upper()
    if dynamic_range in ("UNKNOWN", "NONE"):
        return None
    signature = (family, dimension(info, "width"), dimension(info, "height"), number(info, "fps"), dynamic_range)
    return signature if all(signature) else None


def best_media(info, referer, *, format_ids=()):
    info = {**info, "thumbnail": source_thumbnail(info)}
    video = defaultdict(list)
    audio = []
    for candidate in info.get("formats") or [info]:
        if not isinstance(candidate, dict):
            continue
        if format_ids and str(candidate.get("format_id")) not in format_ids:
            continue
        audio_only = candidate.get("vcodec") == "none"
        kind = "audio" if audio_only else "video"
        track = available_track(candidate, kind, referer)
        if not track:
            continue
        if audio_only:
            if candidate.get("acodec") != "none":
                audio.append((audio_quality(candidate), candidate, track))
        else:
            video[dimension(candidate, "height")].append((video_quality(candidate), candidate, track))
    if not video and not audio:
        return None
    audio_item = describe_audio_choices(info, audio) or muxed_audio_options(info, video)
    if not video:
        return audio_item
    best_audio = max(audio, key=lambda item: item[0])[2] if audio else None

    formats = []
    alternatives = []
    for _, choices in sorted(video.items(), reverse=True):
        with_audio = [choice for choice in choices if choice[1].get("acodec") != "none"]
        _, metadata, track = max(choices if best_audio else with_audio or choices, key=lambda choice: (
            choice[0], choice[1].get("acodec") != "none"
        ))
        split = metadata.get("acodec") == "none" and best_audio is not None
        formats.append(describe_media(info, metadata, [track, best_audio] if split else [track]))
        muxed_track = None
        if split and with_audio:
            _, muxed_metadata, muxed_track = max(with_audio, key=lambda choice: choice[0])
            formats.append(describe_media(info, muxed_metadata, [muxed_track]))
        if track["mode"] != "file" and (signature := video_characteristics(metadata)):
            direct = [choice for choice in choices if choice[2]["mode"] == "file"
                      and video_characteristics(choice[1]) == signature]
            if direct:
                _, direct_info, direct_track = max(direct, key=lambda choice: choice[0])
                already_listed = muxed_track and (direct_track["url"] == muxed_track["url"] or
                    direct_track["format_id"] and direct_track["format_id"] == muxed_track["format_id"])
                if not already_listed:
                    tracks = [direct_track]
                    if direct_info.get("acodec") == "none" and best_audio:
                        tracks.append(best_audio)
                    alternatives.append(describe_media(info, direct_info, tracks))
    # Retain all original quality choices before adding optional transports to the capped list.
    formats.extend(alternatives[:max(0, MAX_FORMATS - len(formats))])
    formats.sort(key=lambda option: (option["video_only"], -option["height"]))
    return {**formats[0], "variants": formats[1:MAX_FORMATS], "audio_item": audio_item}


def describe_media(info, metadata, tracks):
    track = tracks[0]
    suffix = track["suffix"]
    if len(tracks) > 1:
        audio_suffix = tracks[1]["suffix"]
        if suffix in {"mp4", "m4v", "mov"} and audio_suffix in {"aac", "m4a"}:
            suffix = "mp4"
        elif suffix == "webm" and audio_suffix in {"opus", "ogg", "webm"}:
            suffix = "webm"
        else:
            suffix = "mkv"
    return {
        "url": track["url"], "kind": track["kind"], "suffix": suffix,
        "label": str(info.get("title") or "")[:160], "poster": info.get("thumbnail") or "",
        "width": dimension(metadata, "width"), "height": dimension(metadata, "height"),
        "tracks": tracks,
        "muxed": track["kind"] == "video" and metadata.get("acodec") not in (None, "none"),
        "video_only": track["kind"] == "video" and metadata.get("acodec") == "none" and len(tracks) == 1,
    }


def subtitle_items(info, referer):
    """One directly downloadable VTT or SRT rendition per language."""
    title = str(info.get("title") or "Subtitles")[:110]
    found = {}
    for key in ("subtitles", "automatic_captions"):
        languages = info.get(key)
        if not isinstance(languages, dict):
            continue
        for language, renditions in languages.items():
            if (not isinstance(language, str) or language == "live_chat" or language in found
                    or not isinstance(renditions, list)):
                continue
            supported = [r for r in renditions if isinstance(r, dict)
                         and r.get("ext") in ("vtt", "srt") and http_url(r.get("url"))
                         and r.get("protocol") in (None, "http", "https")
                         and not r.get("fragments") and not r.get("has_drm")]
            if not supported:
                continue
            rendition = min(supported, key=lambda r: r["ext"] != "vtt")
            headers = request_headers(info, referer)
            headers.update(request_headers(rendition, headers.get("Referer", referer)))
            parts = urlsplit(rendition["url"])
            is_youtube_caption = parts.hostname in YOUTUBE_HOSTS and parts.path == "/api/timedtext"
            query = parse_qs(parts.query) if is_youtube_caption else {}
            target = query.get("tlang", [""])[0]
            automatic = key == "automatic_captions"
            found[language] = {
                "url": rendition["url"], "kind": "subtitle", "suffix": rendition["ext"],
                "language": language[:40], "automatic": automatic,
                "translated": bool(target), "target_language": target[:40],
                "original_automatic": automatic and not target and (is_youtube_caption or language.endswith("-orig")),
                "label": f"{title} - {language[:40]}",
                "headers": headers,
            }
    return sorted(found.values(), key=lambda caption: (
        caption["automatic"], caption["translated"],
        caption["target_language"].lower().split("-", 1)[0] not in {"zh", "en"},
    ))[:MAX_ITEMS]


def video_items(url, state, *, generic=False, format_ids=()):
    from yt_dlp import YoutubeDL
    from yt_dlp.extractor import gen_extractor_classes

    reader = next((cls for cls in gen_extractor_classes()
                   if (cls.ie_key() == "Generic") == generic and cls.suitable(url)), None)
    if reader is None:
        return []
    state["matched"] = True
    options = {
        "quiet": True, "ignore_no_formats_error": True,
        "writesubtitles": not format_ids, "writeautomaticsub": not format_ids,
        "proxy": "", "plugin_dirs": [], "usenetrc": False,
        "retries": 0, "extractor_retries": 0, "playlistend": MAX_ITEMS, "noplaylist": True,
    }
    if shutil.which("node"):
        options["js_runtimes"] = {"deno": {}, "node": {}}
    timeouts = (8, 16) if not generic and configured_proxy() else (8,)
    for attempt, timeout in enumerate(timeouts, start=1):
        messages = ExtractorMessages()
        items = []
        audio_items = []
        authored_captions = []
        automatic_captions = []
        try:
            with YoutubeDL({**options, "logger": messages, "socket_timeout": timeout}) as downloader:
                info = downloader.extract_info(url, download=False, ie_key=reader.ie_key())
                for entry in video_entries(info):
                    if not entry.get("is_live"):
                        referer = entry.get("webpage_url") or url
                        entry_captions = []
                        if not format_ids and len(authored_captions) < MAX_ITEMS:
                            for caption in subtitle_items(entry, referer):
                                pool = automatic_captions if caption["automatic"] else authored_captions
                                if len(pool) < MAX_ITEMS:
                                    pool.append(caption)
                                    entry_captions.append(caption)
                        item = best_media(entry, referer, format_ids=format_ids)
                        if item:
                            if item["kind"] == "video" and entry_captions:
                                item["subtitle_urls"] = [caption["url"] for caption in entry_captions]
                            companion = item.pop("audio_item", None)
                            items.append(item)
                            if companion:
                                audio_items.append(companion)
                    if len(items) >= MAX_ITEMS:
                        break
        except Exception as error:
            if attempt < len(timeouts) and extraction_issue(error, "yt-dlp")["error"] == "source_timeout":
                continue
            raise
        if not (items or authored_captions or automatic_captions) and messages.issue:
            state["issue"] = {"error": messages.issue, "detail": "yt-dlp"}
        return (items + audio_items + authored_captions + automatic_captions)[:MAX_ITEMS]


def inspect_link(url, *, generic=False, format_ids=()):
    youtube = youtube_watch_url(url)
    output = {"matched": bool(youtube), "items": [], "issues": []}
    video_reader = ("yt-dlp", "yt_dlp", video_items)
    readers = (video_reader,) if youtube or generic else (("gallery-dl", "gallery_dl", gallery_items), video_reader)
    for name, package, reader in readers:
        state = {"matched": False}
        try:
            if format_ids:
                items = video_items(youtube, state, format_ids=format_ids) if youtube else []
            else:
                items = reader(url, state, generic=True) if generic else reader(youtube or url, state)
            output["items"].extend(items)
            if state.get("issue"):
                output["issues"].append(state["issue"])
        except ModuleNotFoundError as missing:
            code = "provider_dependency" if missing.name == package else "provider_failed"
            output["issues"].append({"error": code, "detail": name})
        except Exception as error:
            output["issues"].append(extraction_issue(error, name))
        output["matched"] |= state["matched"]
    if not output["items"] and output["matched"]:
        issues = output["issues"]
        access_errors = {"upstream_status", "source_login_required", "source_verification",
                         "source_region_restricted", "source_age_restricted", "source_unavailable"}
        access_failed = any(issue["error"] in access_errors for issue in issues)
        # Two readers of one post can report an access failure and an empty format list.
        # Only report an empty list as a diagnosis when the source gave no access error.
        distinct = []
        for issue in issues:
            if access_failed and issue["error"] == "source_no_formats":
                continue
            if issue not in distinct:
                distinct.append(issue)
        output["issues"] = distinct
    # Prefer the video format selected from the full source quality list.
    output["items"].sort(key=lambda item: bool(item.get("tracks")), reverse=True)
    return output


def main():
    url = sys.argv[1]
    if not http_url(url):
        raise SystemExit(2)
    restrict_worker_network()
    with redirect_stdout(sys.stderr):
        args = sys.argv[2:]
        format_ids = args[1:] if args[:1] == ["formats"] else ()
        result = inspect_link(url, generic=args == ["generic"], format_ids=format_ids)
    print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
