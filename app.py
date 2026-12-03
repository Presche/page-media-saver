"""Local web app for saving publicly linked images and videos."""

import argparse
from base64 import b64encode
from collections import OrderedDict, deque
from concurrent.futures import CancelledError, FIRST_COMPLETED, ThreadPoolExecutor, as_completed, wait
from contextlib import ExitStack, contextmanager, nullcontext
from dataclasses import dataclass, field, replace
from email.utils import collapse_rfc2231_value, parsedate_to_datetime
import errno
from functools import lru_cache
import hashlib
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from html.parser import HTMLParser
from itertools import zip_longest
import io
import ipaddress
import json
from math import ceil
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import select
import shutil
import socket
import ssl
import subprocess
from tempfile import SpooledTemporaryFile, TemporaryDirectory, gettempdir
import threading
import time
from urllib.parse import parse_qs, parse_qsl, quote, unquote, urlencode, urljoin, urlsplit, urlunsplit
import zipfile

import caption_translation
import providers
from public_network import (AddressBlocked, PROXY_ENV, ProxyError, configured_proxy,
                            is_public_ip, parse_proxy, recover_fake_ip_proxy)


APP_VERSION = "0.7.1"
MIB = 1024 * 1024
LOCAL_CAPTION_LIMIT = 2 * MIB
JSON_BODY_LIMIT = 96 * 1024
PREPARE_PATH = re.compile(r"/api/prepare/([\w-]{22})/(\d{1,3})")
HTML_LIMIT = 2 * MIB
PREVIEW_LIMIT = 12 * MIB
FILE_LIMIT = 8192 * MIB
ARCHIVE_LIMIT = 80 * MIB
MAX_ITEMS = 100
MAX_BATCH = 20
MAX_SOURCES = 8
URL_LIMIT = 8192
CONNECT_TIMEOUT = 6
READ_TIMEOUT = 30
MEDIA_TIME_LIMIT = 4 * 60 * 60
MEDIA_CONNECTIONS = threading.BoundedSemaphore(12)
MAX_RATE_LIMIT_WAIT = 30
# Two active collections can inspect four sources each. Abandoned blocking reads keep their slot.
SOURCE_CONCURRENCY = 8
SOURCE_WORKERS = ThreadPoolExecutor(max_workers=SOURCE_CONCURRENCY, thread_name_prefix="media-source")
SOURCE_CAPACITY = threading.BoundedSemaphore(SOURCE_CONCURRENCY)
COLLECTION_POLL = 0.08
MANIFEST_TYPES = {"application/vnd.apple.mpegurl", "application/x-mpegurl",
                  "audio/mpegurl", "audio/x-mpegurl", "application/dash+xml"}
MEDIA_TYPES = {
    "image/jpeg": ("image", "jpg"),
    "image/png": ("image", "png"),
    "image/webp": ("image", "webp"),
    "image/avif": ("image", "avif"),
    "image/gif": ("image", "gif"),
    "image/svg+xml": ("image", "svg"),
    "image/bmp": ("image", "bmp"),
    "image/heic": ("image", "heic"),
    "image/x-icon": ("image", "ico"),
    "image/vnd.microsoft.icon": ("image", "ico"),
    "video/mp4": ("video", "mp4"),
    "application/mp4": ("video", "mp4"),
    "video/webm": ("video", "webm"),
    "video/ogg": ("video", "ogv"),
    "video/quicktime": ("video", "mov"),
    "video/x-matroska": ("video", "mkv"),
    "video/x-m4v": ("video", "m4v"),
    "video/mpeg": ("video", "mpeg"),
    "video/mp2t": ("video", "ts"),
    "video/x-msvideo": ("video", "avi"),
    "video/x-flv": ("video", "flv"),
    "audio/aac": ("audio", "aac"),
    "audio/mp4": ("audio", "m4a"),
    "audio/mpeg": ("audio", "mp3"),
    "audio/flac": ("audio", "flac"),
    "audio/ogg": ("audio", "ogg"),
    "audio/opus": ("audio", "opus"),
    "audio/wav": ("audio", "wav"),
    "audio/webm": ("audio", "webm"),
    "text/vtt": ("subtitle", "vtt"),
    "application/x-subrip": ("subtitle", "srt"),
    "application/pdf": ("file", "pdf"),
    "application/zip": ("file", "zip"),
}
MIME_ALIASES = {"application/x-zip-compressed": "application/zip", "audio/x-wav": "audio/wav",
                "audio/wave": "audio/wav", "application/x-pdf": "application/pdf"}
MIME_BY_EXTENSION = {ext: mime for mime, (_, ext) in MEDIA_TYPES.items()}
MIME_BY_EXTENSION["jpeg"] = "image/jpeg"
MIME_BY_EXTENSION["mp4"] = "video/mp4"
MIME_BY_EXTENSION["webm"] = "video/webm"
MIME_BY_EXTENSION["oga"] = "audio/ogg"
STATIC = Path(__file__).with_name("static")
WORKSPACE_ID = hashlib.sha256(os.fsencode(os.path.normcase(str(STATIC.resolve().parent)))).hexdigest()
LAUNCH_PORT = STATIC.parent / ".workspace-port"
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/compatibility": ("compatibility.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/caption-tools.js": ("caption-tools.js", "text/javascript; charset=utf-8"),
    "/clip-captions.js": ("clip-captions.js", "text/javascript; charset=utf-8"),
    **{"/" + name: (name, "text/javascript; charset=utf-8")
       for name in ("image-tools.js", "export-rules.js", "device-tools.js", "compatibility.js", "connection.js")},
    "/app.css": ("app.css", "text/css; charset=utf-8"),
}
TLS = ssl.create_default_context()


class AppError(Exception):
    def __init__(self, code, status=400, detail=None, retry_after=None, source_stage=None, *,
                 origin_host="", cooling_down=False):
        super().__init__(code)
        self.code = code
        self.status = status
        self.detail = detail
        self.origin_host = origin_host
        self.retry_after = retry_after
        self.source_stage = source_stage
        self.cooling_down = cooling_down

    def payload(self):
        data = {"error": self.code, "detail": self.detail}
        if self.retry_after is not None:
            data["retryAfter"] = self.retry_after
        if self.source_stage is not None:
            data["sourceStage"] = self.source_stage
        return data


class OriginCooldowns:
    def __init__(self):
        self.entries = OrderedDict()
        self.lock = threading.Lock()

    def claim(self, host):
        with self.lock:
            if host not in self.entries:
                return None
            until, probe = self.entries[host]
            remaining = ceil(until - time.monotonic())
            if remaining > 0 or probe is not None:
                raise AppError("upstream_status", 502, 429, remaining if remaining > 0 else None,
                               origin_host=host, cooling_down=True)
            probe = object()
            self.entries[host] = (until, probe)
            return probe

    def defer(self, host, delay):
        now = time.monotonic()
        with self.lock:
            prior, _ = self.entries.get(host, (now, None))
            until = max(prior, now + delay)
            self.entries[host] = (until, None)
            self.entries.move_to_end(host)
            if len(self.entries) > 256:
                self.entries.popitem(last=False)

    def release(self, host, probe):
        if probe is not None:
            with self.lock:
                if self.entries.get(host, (None, None))[1] is probe:
                    del self.entries[host]


ORIGIN_COOLDOWNS = OriginCooldowns()


def is_rate_limited(error):
    return error.code == "upstream_status" and error.detail == 429


def normalize_url(value):
    value = value.strip()
    if not value or len(value) > URL_LIMIT or re.search(r"[\x00-\x20\x7f\\]", value):
        raise AppError("invalid_url")
    try:
        parts = urlsplit(value)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError
        if parts.username is not None or parts.password is not None:
            raise ValueError
        host = parts.hostname.rstrip(".").encode("idna").decode("ascii")
        if not host or "%" in host:
            raise ValueError
        default_port = 443 if parts.scheme == "https" else 80
        if parts.port not in (None, default_port):
            raise ValueError
        path = quote(parts.path or "/", safe="/%:@!$&'()*+,;=-._~")
        query = quote(parts.query, safe="/%?:@!$&'()*+,;=-._~[]")
    except (ValueError, UnicodeError):
        raise AppError("invalid_url") from None
    authority = f"[{host}]" if ":" in host else host
    normalized = urlunsplit((parts.scheme, authority, path, query, ""))
    if len(normalized) > URL_LIMIT:
        raise AppError("invalid_url")
    return normalized


def public_addresses(host, port):
    return lookup_public_addresses(host, port, configured_proxy(), int(time.monotonic() // 60))


@lru_cache(maxsize=256)
def lookup_public_addresses(host, port, proxy, _cache_window):
    if host == "localhost" or host.endswith(".localhost"):
        raise AppError("private_address")
    try:
        if proxy:
            entries = proxy.resolve(host, port, kind=socket.SOCK_STREAM, lookup=socket.getaddrinfo)
        else:
            entries = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except ProxyError as error:
        raise AppError(error.code, 502) from None
    except OSError:
        raise AppError("dns_failed", 502) from None
    if not entries:
        raise AppError("dns_failed", 502)
    addresses = [
        (family, kind, protocol, address)
        for family, kind, protocol, _, address in entries if is_public_ip(address[0])
    ]
    if addresses:
        return addresses
    codes = {AddressBlocked(entry[4][0]).code for entry in entries}
    code = "reserved_dns_address" if "reserved_dns_address" in codes else "private_address"
    raise AppError(code)


class OriginConnection(http.client.HTTPConnection):
    def __init__(self, host, port, addresses, secure, proxy=None):
        self.default_port = http.client.HTTPS_PORT if secure else http.client.HTTP_PORT
        super().__init__(host, port, timeout=CONNECT_TIMEOUT)
        self.addresses = addresses
        self.secure = secure
        self.proxy = proxy

    def connect(self):
        deadline = time.monotonic() + CONNECT_TIMEOUT
        last_error = OSError("connect timed out")
        for index, (family, kind, protocol, address) in enumerate(self.addresses):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            connection = socket.socket(family, kind, protocol)
            try:
                attempt_timeout = remaining if index == len(self.addresses) - 1 else min(2, remaining)
                connection.settimeout(attempt_timeout)
                if self.proxy:
                    self.proxy.tunnel(connection, address)
                else:
                    connection.connect(address)
                connection.settimeout(max(0.1, deadline - time.monotonic()))
                if self.secure:
                    connection = TLS.wrap_socket(connection, server_hostname=self.host)
                connection.settimeout(READ_TIMEOUT)
                self.sock = connection
                return
            except OSError as error:
                last_error = error
                connection.close()
        raise last_error


@contextmanager
def fetch(url, supplied_headers=()):
    headers = {
        "User-Agent": "PageMediaSaver/0.2",
        "Accept": "*/*",
        "Accept-Encoding": "identity",
        "Connection": "close",
    }
    headers.update(supplied_headers)
    url = normalize_url(url)
    proxy = configured_proxy()
    for _ in range(5):
        parts = urlsplit(url)
        secure = parts.scheme == "https"
        port = 443 if secure else 80
        probe = ORIGIN_COOLDOWNS.claim(parts.hostname)
        connection = None
        try:
            addresses = public_addresses(parts.hostname, port)
            connection = OriginConnection(parts.hostname, port, addresses, secure, proxy)
            target = urlunsplit(("", "", parts.path, parts.query, ""))
            connection.request("GET", target, headers=headers)
            with connection.getresponse() as response:
                wait = None
                if response.status in (429, 503):
                    wait = providers.retry_after_seconds(response.getheader("Retry-After"))
                if response.status == 429 and wait is not None:
                    ORIGIN_COOLDOWNS.defer(parts.hostname, wait)
                else:
                    ORIGIN_COOLDOWNS.release(parts.hostname, probe)
                if response.status in (301, 302, 303, 307, 308):
                    location = response.getheader("Location")
                    if not location:
                        raise AppError("redirect_failed", 502)
                    try:
                        url = normalize_url(urljoin(url, location))
                    except (ValueError, AppError):
                        raise AppError("redirect_failed", 502) from None
                    continue
                if response.status != 200 and not (response.status == 206 and "Range" in headers):
                    raise AppError("upstream_status", 502, response.status, wait, origin_host=parts.hostname)
                if response.getheader("Content-Encoding", "identity").lower() != "identity":
                    raise AppError("unsupported_encoding", 502)
                yield url, response
                return
        except ProxyError as error:
            raise AppError(error.code, 502) from None
        except TimeoutError:
            raise AppError("source_timeout", 502) from None
        except (OSError, http.client.HTTPException):
            raise AppError("upstream_failed", 502) from None
        finally:
            ORIGIN_COOLDOWNS.release(parts.hostname, probe)
            if connection is not None:
                connection.close()
    raise AppError("redirect_failed", 502)


def content_type(response):
    mime = response.headers.get_content_type() if "Content-Type" in response.headers else ""
    return MIME_ALIASES.get(mime, mime)


def range_validator(response):
    etag = response.getheader("ETag", "")
    if etag:
        return ("ETag", etag) if re.fullmatch(r'"[\x21\x23-\x7e]{0,510}"', etag) else None
    modified = response.getheader("Last-Modified", "")
    date = response.getheader("Date", "")
    if not re.fullmatch(r"[A-Za-z0-9,: ]{20,40}", modified):
        return None
    try:
        if (parsedate_to_datetime(date) - parsedate_to_datetime(modified)).total_seconds() >= 60:
            return "Last-Modified", modified
    except (TypeError, ValueError, OverflowError):
        pass
    return None


def transient_error(error):
    return (error.code in {"source_timeout", "upstream_failed", "dns_failed", "proxy_failed", "proxy_dns_failed"}
            or error.code == "upstream_status" and error.detail in {408, 500, 502, 503, 504}
            and not error.retry_after)


class MediaReader:
    """Recover a source response without ever emitting the same bytes twice."""

    def __init__(self, url, headers, stack, deadline, check, window, read_retries, transfer, source_stage):
        self.url = url
        self.request_headers = dict(headers)
        self.stack = stack
        self.deadline = deadline
        self.check = check
        self.final = None
        self.headers = None
        self.length = None
        self.validator = None
        self.response = None
        self.window = window
        self.part_end = None
        self.offset = 0
        self.digest = hashlib.sha256()
        self.retries = 0
        self.read_retries = read_retries
        self.transfer = transfer
        self.source_stage = source_stage
        self.rate_retries = 0
        self.direct_cdn = bool(window)
        self.pin_redirect = self.direct_cdn
        self.verify_end = False

    def check_active(self):
        if self.check:
            self.check(0)
        if time.monotonic() >= self.deadline:
            raise AppError("source_timeout", 502)

    def verify_prefix(self, response):
        prefix = hashlib.sha256()
        remaining = self.offset
        while remaining:
            self.check_active()
            chunk = response.read1(min(256 * 1024, remaining))
            if not chunk:
                raise AppError("upstream_failed", 502)
            prefix.update(chunk)
            remaining -= len(chunk)
        if prefix.digest() != self.digest.digest():
            raise AppError("source_changed", 409, "prefix")

    def verify_metadata(self, response, length):
        if self.length is not None and length is not None and self.length != length:
            raise AppError("source_changed", 409, "length")
        # A conditional 206 may omit representation headers from the prior response.
        if "Content-Type" not in response.headers:
            return
        current = content_type(response)
        generic = {"application/octet-stream", "binary/octet-stream"}
        if "Content-Type" not in self.headers:
            if current not in MEDIA_TYPES and current not in MANIFEST_TYPES and current not in generic:
                raise AppError("source_changed", 409, "content_type")
            return
        previous = self.headers.get_content_type()
        previous = MIME_ALIASES.get(previous, previous)
        binary_alias = ((previous in generic and (current in MEDIA_TYPES or current in generic))
                        or (current in generic and previous in MEDIA_TYPES))
        if previous != current and not binary_alias:
            raise AppError("source_changed", 409, "content_type")

    def open(self, whole=False):
        self.check_active()
        while not MEDIA_CONNECTIONS.acquire(timeout=0.25):
            self.check_active()
        self.stack.callback(MEDIA_CONNECTIONS.release)
        headers = self.request_headers.copy()
        end = self.offset + self.window - 1 if self.window else None
        if end is not None and self.length is not None:
            end = min(end, self.length - 1)
        if not whole and (self.window or self.offset and self.validator and self.length is not None):
            headers["Range"] = f"bytes={self.offset}-{end if end is not None else ''}"
            if self.offset and self.validator:
                headers["If-Range"] = self.validator[1]
        target = self.url
        if self.pin_redirect and self.final and not whole:
            parts = urlsplit(self.final)
            if (parts.scheme == "https" and (parts.hostname or "").endswith(".googlevideo.com")
                    and "range" not in parse_qs(parts.query) and "/range/" not in parts.path):
                target = self.final
        try:
            final, response = self.stack.enter_context(fetch(target, headers))
        except AppError as error:
            if (target != self.url and error.code == "upstream_status" and error.detail in (403, 404, 410)):
                self.stack.close()
                self.pin_redirect = False
                return self.open(whole)
            if (self.headers is None and self.window and error.code == "upstream_status"
                    and error.detail in (400, 403, 416)):
                self.stack.close()
                self.window = 0
                return self.open()
            raise
        length = response.length
        self.part_end = None
        self.verify_end = False
        if response.status == 206:
            span = re.fullmatch(r"bytes (\d{1,18})-(\d{1,18})/(\d{1,18})", response.getheader("Content-Range", ""))
            if not span or "Range" not in headers:
                raise AppError("source_changed", 409, "content_range")
            start, last, length = map(int, span.groups())
            if (start != self.offset or start > last or last >= length
                    or end is not None and last > end
                    or response.length not in (None, last - start + 1)):
                raise AppError("source_changed", 409, "content_range")
            self.part_end = last + 1
            if self.headers is None and self.part_end < length and not range_validator(response):
                # Without a validator, use one whole representation.
                self.stack.close()
                self.window = 0
                return self.open()
        else:
            self.window = 0
        if self.headers is None:
            self.final, self.headers, self.length = final, response.headers, length
            self.validator = range_validator(response)
            if not self.validator:
                self.window = 0
        else:
            self.verify_metadata(response, length)
            if response.status == 206:
                same_validator = (self.validator and headers.get("If-Range") == self.validator[1]
                                  and response.getheader(self.validator[0]) in (None, self.validator[1]))
                if self.final != final or not same_validator:
                    if self.direct_cdn:
                        # A validator applies to one URI. Verify the already delivered
                        # bytes against a whole response before adopting a different edge.
                        self.stack.close()
                        self.window = 0
                        return self.open(whole=True)
                    raise AppError("source_changed", 409, "resource_validator")
                self.response = response
                return
            # Some origins ignore Range or expose no strong validator. Verify the
            # already delivered prefix before joining bytes from the new response.
            self.verify_prefix(response)
            self.final = final
            self.validator = range_validator(response)
            self.verify_end = self.length is not None and length is None
            if self.length is None:
                self.length = length
        self.response = response

    def reopen(self, error=None):
        while True:
            if error is not None:
                self.stack.close()
                if not isinstance(error, AppError):
                    error = AppError("source_timeout" if isinstance(error, TimeoutError) else "upstream_failed", 502)
                if is_rate_limited(error):
                    error.source_stage = self.source_stage
                    if (self.source_stage == "subtitle" or error.retry_after is None or not self.transfer
                            or self.rate_retries and not error.cooling_down):
                        raise error
                    self.rate_retries += not error.cooling_down
                    self.transfer.wait_rate_limit(error, self.deadline, self.check_active)
                else:
                    retries = self.read_retries if error.code in {"source_timeout", "upstream_failed"} else 4
                    if not transient_error(error) or self.retries >= retries:
                        raise error
                    delay = 0.25 * 2 ** self.retries
                    self.retries += 1
                    until = time.monotonic() + delay
                    while (remaining := until - time.monotonic()) > 0:
                        self.check_active()
                        time.sleep(min(0.25, remaining))
            try:
                self.open()
                return
            except (AppError, OSError, http.client.HTTPException) as failure:
                error = failure

    def read1(self, size):
        if self.length is not None:
            size = min(size, self.length - self.offset)
        if size <= 0:
            return b""
        while True:
            self.check_active()
            if self.part_end == self.offset:
                self.stack.close()
                self.retries = 0
                self.reopen()
            try:
                amount = min(size, self.part_end - self.offset) if self.part_end is not None else size
                chunk = self.response.read1(amount)
                if not chunk and self.length is not None and self.offset < self.length:
                    raise AppError("upstream_failed", 502)
                if self.verify_end and self.offset + len(chunk) == self.length and self.response.read1(1):
                    raise AppError("source_changed", 409, "length")
            except (AppError, OSError, http.client.HTTPException) as error:
                self.reopen(error)
                continue
            self.offset += len(chunk)
            self.digest.update(chunk)
            return chunk

    read = read1


@contextmanager
def fetch_media(url, headers, deadline, progress=None, *, direct_track=False, read_retries=4,
                transfer=None, source_stage=None, checkpoint=None):
    stack = ExitStack()
    try:
        host = urlsplit(url).hostname or ""
        window = 2 * MIB if direct_track and host.endswith(".googlevideo.com") else 0
        reader = checkpoint.reader if checkpoint else None
        if reader is None:
            reader = MediaReader(url, headers, stack, deadline, progress, window, read_retries, transfer, source_stage)
        else:
            reader.stack, reader.deadline = stack, deadline
            reader.check, reader.transfer = progress, transfer
            reader.retries = reader.rate_retries = 0
        reader.reopen()
        if checkpoint:
            checkpoint.reader = reader
        yield reader.final, reader
    finally:
        # A write error from the caller is local to its destination.
        stack.close()


def extension(url):
    suffix = PurePosixPath(unquote(urlsplit(url).path)).suffix.removeprefix(".").lower()
    return suffix if suffix in MIME_BY_EXTENSION else ""


def attachment_filename(response):
    headers = response.headers
    value = headers.get("Content-Disposition", "")
    if not value or len(value) > 4096 or headers.get_content_disposition() != "attachment":
        return ""
    plain = extended = ""
    for key, name in headers.get_params(header="Content-Disposition", failobj=()):
        if key.lower() != "filename":
            continue
        if isinstance(name, tuple):
            try:
                extended = collapse_rfc2231_value(name, errors="strict")
            except (UnicodeError, LookupError):
                continue
        elif not plain:
            plain = name
    return (extended or plain).replace("\\", "/").rsplit("/", 1)[-1].strip(" .")


def media_mime(url, response, suffix="", kind="", *, attachment=""):
    mime = content_type(response)
    if mime in MEDIA_TYPES:
        return mime
    suffix = suffix or extension(url) or PurePosixPath(attachment).suffix[1:].lower()
    if mime == "text/plain" and suffix in {"vtt", "srt"}:
        return MIME_BY_EXTENSION[suffix]
    if mime == "application/ogg" and suffix in {"oga", "ogg", "ogv", "opus"}:
        return MIME_BY_EXTENSION[suffix]
    if mime in ("", "application/octet-stream", "binary/octet-stream"):
        if suffix == "webm" and kind == "audio":
            return "audio/webm"
        return MIME_BY_EXTENSION.get(suffix)
    return None


def unexpected_media(response, kind):
    mime = content_type(response)
    detail = {"expected": kind, "received": mime} if re.fullmatch(r"[a-z0-9.+-]{1,40}/[a-z0-9.+-]{1,64}", mime) else None
    return AppError("unsupported_media", 422, detail)


def copy_bounded(response, destination, limit, deadline=None, progress=None, *, offset=0):
    expected = response.length
    if expected is not None and expected > limit:
        raise AppError("too_large", 413, limit // MIB)
    deadline = deadline or time.monotonic() + 45
    size = offset
    while True:
        if progress:
            progress(0)
        if time.monotonic() > deadline:
            raise AppError("upstream_failed", 502)
        chunk = response.read1(min(64 * 1024, limit + 1 - size))
        if not chunk:
            break
        size += len(chunk)
        if size > limit:
            raise AppError("too_large", 413, limit // MIB)
        if progress:
            progress(len(chunk))
        destination.write(chunk)
    if expected is not None and expected != size:
        raise AppError("upstream_failed", 502)
    return size


def best_srcset(value):
    candidates = []
    # A comma inside a URL is legal. A descriptor or trailing comma ends a candidate.
    remaining = value.strip()
    while remaining:
        match = re.match(r"(\S+)(?:\s+|$)", remaining)
        if not match:
            break
        url = match.group(1)
        remaining = remaining[match.end():]
        if url.endswith(","):
            descriptor = ""
            url = url.rstrip(",")
        else:
            descriptor, _, remaining = remaining.partition(",")
        descriptor = descriptor.strip()
        if not url.lower().startswith(("data:", "blob:")):
            rank = float(descriptor[:-1]) if re.fullmatch(r"\d+(?:\.\d+)?[wx]", descriptor) else 1
            candidates.append((rank, url))
        remaining = remaining.lstrip(" ,\t\n\r")
    return max(candidates, key=lambda item: item[0])[1] if candidates else ""


@dataclass(frozen=True)
class Track:
    url: str
    kind: str
    suffix: str
    mode: str
    headers: tuple
    fragments: tuple
    format_id: str = ""


@dataclass(frozen=True)
class LocalSubtitle:
    content: bytes = field(repr=False)
    language: str = ""


@dataclass(frozen=True)
class Media:
    url: str
    kind: str
    label: str = ""
    poster: str = ""
    suffix: str = ""
    platform: str = ""
    width: int = 0
    height: int = 0
    headers: tuple = ()
    tracks: tuple = ()
    direct: bool = False
    video_only: bool = False
    transcode: bool = False
    variants: tuple = ()
    source_page: str = ""
    purpose: str = ""
    bitrate: int = 0
    language: str = ""
    codec: str = ""
    audio_channels: int = 0
    drc: bool = False
    extract_audio: bool = False
    origin_page: str = ""
    automatic: bool = False
    translated: bool = False
    target_language: str = ""
    original_automatic: bool = False
    subtitle_urls: tuple = ()
    embedded_subtitle: "Media | LocalSubtitle | None" = None
    caption_source: "Media | None" = field(default=None, repr=False)

    def subtitle_format(self):
        return self.suffix if self.suffix in {"mp4", "mkv", "webm"} else "mkv"

    def subtitle_stem(self):
        return clean_filename(self.label, "", self.kind) if self.label else filename(self.url, "", self.kind)

    def display_format(self):
        data = self.format_data()
        if self.kind == "video":
            data.update(subtitleFormat=self.subtitle_format().upper(), subtitleStem=self.subtitle_stem())
            if clip_file_source(self):
                data["streamPreview"] = True
                data["rangeClip"] = clip_file_source(self, for_export=True) is not None
        return data

    def format_data(self):
        hls = len(self.tracks) == 1 and self.tracks[0].mode == "hls" and not self.extract_audio
        return {
            "format": "HLS" if hls else self.suffix.upper(),
            **({"language": self.language, "automatic": self.automatic, "translated": self.translated,
                "targetLanguage": self.target_language, "originalAutomatic": self.original_automatic}
               if self.kind == "subtitle" else {}),
            "width": self.width,
            "height": self.height,
            "merge": len(self.tracks) > 1,
            "direct": self.direct,
            "directSource": bool(self.kind == "video" and self.tracks
                                 and self.tracks[0].mode == "file" and not self.transcode),
            "videoOnly": self.video_only,
            "transcode": self.transcode,
            **({"extractAudio": True} if self.extract_audio else {}),
            **({"bitrate": self.bitrate, "language": self.language, "codec": self.codec,
                "audioChannels": self.audio_channels, "drc": self.drc} if self.kind == "audio" else {}),
        }

    def display(self, index):
        return {
            "id": index,
            "kind": self.kind,
            "purpose": self.purpose,
            "name": self.label or filename(self.url, self.suffix, self.kind),
            "host": urlsplit(self.url).hostname,
            "platform": self.platform,
            "preview": self.kind == "image" or bool(self.poster),
            "previewThumbnail": self.kind == "image" and bool(self.poster) and self.poster != self.url,
            **self.display_format(),
            "variants": [option.display_format() for option in (self, *self.variants)] if self.variants else [],
        }

    def select_format(self, index):
        if type(index) is not int or not 0 <= index <= len(self.variants):
            raise AppError("invalid_selection")
        return replace(self.variants[index - 1], origin_page=self.origin_page, subtitle_urls=self.subtitle_urls) if index else self


def display_items(items):
    # Let the browser reuse the same image request for a video, its audio and its cover.
    image_ids = {item.url: index for index, item in enumerate(items) if item.kind == "image"}
    subtitle_ids = {item.url: index for index, item in enumerate(items) if item.kind == "subtitle"}
    cards = []
    for index, item in enumerate(items):
        card = item.display(index)
        if item.kind == "video":
            card["subtitleIds"] = [subtitle_ids[url] for url in item.subtitle_urls if url in subtitle_ids]
        if item.kind != "image" and item.poster in image_ids:
            card["posterImageId"] = image_ids[item.poster]
        cards.append(card)
    return cards


def youtube_caption_track(url):
    parts = urlsplit(url)
    if parts.hostname in providers.YOUTUBE_HOSTS and parts.path == "/api/timedtext":
        query = parse_qs(parts.query)
        if query.get("v") and query.get("lang"):
            return tuple(query.get(field, [""])[0] for field in ("v", "lang", "kind", "name"))
    return None


def match_original_caption(subtitle, items, allowed_urls=None):
    if not subtitle.translated:
        return subtitle
    target = caption_translation.supported_target(subtitle.target_language)
    key = youtube_caption_track(subtitle.url)
    if not key or caption_translation.language_tag(key[1]).split("-")[0] != "en" or not caption_translation.installed(target):
        return subtitle
    # Both tracks must be explicitly listed by the extractor for the same recording and audio language.
    for candidate in items:
        if (candidate.kind == "subtitle" and not candidate.translated
                and (allowed_urls is None or candidate.url in allowed_urls)
                and youtube_caption_track(candidate.url) == key):
            return replace(subtitle, caption_source=candidate)
    return subtitle


def select_download(items, index, variant, subtitle_index=None):
    selected = items[index].select_format(variant)
    if subtitle_index is None:
        return match_original_caption(selected, items) if selected.kind == "subtitle" else selected
    if (selected.kind != "video" or type(subtitle_index) is not int or not 0 <= subtitle_index < len(items)):
        raise AppError("invalid_selection")
    subtitle = items[subtitle_index]
    if subtitle.kind != "subtitle" or subtitle.url not in selected.subtitle_urls:
        raise AppError("invalid_selection")
    return replace(selected, embedded_subtitle=match_original_caption(subtitle, items, selected.subtitle_urls))


def wikimedia_article(url):
    """Return the title of a wiki document, leaving file-serving routes alone."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    if not (host.endswith((".wikimedia.org", ".wikipedia.org")) or host in {"wikimedia.org", "wikipedia.org"}):
        return ""
    path = unquote(parts.path)
    if not path.startswith("/wiki/"):
        return ""
    title = path[len("/wiki/"):]
    return "" if title.lower().startswith(("special:filepath/", "special:redirect/file/")) else title


class PageMedia(HTMLParser):
    def __init__(self, page, *, media_elements_only=False):
        super().__init__(convert_charrefs=True)
        self.page = page
        self.base = ""
        self.title = ""
        self.in_title = False
        self.picture_source = ""
        self.linked_image = ""
        self.in_picture = False
        self.video_poster = None
        self.video_elements = []
        self.active_video = None
        self.in_audio = False
        self.embedded_video = False
        self.candidates = []
        self.covers = []
        self.media_elements_only = media_elements_only
        location = urlsplit(page)
        self.freesound_clip = (re.fullmatch(r"/people/[^/]+/sounds/(\d+)/?", location.path)
                               if location.hostname in {"freesound.org", "www.freesound.org"} else None)
        self.demo_frame = False
        self.in_pre = False
        self.code_block = None
        self.media_examples = []
        self.example_budget = 64 * 1024

    def handle_starttag(self, tag, attrs):
        if self.media_elements_only and tag not in {"video", "audio", "source", "track"}:
            return
        attrs = {name: value or "" for name, value in attrs}
        if self.freesound_clip:
            # The anonymous player and share panel advertise the available encodes.
            for key in ("data-mp3", "data-ogg", "data-static-file-url"):
                if key in attrs:
                    self.add(attrs[key], "audio")
        if tag == "pre":
            self.in_pre = True
        elif tag == "code" and self.in_pre and self.example_budget > 0 and len(self.media_examples) < 12:
            self.code_block = []
        elif tag == "iframe" and not attrs.get("srcdoc") and attrs.get("src", "").strip().lower() in {"", "about:blank"}:
            labels = " ".join(attrs.get(key, "") for key in ("id", "name", "class", "title", "aria-label"))
            if re.search(r"(?:^|[\W_])(?:output|preview|result|demo)(?:$|[\W_])", labels, re.I):
                self.demo_frame = True
        elif tag == "title":
            self.in_title = True
        elif tag == "base" and not self.base and attrs.get("href"):
            self.base = attrs["href"]
        elif tag == "picture":
            self.in_picture = True
            self.picture_source = ""
        elif tag == "img":
            srcset = attrs.get("data-srcset") or attrs.get("data-lazy-srcset") or attrs.get("srcset") or ""
            thumbnail = attrs.get("data-src") or attrs.get("data-lazy-src") or attrs.get("src") or ""
            source = (
                self.linked_image
                or attrs.get("data-original")
                or attrs.get("data-full-url")
                or best_srcset(srcset)
                or self.picture_source
                or thumbnail
            )
            self.add(source, "image", attrs.get("alt", ""), poster=thumbnail if thumbnail != source else "")
        elif tag == "video":
            self.embedded_video = True
            self.active_video = {"video": [], "subtitle": []}
            self.video_poster = attrs.get("poster", "")
            self.add(self.video_poster, "image", attrs.get("title", ""), purpose="cover")
            self.add(attrs.get("src") or attrs.get("data-src"), "video", poster=self.video_poster, element=self.active_video)
        elif tag == "audio":
            self.in_audio = True
            self.add(attrs.get("src") or attrs.get("data-src"), "audio")
        elif tag == "track" and (self.video_poster is not None or self.in_audio):
            if attrs.get("kind", "subtitles").lower() in {"subtitles", "captions"}:
                language = attrs.get("srclang", "")[:40]
                self.add(attrs.get("src"), "subtitle", attrs.get("label") or language, language=language,
                         element=None if self.in_audio else self.active_video)
        elif tag == "source" and self.video_poster is not None and not self.in_audio:
            self.add(attrs.get("src"), "video", poster=self.video_poster, element=self.active_video)
        elif tag == "source" and self.in_audio:
            self.add(attrs.get("src"), "audio")
        elif tag == "source" and self.in_picture and not self.picture_source:
            self.picture_source = best_srcset(attrs.get("data-srcset") or attrs.get("srcset", ""))
        elif tag in {"iframe", "embed", "object"} and (attrs.get("src") or attrs.get("data")):
            self.embedded_video = True
        elif tag == "a":
            href = attrs.get("href", "")
            mime = None
            if attrs.get("type", "").split(";")[0].strip().lower() not in {"text/html", "application/xhtml+xml"}:
                resolved = self.resolve(self.resolve(self.page, self.base) or self.page, href)
                if resolved and resolved != self.page and not wikimedia_article(resolved):
                    mime = MIME_BY_EXTENSION.get(extension(resolved))
            self.linked_image = href if mime and MEDIA_TYPES[mime][0] == "image" else ""
            if mime:
                self.add(href, MEDIA_TYPES[mime][0])
        elif tag == "meta":
            name = (attrs.get("property") or attrs.get("name") or "").lower()
            value = attrs.get("content")
            if name in {"og:image", "og:image:url", "og:image:secure_url", "twitter:image"}:
                self.add(value, "image")
            elif name == "twitter:player:stream" and value:
                stream_mime = MIME_BY_EXTENSION.get(extension(self.resolve(self.page, value)))
                self.add(value, "audio" if stream_mime and MEDIA_TYPES[stream_mime][0] == "audio" else "video")
            elif name in {"og:video", "og:video:url", "og:video:secure_url"}:
                self.add(value, "video")
            elif name in {"og:audio", "og:audio:url", "og:audio:secure_url"}:
                self.add(value, "audio")

    def handle_endtag(self, tag):
        if tag == "code" and self.code_block is not None:
            source = "".join(self.code_block).strip()
            if re.match(r"<(?:video|audio|figure)(?:\s|>)", source, re.I):
                self.media_examples.append(source)
            self.code_block = None
        elif tag == "pre":
            self.in_pre = False
            self.code_block = None
        elif tag == "title":
            self.in_title = False
        elif tag == "a":
            self.linked_image = ""
        elif tag == "picture":
            self.in_picture = False
            self.picture_source = ""
        elif tag == "video":
            self.video_poster = None
            self.active_video = None
        elif tag == "audio":
            self.in_audio = False

    def handle_data(self, data):
        if self.code_block is not None:
            self.example_budget -= len(data)
            if self.example_budget < 0:
                self.code_block = None
            else:
                self.code_block.append(data)
        if self.in_title and len(self.title) < 250:
            self.title += data[:250]

    def add(self, source, kind, label="", poster="", purpose="", language="", element=None):
        candidates = self.covers if purpose == "cover" else self.candidates
        if source and len(candidates) < 1000:
            candidates.append(Media(source, kind, " ".join(label.split())[:160], poster, purpose=purpose, language=language))
            if element is not None:
                if not element["video"] and not element["subtitle"]:
                    self.video_elements.append(element)
                element[kind].append(source)

    def result(self):
        base = self.resolve(self.page, self.base) or self.page
        items = {}
        for raw in (*self.candidates, *self.covers):
            url = self.resolve(base, raw.url)
            if not url or url == self.page or wikimedia_article(url):
                continue
            if self.freesound_clip and raw.kind == "audio":
                parts = urlsplit(url)
                clip_id = self.freesound_clip[1]
                if parts.hostname in {"freesound.org", "www.freesound.org"} and re.fullmatch(
                    rf"/people/[^/]+/sounds/{clip_id}/download/.+", parts.path
                ):
                    # This endpoint requires an account even when the recording is CC0.
                    continue
                if parts.hostname == "cdn.freesound.org" and re.fullmatch(
                    rf"/previews/\d+/{clip_id}_\d+-(?:hq|lq)\.(?:mp3|ogg)", parts.path
                ):
                    raw = replace(raw, purpose="audio-preview")
            suffix = extension(url)
            mime = MIME_BY_EXTENSION.get(suffix)
            if mime and MEDIA_TYPES[mime][0] != raw.kind and not (suffix == "webm" and raw.kind == "audio"):
                continue
            unexpected = PurePosixPath(urlsplit(url).path.lower()).suffix
            if not suffix and unexpected in {".m3u8", ".mpd", ".html", ".htm"}:
                self.embedded_video |= raw.kind == "video"
                continue
            poster = self.resolve(base, raw.poster)
            previous = items.get(url)
            if previous:
                if not raw.purpose:
                    items[url] = replace(
                        previous, label=previous.label or raw.label, poster=previous.poster or poster,
                        language=previous.language or raw.language,
                    )
            else:
                items[url] = replace(raw, url=url, poster=poster, suffix=suffix or ("vtt" if raw.kind == "subtitle" else ""),
                                     headers=(("Referer", self.page),) if raw.purpose == "cover" or raw.kind == "subtitle" else ())
        for element in self.video_elements:
            # Resolve after parsing so <track> may precede <source> and a page <base> is respected.
            captions = [url for raw in element["subtitle"] if (url := self.resolve(base, raw)) in items
                        and items[url].kind == "subtitle"]
            if captions:
                for raw in element["video"]:
                    url = self.resolve(base, raw)
                    if url in items and items[url].kind == "video":
                        item = items[url]
                        items[url] = replace(item, subtitle_urls=tuple(dict.fromkeys((*item.subtitle_urls, *captions))))
        if self.demo_frame and self.media_examples and not any(item.kind in {"video", "audio"} for item in items.values()):
            # Live editors render a source-less output frame from escaped HTML. Only inspect explicit media elements.
            for source in self.media_examples:
                example = PageMedia(self.page, media_elements_only=True)
                example.base = base
                example.feed(source)
                example.close()
                _, example_items = example.result()
                supported = [item for item in example_items if extension(item.url)]
                if any(item.kind in {"video", "audio"} for item in supported):
                    for item in supported:
                        if len(items) >= 1000:
                            break
                        items.setdefault(item.url, item)
        media = list(items.values())
        if self.freesound_clip:
            media.sort(key=lambda item: (item.purpose != "audio-preview",
                                         not urlsplit(item.url).path.endswith(("-hq.mp3", "-hq.ogg"))))
        namespace, _, filename = wikimedia_article(self.page).partition(":")
        if namespace.lower() == "file" and filename:
            # File pages frequently list transcoded <source>s before their original download link.
            def original(item):
                parts = urlsplit(item.url)
                return parts.hostname == "upload.wikimedia.org" and unquote(parts.path.rsplit("/", 1)[-1]) == filename.replace(" ", "_")
            media.sort(key=original, reverse=True)
        return " ".join(self.title.split())[:180], media

    @staticmethod
    def resolve(base, source):
        if not source.strip() or source.lstrip().startswith("#"):
            return ""
        # Some Open Graph tags concatenate the page origin and an absolute CDN URL.
        if re.match(r"^https?://[^/?#]+https?://", source.strip(), re.I):
            return ""
        try:
            return normalize_url(urljoin(base, source.strip()))
        except (AppError, ValueError):
            return ""


def decode_html(data, response):
    if data.startswith(b"\xef\xbb\xbf"):
        return data.decode("utf-8-sig", errors="replace")
    charset = response.headers.get_content_charset()
    if not charset:
        match = re.search(rb'charset\s*=\s*["\']?([A-Za-z0-9_-]+)', data[:4096], re.I)
        charset = match[1].decode("ascii") if match else "utf-8"
    if charset.lower() in {"gb2312", "gbk"}:
        charset = "gb18030"
    try:
        return data.decode(charset, errors="replace")
    except (LookupError, UnicodeError):
        return data.decode("utf-8", errors="replace")


def read_page_html(response, check_cancelled):
    data = io.BytesIO()
    try:
        progress = (lambda _size: check_cancelled()) if check_cancelled else None
        copy_bounded(response, data, HTML_LIMIT, progress=progress)
    except AppError as error:
        if error.code == "too_large":
            raise AppError("page_too_large", 413) from None
        raise
    return decode_html(data.getvalue(), response)


def instagram_photo_post(url):
    try:
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.netloc.lower() not in {"instagram.com", "www.instagram.com"}:
            return ""
        path = re.fullmatch(r"/(?:[\w.]+/)?p/([A-Za-z0-9_-]{1,64})/?", parts.path)
        return path[1] if path else ""
    except ValueError:
        return ""


class InstagramPostMetadata(HTMLParser):
    access_gate = re.compile(r"account is private|(?:log|sign) in to (?:see|view|continue)|"
                             r"content (?:isn['’]t|is not) available", re.I)
    video_fields = {"og:video", "og:video:url", "og:video:secure_url"}

    def __init__(self):
        super().__init__()
        self.canonical = ""
        self.og = {}
        self.gated = False
        self.skip_text = False

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag in {"script", "style"}:
            self.skip_text = True
        elif tag == "form" and (values.get("action") or "").startswith("/accounts/login"):
            self.gated = True
        elif tag == "link" and "canonical" in (values.get("rel") or "").lower().split():
            self.canonical = values.get("href") or ""
        elif tag == "meta":
            key = (values.get("property") or "").lower()
            if key in self.video_fields or key in {"og:title", "og:description", "og:url", "og:type", "og:image"}:
                self.og.setdefault(key, values.get("content") or "")

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.skip_text = False

    def handle_data(self, data):
        if not self.skip_text and self.access_gate.search(data):
            self.gated = True

    def photo(self, post_id):
        title = self.og.get("og:title", "")
        description = self.og.get("og:description", "")
        if (self.gated or instagram_photo_post(self.canonical) != post_id
            or instagram_photo_post(self.og.get("og:url", "")) != post_id
            or self.og.get("og:type", "").lower() != "article" or not description
            or not re.match(r".+? on Instagram:\s*\S", title, re.I)
            or self.video_fields.intersection(self.og)
            or self.access_gate.search(title + " " + description)):
            return None
        image = normalize_url(self.og.get("og:image", ""))
        parts = urlsplit(image)
        suffix = extension(image)
        if parts.scheme != "https" or not parts.hostname.endswith(".cdninstagram.com") or suffix not in {
            "jpg", "jpeg", "png", "webp", "avif"
        }:
            return None
        return Media(image, "image", label=f"Instagram {post_id}", suffix=suffix, platform="Instagram",
                     purpose="image-preview")


def instagram_public_photo(url, post_id, check_cancelled):
    # Only the same anonymous post's published share image is eligible.
    try:
        if check_cancelled:
            check_cancelled()
        with fetch(url) as (final, response):
            if instagram_photo_post(final) != post_id or content_type(response) != "text/html":
                return None
            parser = InstagramPostMetadata()
            parser.feed(read_page_html(response, check_cancelled))
            parser.close()
            return parser.photo(post_id)
    except AppError:
        return None


def scan_page(url, *, check_cancelled=None):
    with fetch(url) as (final, response):
        attachment = attachment_filename(response)
        mime = media_mime(final, response, attachment=attachment)
        if mime:
            kind, suffix = MEDIA_TYPES[mime]
            label = clean_filename(PurePosixPath(attachment).stem, suffix, kind) if attachment else ""
            return final, "", [Media(final, kind, label=label, suffix=suffix)], False
        content = content_type(response)
        if content in MANIFEST_TYPES or urlsplit(final).path.lower().endswith((".m3u8", ".mpd")):
            return final, "", [], True
        if content not in ("text/html", "application/xhtml+xml", ""):
            raise AppError("unsupported_page", 422)
        page = PageMedia(final)
        html = read_page_html(response, check_cancelled)
        page.feed(html)
        page.close()
        title, items = page.result()
        embedded = page.embedded_video or '"VideoObject"' in html
        return final, title, items, not items or (
            embedded and not any(item.kind == "video" for item in items)
        )


def provider_headers(value):
    if not isinstance(value, dict):
        return ()
    return tuple(
        (key, item) for key, item in value.items()
        if key in providers.MEDIA_REQUEST_HEADERS and isinstance(item, str)
        and 0 < len(item) <= 8192 and all(32 <= ord(char) < 127 for char in item)
    )


def provider_track(data):
    if not isinstance(data, dict):
        raise AppError("unsupported_media", 422)
    kind = data.get("kind")
    suffix = data.get("suffix")
    mode = data.get("mode")
    fragments = data.get("fragments", [])
    if (kind not in providers.MEDIA_TYPES or suffix not in providers.MEDIA_TYPES[kind]
            or mode not in ("file", "hls", "segments") or not isinstance(fragments, list)
            or len(fragments) > providers.MAX_SEGMENTS):
        raise AppError("unsupported_media", 422)
    return Track(
        normalize_url(data.get("url", "")), kind, suffix, mode,
        provider_headers(data.get("headers")),
        tuple(normalize_url(fragment) for fragment in fragments),
        str(data.get("format_id") or "")[:100],
    )


def provider_media(data, source):
    if not isinstance(data, dict):
        return None
    try:
        url = normalize_url(data.get("url", ""))
        kind = data["kind"]
        suffix = data["suffix"]
        if kind not in ("image", "video", "audio", "subtitle") or suffix not in MIME_BY_EXTENSION:
            return None
        if kind == "subtitle" and (suffix not in {"vtt", "srt"} or data.get("tracks")):
            return None
        tracks = tuple(provider_track(track) for track in data.get("tracks", []))
        extract_audio = data.get("extract_audio") is True
        kinds = [track.kind for track in tracks]
        if extract_audio:
            if (kind != "audio" or kinds != ["video"]
                    or suffix != providers.extracted_audio_suffix(data.get("codec"))):
                return None
        elif tracks and kinds != [kind] and not (kind == "video" and kinds == ["video", "audio"]):
            return None
        return Media(
            url, kind, " ".join(str(data.get("label") or "").split())[:160],
            PageMedia.resolve(url, str(data.get("poster") or "")), suffix,
            platform=urlsplit(source).hostname,
            width=providers.dimension(data, "width"), height=providers.dimension(data, "height"),
            headers=tracks[0].headers if tracks else provider_headers(data.get("headers")),
            tracks=tracks, direct=data.get("muxed") is True, video_only=data.get("video_only") is True,
            source_page=providers.youtube_watch_url(source),
            bitrate=round(providers.number(data, "bitrate")), language=str(data.get("language") or "")[:40],
            codec=str(data.get("codec") or "")[:40], audio_channels=providers.dimension(data, "audio_channels"),
            drc=data.get("drc") is True, extract_audio=extract_audio, automatic=data.get("automatic") is True,
            translated=data.get("translated") is True, target_language=str(data.get("target_language") or "")[:40],
            original_automatic=data.get("original_automatic") is True,
        )
    except (AppError, KeyError, TypeError, AttributeError):
        return None


def provider_formats(data, source):
    item = provider_media(data, source)
    if item is None or item.kind not in {"video", "audio"}:
        return item
    variants = [item]
    for entry in data.get("variants", [])[:providers.MAX_FORMATS - 1]:
        option = provider_media(entry, source)
        if option and option.kind == item.kind:
            variants.append(option)
    if item.kind == "audio":
        return replace(item, variants=tuple(variants[1:]))
    known_heights = {option.height for option in variants}
    original = max((option for option in variants if option.tracks and not option.video_only),
                   key=lambda option: option.height, default=None)
    if original:
        for height in (1080, 720):
            if height < original.height and height not in known_heights:
                width = 2 * round(original.width * height / original.height / 2)
                variants.append(replace(original, width=width, height=height, suffix="mp4",
                                        direct=False, transcode=True))
    variants.sort(key=lambda option: (option.video_only, -option.height, option.transcode))
    caption_refs = data.get("subtitle_urls", [])
    subtitle_urls = tuple(dict.fromkeys(url for raw in caption_refs[:MAX_ITEMS] if isinstance(raw, str)
                          and (url := PageMedia.resolve(source, raw)))) if isinstance(caption_refs, list) else ()
    return replace(variants[0], variants=tuple(variants[1:]), subtitle_urls=subtitle_urls)


def refresh_selected_video(item, check_cancelled=None, *, allow_same_urls=False):
    # Signed CDN URLs can expire while the original watch page still offers this format.
    ids = tuple(track.format_id for track in item.tracks)
    info = providers.resolve(item.source_page, format_ids=ids if all(ids) else (), check_cancelled=check_cancelled)
    original_tracks = [(track.kind, track.suffix, track.format_id) for track in item.tracks]
    def signature(option):
        data = option.format_data()
        # The extractor can re-estimate average bitrate when renewing the same audio format ID.
        if ids and all(ids) and option.kind == "audio":
            data.pop("bitrate")
        return data

    original_format = signature(item)
    for raw in info.get("items", []):
        video = provider_formats(raw, item.source_page)
        if not video:
            continue
        for option in (video, *video.variants):
            tracks = [(track.kind, track.suffix, track.format_id) for track in option.tracks]
            if (signature(option) == original_format and tracks == original_tracks
                    and (allow_same_urls or option.tracks != item.tracks)):
                return option
    return None


def clip_source_url(url):
    watch = providers.youtube_watch_url(url)
    if watch:
        return watch
    parts = urlsplit(url)
    # Keep public media identifiers while omitting tracking and expiring credentials.
    ids = [(key, value) for key, value in parse_qsl(parts.query)
           if key.lower() in {"id", "v", "viewkey", "video_id", "videoid", "p", "bvid", "aid"}
           and re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", value)]
    return parts._replace(query=urlencode(ids), fragment="").geturl()


def inspect_source(index, url, fragment, *, check_cancelled=None):
    host = urlsplit(url).hostname
    report = {"index": index, "host": host, "count": 0, "issues": []}
    try:
        options = {"check_cancelled": check_cancelled} if check_cancelled else {}
        if check_cancelled:
            check_cancelled()
        inspected = {}
        target = f"{url}#{fragment}" if fragment else url
        if not extension(url):
            inspected = providers.resolve(target, **options)
        issues = inspected.get("issues", [])
        items = [item for raw in inspected.get("items", []) if (item := provider_formats(raw, url))]
        if items:
            title = host
            report["issues"] = [issue for issue in issues if issue.get("error") == "provider_dependency"]
        elif inspected.get("matched") and (
            providers.youtube_watch_url(url) or any(
                issue.get("error") not in {"source_no_formats", "provider_failed"} for issue in issues
            )
        ):
            title = host
            report["issues"] = issues
            if (post_id := instagram_photo_post(url)) and issues and all(
                issue.get("error") == "upstream_status" and issue.get("detail") == 401 for issue in issues
            ):
                preview = instagram_public_photo(url, post_id, check_cancelled)
                if preview:
                    items.append(preview)
        else:
            if check_cancelled:
                check_cancelled()
            final, title, items, may_embed = scan_page(url, **options)
            report["host"] = urlsplit(final).hostname
            if may_embed:
                target = f"{final}#{fragment}" if fragment else final
                if check_cancelled:
                    check_cancelled()
                generic = providers.resolve(target, generic=True, **options)
                items.extend(item for raw in generic.get("items", []) if (item := provider_formats(raw, final)))
                if not items:
                    generic_issues = generic.get("issues", [])
                    if not issues or any(issue.get("error") != "provider_failed" for issue in generic_issues):
                        issues = generic_issues or issues
            if not items:
                report["issues"] = issues
        if not items and not report["issues"]:
            report["issues"] = [{"error": "no_media"}]
        existing_images = {item.url for item in items if item.kind == "image"}
        for video in tuple(items):
            if video.kind == "video" and video.poster and video.poster not in existing_images:
                items.append(Media(video.poster, "image", video.label, suffix=extension(video.poster),
                                   platform=video.platform or host, headers=video.headers, purpose="cover"))
                existing_images.add(video.poster)
        origin = clip_source_url(url)
        items = [replace(item, origin_page=origin) if item.kind == "video" else item for item in items]
        report["count"] = len(items)
        return title or report["host"], items, report
    except AppError as error:
        report["issues"] = [error.payload()]
        return host, [], report


def collection_updates(urls, probe_client=None):
    """Yield completed source batches, including validation failures, in completion order."""
    pending = deque()
    completed = {}
    seen = set()
    for index, raw in enumerate(urls, start=1):
        try:
            url = normalize_url(raw)
            youtube = providers.youtube_watch_url(url)
            if youtube:
                url, fragment = youtube, ""
            else:
                fragment = quote(urlsplit(raw.strip()).fragment, safe="/%:@?!$&'()*+,;=-._~")
        except (AppError, ValueError, UnicodeError):
            completed[index] = ("", [], {"index": index, "host": "", "count": 0, "issues": [{"error": "invalid_url"}]})
            continue
        if (url, fragment) not in seen:
            seen.add((url, fragment))
            pending.append((index, url, fragment))

    count = len(pending) + len(completed)
    if completed or not pending:
        yield count, completed, None
    if not pending:
        return
    cancelled = threading.Event()

    def check_cancelled():
        if cancelled.is_set():
            raise CancelledError()

    def inspect(entry):
        try:
            check_cancelled()
            return (inspect_source(*entry, check_cancelled=check_cancelled) if probe_client
                    else inspect_source(*entry))
        finally:
            SOURCE_CAPACITY.release()

    jobs = {}
    try:
        while pending or jobs:
            if probe_client:
                probe_client()
            while pending and len(jobs) < 4 and SOURCE_CAPACITY.acquire(blocking=False):
                entry = pending.popleft()
                try:
                    jobs[SOURCE_WORKERS.submit(inspect, entry)] = entry
                except RuntimeError:
                    SOURCE_CAPACITY.release()
                    raise
            if not jobs:
                # Older disconnected scans may still have bounded socket reads in progress.
                time.sleep(COLLECTION_POLL)
                continue
            ready, _ = wait(jobs, timeout=COLLECTION_POLL, return_when=FIRST_COMPLETED)
            for job in ready:
                index, url, _ = jobs.pop(job)
                try:
                    completed[index] = job.result()
                except Exception as error:
                    issue = error.payload() if isinstance(error, AppError) else {"error": "provider_failed"}
                    host = urlsplit(url).hostname
                    completed[index] = (host, [], {"index": index, "host": host, "count": 0, "issues": [issue]})
                yield count, completed, index
    finally:
        # Never wait here for a blocked upstream. Queued sources are discarded; running
        # provider subprocesses see this flag and are terminated and reaped by resolve().
        cancelled.set()


def media_priority(item):
    if item.kind == "subtitle":
        if not item.automatic and not item.translated:
            return 1
        if item.translated and item.target_language.lower().split("-", 1)[0] not in {"zh", "en"}:
            return 4
        return 3
    return 2 if item.purpose == "cover" else 0


def ranked_collection(completed):
    best = {}
    owners = {}
    reports = []
    titles = []
    for index in sorted(completed):
        title, items, report = completed[index]
        reports.append(report)
        if items:
            titles.append(title)
        for item in items:
            key = (item.kind, item.url)
            previous = best.get(key)
            if previous is None:
                owners[key] = index
            if previous is None or (not item.purpose, item.height, item.width, bool(item.tracks)) > (
                    not previous.purpose, previous.height, previous.width, bool(previous.tracks)):
                best[key] = item
            if previous and item.kind == "video" and previous.subtitle_urls != item.subtitle_urls:
                urls = tuple(dict.fromkeys((*previous.subtitle_urls, *item.subtitle_urls)))
                best[key] = replace(best[key], subtitle_urls=urls)

    if len(best) <= MAX_ITEMS:
        ranked = sorted(best.values(), key=media_priority)
    else:
        tiers = [{} for _ in range(5)]
        for key, item in best.items():
            tiers[media_priority(item)].setdefault(owners[key], []).append(item)
        ranked = []
        for sources in tiers:
            for group in zip_longest(*sources.values()):
                ranked.extend(item for item in group if item is not None)
    return titles[0] if len(titles) == 1 else "", ranked, reports


def scan_collection(urls):
    for _, completed, _ in collection_updates(urls):
        pass
    return ranked_collection(completed)


def filename(url, suffix, kind):
    leaf = unquote(PurePosixPath(urlsplit(url).path).name)
    raw_suffix = extension(url)
    if raw_suffix:
        leaf = leaf[:-(len(raw_suffix) + 1)]
    return clean_filename(leaf, suffix, kind)


def clean_filename(leaf, suffix, kind):
    leaf = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', "_", leaf).strip(" .")
    leaf = leaf[:60].strip(" .") or kind
    if re.fullmatch(r"(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])", leaf.split(".")[0], re.I):
        leaf = "_" + leaf
    return f"{leaf}.{suffix}" if suffix else leaf


def disposition(name):
    fallback = re.sub(r'[^A-Za-z0-9._ -]', "_", name).strip(" .") or "media"
    return f'attachment; filename="{fallback}"; filename*=UTF-8\'\'{quote(name, safe="")}'


class Scans:
    def __init__(self):
        self.entries = OrderedDict()
        self.pinned = set()
        self.lock = threading.Lock()

    def put(self, items, *, active=False):
        key = secrets.token_urlsafe(16)
        with self.lock:
            self.entries[key] = (time.monotonic() + 45 * 60, tuple(items))
            if active:
                self.pinned.add(key)
            if len(self.entries) > 48:
                oldest = next(entry for entry in self.entries if entry not in self.pinned)
                del self.entries[oldest]
        return key

    def extend(self, key, new_items):
        with self.lock:
            expires, items = self.entries[key]
            self.entries[key] = (max(expires, time.monotonic() + 45 * 60), items + tuple(new_items))
            self.entries.move_to_end(key)

    def finish(self, key):
        with self.lock:
            self.pinned.discard(key)

    def update_subtitles(self, key, ranked):
        """Merge associations learned in later sources without changing published IDs or formats."""
        by_video = {item.url: item.subtitle_urls for item in ranked if item.kind == "video" and item.subtitle_urls}
        with self.lock:
            expires, items = self.entries[key]
            items = tuple(replace(item, subtitle_urls=by_video[item.url]) if item.kind == "video"
                          and item.url in by_video and item.subtitle_urls != by_video[item.url] else item for item in items)
            self.entries[key] = (expires, items)
            return items

    def get(self, key, *, hold_seconds=0):
        with self.lock:
            expires, items = self.entries.get(key, (0, None))
            if time.monotonic() >= expires:
                self.entries.pop(key, None)
                raise AppError("expired_scan", 404)
            if hold_seconds:
                self.entries[key] = (max(expires, time.monotonic() + hold_seconds), items)
                self.entries.move_to_end(key)
            return items


TRANSFER_PATH = re.compile(r"/api/transfer/([a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})")


class Transfer:
    def __init__(self):
        self.cancelled = threading.Event()
        self.lock = threading.Lock()
        self.stage = "preparing"
        self.bytes = 0
        self.segments_done = 0
        self.segments_total = 0
        self.rate_waits = {}
        self.rate_cutoff = None
        self.caption_translation = ""

    def check(self):
        if self.cancelled.is_set():
            raise AppError("download_cancelled", 409)

    def advance(self, count):
        self.check()
        if count:
            with self.lock:
                self.bytes += count

    def set_stage(self, stage):
        self.check()
        with self.lock:
            self.stage = stage

    def refresh_source(self, stage="refreshing"):
        self.check()
        with self.lock:
            self.stage = stage
            self.bytes = self.segments_done = self.segments_total = 0

    def snapshot(self):
        with self.lock:
            result = {"stage": self.stage, "bytes": self.bytes,
                      "segmentsDone": self.segments_done, "segmentsTotal": self.segments_total}
            if self.caption_translation:
                result["captionTranslation"] = self.caption_translation
            if self.rate_waits:
                until, stage = max(self.rate_waits.values(), key=lambda wait: wait[0])
                result.update(stage="rateLimited", retryAfter=max(0, ceil(until - time.monotonic())))
                if stage:
                    result["sourceStage"] = stage
            return result

    def mark_translated_caption(self, target):
        with self.lock:
            self.caption_translation = target

    def wait_rate_limit(self, error, deadline, check_active):
        now = time.monotonic()
        until = now + error.retry_after
        marker = object()
        with self.lock:
            if self.rate_cutoff is None:
                self.rate_cutoff = now + MAX_RATE_LIMIT_WAIT
            if until > min(deadline, self.rate_cutoff):
                raise error
            self.rate_waits[marker] = (until, error.source_stage)
        try:
            while (remaining := until - time.monotonic()) > 0:
                check_active()
                self.cancelled.wait(min(0.25, remaining))
            check_active()
        finally:
            with self.lock:
                del self.rate_waits[marker]

    def segments(self, *, total=0, done=0):
        with self.lock:
            self.segments_total += total
            self.segments_done += done


class Transfers:
    def __init__(self):
        self.active = {}
        self.lock = threading.Lock()

    @contextmanager
    def track(self, key):
        transfer = Transfer()
        with self.lock:
            if key in self.active:
                raise AppError("invalid_selection")
            self.active[key] = transfer
        try:
            yield transfer
        finally:
            with self.lock:
                del self.active[key]

    def get(self, key):
        with self.lock:
            transfer = self.active.get(key)
        if transfer is None:
            raise AppError("not_found", 404)
        return transfer


class PreparedTransfer(Transfer):
    def __init__(self):
        super().__init__()
        self.next_space_check = 0
        self.retain_partial = False
        self.checkpoint = None

    def checkpoint_for(self, url, headers):
        if self.checkpoint and not self.checkpoint.matches(url, headers):
            self.discard_checkpoint()
        if self.checkpoint is None:
            self.checkpoint = DownloadCheckpoint()
        with self.lock:
            self.bytes = self.checkpoint.offset
        return self.checkpoint

    def discard_checkpoint(self):
        if self.checkpoint:
            self.checkpoint.close()
            self.checkpoint = None

    def check(self):
        super().check()
        now = time.monotonic()
        if now >= self.next_space_check:
            if shutil.disk_usage(gettempdir()).free < 128 * MIB:
                raise AppError("disk_full", 507)
            self.next_space_check = now + 1


class DownloadCheckpoint:
    """Keep an unfinished direct file and its source validator between attempts."""
    def __init__(self):
        self.storage = ExitStack()
        try:
            directory = self.storage.enter_context(TemporaryDirectory(prefix="page-media-partial-"))
            self.file = self.storage.enter_context((Path(directory) / "source").open("w+b"))
        except BaseException:
            self.storage.close()
            raise
        self.reader = None

    @property
    def offset(self):
        if self.reader is None or self.reader.length is None or self.reader.validator is None:
            return 0
        return self.reader.offset if self.reader.offset == self.file.tell() else 0

    def matches(self, url, headers):
        return bool(self.offset and self.reader.url == url and self.reader.request_headers == dict(headers))

    def close(self):
        self.storage.close()


@dataclass
class DownloadTicket:
    job: "PreparedFile"
    last_use: float
    retained: bool = False
    readers: int = 0
    served: bool = False


class PreparedFile:
    def __init__(self, item, selection):
        self.item = item
        self.selection = selection
        self.tickets = {}
        self.transfer = PreparedTransfer()
        self.state = "queued"
        self.error = None
        self.context = None
        self.media = None
        self.etag = None
        self.last_use = time.monotonic()
        self.readers = 0
        self.file_lock = threading.Lock()

    def can_evict(self):
        return self.media is not None and not self.readers and all(ticket.served for ticket in self.tickets.values())

    def read_at(self, offset, size):
        # Parallel and resumed requests must not share a file cursor.
        with self.file_lock:
            source = self.media[3]
            source.seek(offset)
            return source.read(size)


class PreparedDownloads:
    max_active = 3
    max_entries = MAX_BATCH * 2
    ready_ttl = 10 * 60
    polling_ttl = 3 * 60
    task_ttl = 2 * 60 * 60

    def __init__(self):
        self.entries = {}
        self.jobs = []
        self.closed = False
        self.next_space_check = 0
        self.lock = threading.Lock()

    def _discard(self, job):
        for key in job.tickets:
            self.entries.pop(key, None)
        job.tickets.clear()
        if job.state == "working" or job.readers:
            job.transfer.cancelled.set()
            return
        if job in self.jobs:
            self.jobs.remove(job)
        if job.context is not None:
            job.context.close()
            job.context = job.media = None
        job.transfer.discard_checkpoint()

    def _release(self, key):
        ticket = self.entries.pop(key, None)
        if not ticket:
            return
        job = ticket.job
        del job.tickets[key]
        if not job.tickets and (job.state != "ready" or self.closed):
            self._discard(job)

    def _sweep(self):
        now = time.monotonic()
        for key, ticket in list(self.entries.items()):
            pending = ticket.job.state in ("working", "queued")
            if ticket.retained:
                ttl = MEDIA_TIME_LIMIT + self.task_ttl if pending else self.task_ttl
            else:
                ttl = self.polling_ttl if pending else self.ready_ttl
            if not ticket.readers and now - ticket.last_use >= ttl:
                self._release(key)
        for job in list(self.jobs):
            if not job.tickets and job.can_evict() and now - job.last_use >= self.ready_ttl:
                self._discard(job)

    def _schedule(self):
        if self.closed:
            return
        now = time.monotonic()
        if now >= self.next_space_check and any(job.state in ("working", "queued") for job in self.jobs):
            cached = sorted((job for job in self.jobs if job.can_evict()
                             or job.state == "failed" and job.transfer.checkpoint),
                            key=lambda job: (bool(job.tickets), job.last_use))
            if cached:
                self.next_space_check = now + 1
                for old in cached:
                    try:
                        free = shutil.disk_usage(gettempdir()).free
                    except OSError:
                        break
                    if free >= 512 * MIB:
                        break
                    if old.can_evict():
                        self._discard(old)
                    else:
                        old.transfer.discard_checkpoint()
        active = sum(job.state == "working" for job in self.jobs)
        # Reserve a full file limit for each active job, including interrupted workers
        # that have not finished releasing their temporary files.
        reserved = active * FILE_LIMIT + sum(job.media[2] for job in self.jobs if job.media)
        reserved += sum(job.transfer.checkpoint.offset for job in self.jobs
                        if job.state in ("failed", "queued") and job.transfer.checkpoint)
        for job in list(self.jobs):
            if active == self.max_active:
                break
            if job.state != "queued":
                continue
            needed = FILE_LIMIT - (job.transfer.checkpoint.offset if job.transfer.checkpoint else 0)
            if reserved + needed > (self.max_active + 1) * FILE_LIMIT:
                for old in sorted(self.jobs, key=lambda entry: entry.last_use):
                    if old.can_evict():
                        reserved -= old.media[2]
                        self._discard(old)
                    elif old.state == "failed" and old.transfer.checkpoint:
                        reserved -= old.transfer.checkpoint.offset
                        old.transfer.discard_checkpoint()
                    if reserved + needed <= (self.max_active + 1) * FILE_LIMIT:
                        break
                else:
                    break
            job.state = "working"
            active += 1
            reserved += needed
            threading.Thread(target=self._prepare, args=(job,), daemon=True).start()

    def _prepare(self, job):
        context = ExitStack()
        failure = None
        try:
            job.transfer.check()
            resuming = bool(job.transfer.checkpoint and job.transfer.checkpoint.offset)
            try:
                media = context.enter_context(media_file(job.item, FILE_LIMIT, transfer=job.transfer))
            except AppError as error:
                changed = error.code == "source_changed"
                refreshable = changed and bool(job.item.tracks) and all(track.format_id for track in job.item.tracks)
                expired = (error.code == "upstream_status" and error.detail in (403, 410)
                           and error.origin_host.endswith(".googlevideo.com") and not job.transfer.snapshot()["segmentsDone"])
                # A changed representation must be read from byte zero.
                if job.item.source_page and (refreshable or expired):
                    job.transfer.discard_checkpoint()
                    job.transfer.refresh_source("restarting" if changed else "refreshing")
                    fresh = refresh_selected_video(job.item, job.transfer.check, allow_same_urls=changed)
                elif changed and resuming:
                    job.transfer.discard_checkpoint()
                    job.transfer.refresh_source("restarting")
                    fresh = job.item
                else:
                    raise
                job.transfer.check()
                if fresh is None:
                    raise
                job.item = replace(fresh, embedded_subtitle=job.item.embedded_subtitle, origin_page=job.item.origin_page)
                media = context.enter_context(media_file(job.item, FILE_LIMIT, transfer=job.transfer))
            job.transfer.check()
            with self.lock:
                job.media = media
                job.context = context.pop_all()
                job.etag = '"' + secrets.token_urlsafe(16) + '"'
                job.state = "ready"
        except Exception as error:
            if not isinstance(error, AppError):
                no_space = isinstance(error, OSError) and (error.errno == 28 or getattr(error, "winerror", None) in (39, 112))
                error = AppError("disk_full", 507) if no_space else AppError("upstream_failed", 502)
            failure = error
        finally:
            context.close()
            with self.lock:
                if failure:
                    if not (job.transfer.checkpoint and job.transfer.checkpoint.offset
                            and (transient_error(failure) or is_rate_limited(failure))):
                        job.transfer.discard_checkpoint()
                    job.state = "failed"
                    job.error = (failure.code, failure.status, failure.detail, failure.retry_after, failure.source_stage)
                job.last_use = time.monotonic()
                if self.closed or job.transfer.cancelled.is_set() or job.error and not job.tickets:
                    self._discard(job)
                self._schedule()

    def _existing(self, key, selection):
        ticket = self.entries.get(key)
        if ticket:
            if not ticket.retained or ticket.job.selection != selection:
                raise AppError("invalid_selection")
            ticket.last_use = ticket.job.last_use = time.monotonic()
            return key
        return None

    def existing(self, key, selection):
        with self.lock:
            self._sweep()
            return self._existing(key, selection)

    def start(self, item, selection, key=None):
        with self.lock:
            if self.closed:
                raise AppError("download_busy", 503)
            self._sweep()
            if key and self._existing(key, selection):
                return key
            if len(self.entries) >= self.max_entries * 4:
                old = min((key for key, ticket in self.entries.items() if ticket.served and not ticket.readers),
                          key=lambda key: self.entries[key].last_use, default=None)
                if old is None:
                    raise AppError("download_busy", 503)
                self._release(old)
            job = next((job for job in self.jobs if job.selection == selection and job.state != "failed"
                        and not job.transfer.cancelled.is_set()), None)
            if job is None:
                if len(self.jobs) >= self.max_entries:
                    old = min((job for job in self.jobs if job.can_evict() or job.state == "failed"),
                              key=lambda job: job.last_use, default=None)
                    if old is None:
                        raise AppError("download_busy", 503)
                    self._discard(old)
                job = PreparedFile(item, selection)
                self.jobs.append(job)
            retained = key is not None
            job.transfer.retain_partial |= retained
            key = key or secrets.token_urlsafe(16)
            job.last_use = time.monotonic()
            job.tickets[key] = self.entries[key] = DownloadTicket(job, job.last_use, retained)
            self._schedule()
            return key

    def retry(self, key):
        with self.lock:
            ticket = self._get(key)
            if not ticket.retained:
                raise AppError("invalid_selection")
            job = ticket.job
            if job.state == "failed":
                transfer = PreparedTransfer()
                transfer.retain_partial = True
                transfer.checkpoint = job.transfer.checkpoint
                if transfer.checkpoint:
                    transfer.bytes = transfer.checkpoint.offset
                job.transfer = transfer
                job.error = None
                job.state = "queued"
                self._schedule()

    def _get(self, key):
        ticket = self.entries.get(key)
        if ticket is None:
            raise AppError("download_expired", 404)
        ticket.last_use = ticket.job.last_use = time.monotonic()
        return ticket

    def status(self, key):
        with self.lock:
            job = self._get(key).job
            if job.error:
                raise AppError(*job.error)
            result = {**job.transfer.snapshot(), "state": job.state}
            if job.media:
                name, _, size, _ = job.media
                result.update(name=name, size=size, url=f"/api/download/{key}/{quote(name, safe='')}")
            return result

    @contextmanager
    def read(self, key, name):
        with self.lock:
            ticket = self._get(key)
            job = ticket.job
            if not job.media or job.media[0] != name:
                raise AppError("download_expired", 404)
            ticket.readers += 1
            job.readers += 1
        try:
            yield job
        finally:
            with self.lock:
                ticket.readers -= 1
                job.readers -= 1
                ticket.last_use = job.last_use = time.monotonic()
                if self.closed:
                    self._discard(job)
                self._schedule()

    def served(self, key):
        with self.lock:
            if ticket := self.entries.get(key):
                ticket.served = True

    def release(self, key):
        with self.lock:
            self._release(key)
            self._schedule()

    def maintain(self):
        with self.lock:
            self._sweep()
            self._schedule()

    def close(self):
        with self.lock:
            self.closed = True
            for job in list(self.jobs):
                self._discard(job)


@dataclass(frozen=True)
class HlsPlaylist:
    segments: tuple
    init: bool
    timeline: tuple


def hls_timeline_tag(line):
    if line.startswith("#EXT-X-MAP:"):
        return "#EXT-X-MAP"
    if line.startswith("#EXTINF:"):
        duration = line[8:].partition(",")[0].strip()
        if re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,18})?", duration):
            seconds, _, fraction = duration.partition(".")
            fraction = fraction.rstrip("0")
            return "#EXTINF:" + (seconds.lstrip("0") or "0") + ("." + fraction if fraction else "")
    return line


def load_hls_playlist(url, headers, depth=0, progress=None, *, transfer=None, source_stage=None):
    with fetch_media(url, headers, time.monotonic() + 90, progress,
                     transfer=transfer, source_stage=source_stage) as (origin, response):
        data = io.BytesIO()
        copy_bounded(response, data, MIB // 2, progress=(lambda _: progress(0)) if progress else None)
    lines = [line.strip() for line in data.getvalue().decode("utf-8-sig", "replace").splitlines()
             if line.strip()]
    if not lines or lines[0] != "#EXTM3U":
        raise AppError("stream_unsupported", 422)
    for line in lines:
        if line.startswith(("#EXT-X-KEY:", "#EXT-X-SESSION-KEY:")):
            if line == "#EXT-X-KEY:METHOD=NONE":
                continue
            method = re.search(r"(?:^|,)METHOD=([A-Z0-9-]+)(?:,|$)", line.partition(":")[2])
            if method and method[1] != "NONE":
                raise AppError("stream_encrypted", 422)
            raise AppError("stream_unsupported", 422)
        if line.startswith(("#EXT-X-BYTERANGE:", "#EXT-X-GAP")):
            raise AppError("stream_unsupported", 422)
    variants = []
    for tag, address in zip(lines, lines[1:]):
        if tag.startswith("#EXT-X-STREAM-INF:") and not address.startswith("#") and ",AUDIO=" not in tag:
            height = re.search(r"\bRESOLUTION=\d+x(\d{1,5})", tag)
            rate = re.search(r"\bBANDWIDTH=(\d{1,12})", tag)
            variants.append((int(height[1]) if height else 0, int(rate[1]) if rate else 0, address))
    if variants and depth < 2:
        _, _, address = max(variants)
        return load_hls_playlist(urljoin(origin, address), headers, depth + 1, progress,
                                 transfer=transfer, source_stage=source_stage)
    if "#EXT-X-ENDLIST" not in lines:
        raise AppError("stream_unsupported", 422)
    segments = [line for line in lines[1:] if not line.startswith("#")]
    durations = sum(line.startswith("#EXTINF:") for line in lines)
    if not segments or len(segments) != durations or len(segments) > providers.MAX_SEGMENTS:
        raise AppError("stream_unsupported", 422)
    maps = [line for line in lines if line.startswith("#EXT-X-MAP:")]
    if maps:
        initialization = re.fullmatch(r'#EXT-X-MAP:URI="([^"]+)"', maps[0])
        if not initialization or len(maps) != 1:
            raise AppError("stream_unsupported", 422)
        segments.insert(0, initialization[1])
    timeline = tuple(hls_timeline_tag(line) for line in lines if line.startswith("#EXT"))
    return HlsPlaylist(tuple(urljoin(origin, segment) for segment in segments), bool(maps), timeline)


def hls_playlist(url, headers, depth=0, progress=None):
    playlist = load_hls_playlist(url, headers, depth, progress)
    return playlist.segments, playlist.init


def youtube_piece_key(url):
    parts = urlsplit(url)
    if (parts.scheme != "https" or not (parts.hostname or "").endswith(".googlevideo.com")
            or not parts.path.startswith("/videoplayback/")):
        return None
    tokens = parts.path.removeprefix("/videoplayback/").split("/")
    fields = dict(zip(tokens[::2], tokens[1::2]))
    required = ("id", "itag", "source", "sgovp", "govp", "gosq")
    if any(not fields.get(name) for name in required) or not fields["gosq"].isdigit():
        return None
    query = parse_qs(parts.query, keep_blank_values=True)
    return (tuple(fields[name] for name in required), fields.get("lmt"), fields.get("file"),
            tuple(query.get("is", ())), tuple(query.get("file", ())))


class RenewableHls:
    def __init__(self, playlist, track, item):
        self.original = playlist
        self.track_index = item.tracks.index(track)
        self.item = item
        self.current = (playlist.segments, track.headers)
        self.lock = threading.Lock()
        self.refreshes = 0

    def renew(self, previous, index, error, progress, transfer):
        if not (error.code in {"source_timeout", "upstream_failed"} or error.code == "upstream_status" and error.detail in (403, 410)
                and error.origin_host.endswith(".googlevideo.com")):
            raise error
        if not youtube_piece_key(previous[0][index]):
            raise error
        while not self.lock.acquire(timeout=0.25):
            progress(0)
        try:
            progress(0)
            if previous is not self.current:
                return self.current
            if self.refreshes >= 2:
                raise error
            self.refreshes += 1
            if transfer:
                transfer.set_stage("refreshing")
            fresh = refresh_selected_video(self.item, check_cancelled=lambda: progress(0))
            progress(0)
            if fresh is None or self.track_index >= len(fresh.tracks):
                raise error
            track = fresh.tracks[self.track_index]
            if track.mode != "hls" or track.format_id != self.item.tracks[self.track_index].format_id:
                raise AppError("source_changed", 409, "hls_format")
            playlist = load_hls_playlist(track.url, track.headers, progress=progress,
                                         transfer=transfer, source_stage=track.kind)
            original = self.original
            if (playlist.timeline != original.timeline or playlist.init != original.init
                    or len(playlist.segments) != len(original.segments)):
                raise AppError("source_changed", 409, "hls_timeline")
            for old_url, new_url in zip(original.segments, playlist.segments):
                identity = youtube_piece_key(old_url)
                if not identity or identity != youtube_piece_key(new_url):
                    raise AppError("source_changed", 409, "hls_piece")
            self.current = (playlist.segments, track.headers)
            if transfer:
                transfer.set_stage("downloading")
            return self.current
        finally:
            self.lock.release()


def track_mime(final, response, track):
    mime = media_mime(final, response, track.suffix, track.kind)
    if track.kind == "audio":
        mime = {"video/webm": "audio/webm", "video/mp4": "audio/mp4", "application/mp4": "audio/mp4"}.get(mime, mime)
    if not mime or MEDIA_TYPES[mime][0] != track.kind:
        raise unexpected_media(response, track.kind)
    return mime


def copy_segments(segments, headers, output, limit, deadline, progress, transfer, renewable=None, *, source_stage=None):
    if not segments:
        raise AppError("stream_unsupported", 422)
    if transfer:
        transfer.segments(total=len(segments))
    received = 0
    lock = threading.Lock()
    stopped = threading.Event()

    def record(count):
        nonlocal received
        if stopped.is_set():
            raise AppError("download_cancelled", 409)
        if count:
            with lock:
                received += count
                if received > limit:
                    raise AppError("too_large", 413, limit // MIB)
        if progress:
            progress(count)

    def download(index, buffer):
        current = renewable.current if renewable else (segments, headers)
        while True:
            try:
                retries = 1 if renewable and renewable.refreshes < 2 else 4
                with fetch_media(current[0][index], current[1], deadline, record, read_retries=retries,
                                 transfer=transfer, source_stage=source_stage) as (_, response):
                    mime = content_type(response)
                    if (mime and not mime.startswith(("video/", "audio/"))
                            and mime not in {"application/mp4", "application/octet-stream", "binary/octet-stream"}):
                        raise AppError("stream_unsupported", 422)
                    offset = buffer.tell()
                    if offset:
                        # A new signed URL can represent this piece only if its
                        # entire already-received prefix agrees byte for byte.
                        buffer.seek(0)
                        try:
                            while buffer.tell() < offset:
                                record(0)
                                prefix = response.read1(min(256 * 1024, offset - buffer.tell()))
                                if not prefix:
                                    raise AppError("upstream_failed", 502)
                                if buffer.read(len(prefix)) != prefix:
                                    raise AppError("source_changed", 409, "prefix")
                        finally:
                            buffer.seek(offset)
                    size = copy_bounded(response, buffer, limit, deadline, record, offset=offset)
                break
            except AppError as error:
                if not renewable or time.monotonic() >= deadline:
                    raise
                current = renewable.renew(current, index, error, record, transfer)
        if not size:
            raise AppError("stream_unsupported", 422)
        if transfer:
            transfer.segments(done=1)
        return size

    count = min(4, len(segments))
    remaining = iter(range(len(segments)))
    size = 0
    with ExitStack() as resources:
        buffers = [resources.enter_context(SpooledTemporaryFile(max_size=MIB))
                   for _ in range(min(len(segments), 2 * count))]
        workers = resources.enter_context(ThreadPoolExecutor(max_workers=count))
        pending = deque((buffer, workers.submit(download, next(remaining), buffer)) for buffer in buffers)
        try:
            while pending:
                buffer, task = pending.popleft()
                size += task.result()
                record(0)
                buffer.seek(0)
                shutil.copyfileobj(buffer, output)
                index = next(remaining, None)
                if index is not None:
                    buffer.seek(0)
                    buffer.truncate()
                    pending.append((buffer, workers.submit(download, index, buffer)))
        finally:
            stopped.set()
    return size


def copy_track(track, file, limit, deadline, progress=None, transfer=None, item=None):
    if track.mode == "file":
        with fetch_media(track.url, track.headers, deadline, progress, direct_track=True,
                         transfer=transfer, source_stage=track.kind) as (final, response):
            mime = track_mime(final, response, track)
            size = copy_bounded(response, file, limit, deadline, progress)
        if not size:
            raise AppError("empty_media", 422)
        return track.suffix if track.suffix != "jpeg" else "jpg", mime, size

    renewable = None
    segments, init = track.fragments, False
    if track.mode == "hls":
        playlist = load_hls_playlist(track.url, track.headers, progress=progress,
                                     transfer=transfer, source_stage=track.kind)
        segments, init = playlist.segments, playlist.init
        if item and item.source_page and track.format_id and youtube_piece_key(segments[0]):
            renewable = RenewableHls(playlist, track, item)
    size = copy_segments(segments, track.headers, file, limit, deadline, progress, transfer, renewable,
                         source_stage=track.kind)
    file.seek(0)
    signature = file.read(8)
    file.seek(0)
    suffix = track.suffix
    if track.mode == "hls":
        if init and signature[4:] in (b"ftyp", b"moov"):
            suffix = "m4a" if track.kind == "audio" else "mp4"
        elif signature.startswith(b"G"):
            suffix = "ts"
        elif track.kind == "audio" and signature.startswith((b"ID3", b"\xff")):
            suffix = "aac"
        else:
            raise AppError("stream_unsupported", 422)
    elif not size:
        raise AppError("stream_unsupported", 422)
    mime = "audio/webm" if suffix == "webm" and track.kind == "audio" else MIME_BY_EXTENSION[suffix]
    return suffix, mime, size


DEMUXERS = {"mp4": "mov", "m4v": "mov", "mov": "mov", "m4a": "mov", "mkv": "matroska",
            "webm": "matroska", "aac": "aac", "ts": "mpegts", "mp3": "mp3", "flac": "flac",
            "ogg": "ogg", "opus": "ogg", "wav": "wav", "mpeg": "mpeg", "ogv": "ogg",
            "flv": "flv", "avi": "avi"}
SUBTITLE_DEMUXERS = {"text/vtt": "webvtt", "application/x-subrip": "srt"}
SUBTITLE_CODECS = {"mp4": "mov_text", "mkv": "srt", "webm": "webvtt"}
SUBTITLE_CUE = re.compile(rb"(?m)^[ \t]*(?:\d{1,7}:)?\d{1,2}:\d{2}[.,]\d{1,3}[ \t]*-->[ \t]*"
                          rb"(?:\d{1,7}:)?\d{1,2}:\d{2}[.,]\d{1,3}")
LOCAL_SUBTITLE_TIME = rb"\d{2,7}:[0-5]\d:[0-5]\d\.\d{3}"
LOCAL_SUBTITLE_TIMING = re.compile(rb"(" + LOCAL_SUBTITLE_TIME + rb") --> (" + LOCAL_SUBTITLE_TIME + rb")")


def local_subtitle(value):
    if not isinstance(value, str):
        raise AppError("captionInvalid")
    if len(value) > LOCAL_CAPTION_LIMIT:
        raise AppError("captionTooLarge", 413)
    try:
        data = value.encode("utf-8")
    except UnicodeError:
        raise AppError("captionInvalid") from None
    if len(data) > LOCAL_CAPTION_LIMIT:
        raise AppError("captionTooLarge", 413)
    header = b"WEBVTT\n\n"
    if not data.startswith(header) or re.search(rb"[\x00-\x08\x0b-\x1f\x7f]", data):
        raise AppError("captionInvalid")
    # Accept only the plain-text cues serialized by the browser, with no WebVTT metadata blocks.
    cues = data[len(header):].rstrip(b"\n").split(b"\n\n", 20000)
    if len(cues) > 20000:
        raise AppError("captionTooLarge", 413)
    for cue in cues:
        timing, _, text = cue.partition(b"\n")
        match = LOCAL_SUBTITLE_TIMING.fullmatch(timing)
        if not match or not text.strip() or b"<" in text or b">" in text:
            raise AppError("captionInvalid")
        start, end = (tuple(map(int, re.split(rb"[:.]", stamp))) for stamp in match.groups())
        if start >= end:
            raise AppError("captionInvalid")
    return LocalSubtitle(data)


def ffmpeg_executable():
    installed = shutil.which("ffmpeg")
    if installed:
        return installed
    try:
        from imageio_ffmpeg import get_ffmpeg_exe

        return get_ffmpeg_exe()
    except (ImportError, RuntimeError):
        return None


def download_tracks(tracks, paths, limit, deadline, transfer, item=None):
    received = 0
    lock = threading.Lock()
    stopped = threading.Event()

    def progress(count):
        nonlocal received
        if stopped.is_set():
            raise AppError("download_cancelled", 409)
        if transfer:
            transfer.check()
        if count:
            with lock:
                received += count
                if received > limit:
                    raise AppError("too_large", 413, limit // MIB)
                if transfer:
                    transfer.advance(count)

    def download(track, path):
        progress(0)
        with path.open("w+b") as file:
            return copy_track(track, file, limit, deadline, progress, transfer, item)[0]

    if len(tracks) == 1:
        return [download(tracks[0], paths[0])]
    with ThreadPoolExecutor(max_workers=2) as workers:
        downloads = [workers.submit(download, track, path) for track, path in zip(tracks, paths)]
        try:
            for task in as_completed(downloads):
                task.result()
        finally:
            stopped.set()
        return [task.result() for task in downloads]


def run_media_process(command, timeout, transfer):
    options = {"creationflags": subprocess.CREATE_NO_WINDOW} if hasattr(subprocess, "CREATE_NO_WINDOW") else {}
    options.update(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if transfer is None:
        subprocess.run(command, timeout=timeout, check=True, **options)
        return
    deadline = time.monotonic() + timeout
    with subprocess.Popen(command, **options) as process:
        try:
            while True:
                transfer.check()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(command, timeout)
                try:
                    code = process.wait(timeout=min(0.25, remaining))
                except subprocess.TimeoutExpired:
                    continue
                if code:
                    raise subprocess.CalledProcessError(code, command)
                return
        finally:
            if process.poll() is None:
                process.kill()


def mux_subtitle_source(subtitle, path, limit, transfer):
    if isinstance(subtitle, LocalSubtitle):
        size = len(subtitle.content)
        if size > limit:
            raise AppError("too_large", 413, limit // MIB)
        path.write_bytes(subtitle.content)
        return "webvtt", size
    # Reject an empty or mistyped subtitle before spending time on the video.
    with media_file(subtitle, limit, transfer=transfer) as (_, mime, size, stream):
        demuxer = SUBTITLE_DEMUXERS.get(mime)
        content = stream.read()
        if not demuxer or not SUBTITLE_CUE.search(content.replace(b"\r", b"\n")):
            raise AppError("subtitle_merge_failed", 422)
        if not subtitle.translated and len(content) <= caption_translation.CAPTION_LIMIT and youtube_caption_track(subtitle.url):
            CAPTION_CACHE.put(subtitle, content)
        path.write_bytes(content)
    return demuxer, size


@contextmanager
def processed_media(item, limit, transfer=None):
    executable = ffmpeg_executable()
    if not executable:
        raise AppError("ffmpeg_required", 422)
    if transfer:
        transfer.set_stage("downloading")
    deadline = time.monotonic() + MEDIA_TIME_LIMIT
    with TemporaryDirectory(prefix="page-media-") as folder, ExitStack() as inputs:
        root = Path(folder)
        command = [executable, "-nostdin", "-v", "error"]
        subtitle = item.embedded_subtitle
        suffix = item.subtitle_format() if subtitle else item.suffix
        source_limit = limit
        if subtitle:
            caption_path = root / "subtitle"
            caption_transfer = transfer or Transfer()
            caption_transfer.mark_translated_caption("")
            caption_demuxer, caption_size = mux_subtitle_source(subtitle, caption_path, limit, caption_transfer)
            translated_to = caption_transfer.caption_translation
            source_limit -= caption_size
            if source_limit <= 0:
                raise AppError("too_large", 413, limit // MIB)
        paths = [root / f"track-{index}" for index in range(len(item.tracks))]
        if paths:
            source_paths = paths
            suffixes = download_tracks(item.tracks, paths, source_limit, deadline, transfer, item)
        else:
            # Reuse the direct file loader so attachment types and byte limits are still verified.
            source_item = replace(item, embedded_subtitle=None)
            name, _, _, file = inputs.enter_context(
                open_media_file(source_item, source_limit, False, transfer, False, named=True)
            )
            source_paths = [Path(file.name)]
            suffixes = [extension(name)]
        for path, source_suffix in zip(source_paths, suffixes):
            if source_suffix not in DEMUXERS:
                raise AppError("unsupported_media", 422)
            command.extend(["-threads", "2", "-f", DEMUXERS[source_suffix],
                            "-protocol_whitelist", "file,pipe", "-i", str(path)])
        if subtitle:
            command.extend(["-f", caption_demuxer, "-protocol_whitelist", "file,pipe", "-i", str(caption_path)])
        output = root / f"media.{suffix}"
        if item.extract_audio:
            command.extend(["-map", "0:a:0", "-vn", "-map_chapters", "-1"])
            stage, failure = "extractingAudio", "audio_extract_failed"
        else:
            # Split tracks have one chosen audio input. A direct video can already contain several.
            audio_stream = "1:a:0" if len(item.tracks) > 1 else "0:a?" if subtitle else "0:a:0?"
            command.extend(["-map", "0:v:0", "-map", audio_stream])
            stage, failure = ("transcoding", "transcode_failed") if item.transcode else ("merging", "merge_failed")
        if subtitle:
            command.extend(["-map", f"{len(source_paths)}:s:0"])
            stage, failure = "embeddingSubtitles", "subtitle_merge_failed"
        if item.transcode:
            command.extend(["-filter_threads", "1", "-vf", f"scale=-2:{item.height}",
                            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-threads:v", "2",
                            "-preset", "veryfast", "-crf", "20", "-c:a", "aac"])
        else:
            command.extend(["-c", "copy"])
        if subtitle:
            language = subtitle.language if re.fullmatch(r"[A-Za-z0-9-]{1,40}", subtitle.language) else ""
            command.extend(["-c:s", SUBTITLE_CODECS[suffix], "-disposition:s:0", "default"])
            if translated_to:
                language = translated_to
                title = translated_to + " (local machine translation)"
                command.extend(["-metadata:s:s:0", "language=" + {"zh-Hans": "zho", "nl": "nld"}[translated_to],
                                "-metadata:s:s:0", "handler_name=" + title, "-metadata:s:s:0", "title=" + title])
            elif language:
                command.extend(["-metadata:s:s:0", "language=" + language,
                                "-metadata:s:s:0", "handler_name=" + language])
        command.extend(["-fs", str(limit + 1), str(output)])
        if transfer:
            transfer.set_stage(stage)
        try:
            run_media_process(command, 900 if item.transcode else 180, transfer)
            size = output.stat().st_size
        except (OSError, subprocess.SubprocessError) as error:
            if (isinstance(error, OSError) and disk_full(error)) or shutil.disk_usage(root).free < MIB:
                raise AppError("disk_full", 507) from None
            raise AppError(failure, 502) from None
        if not size:
            raise AppError("empty_media", 422)
        if size > limit:
            raise AppError("too_large", 413, limit // MIB)
        inputs.close()
        for path in paths:
            path.unlink()
        if subtitle:
            caption_path.unlink()
        mime = MIME_BY_EXTENSION[suffix]
        name = clean_filename(item.label, suffix, item.kind) if item.label else filename(item.url, suffix, item.kind)
        if subtitle:
            tag = " - captions" + (f"-{language}" if language else "")
            name = clean_filename(item.subtitle_stem()[:60-len(tag)] + tag, suffix, item.kind)
        with output.open("rb") as file:
            yield name, mime, size, file


class CaptionCache:
    def __init__(self):
        self.entries = OrderedDict()
        self.lock = threading.Lock()

    def get(self, item):
        key = (item.url, item.headers)
        with self.lock:
            if key in self.entries:
                self.entries.move_to_end(key)
                return self.entries[key]
        return None

    def put(self, item, content):
        # Only validated originals and completed translations enter this bounded in-memory cache.
        with self.lock:
            self.entries[(item.url, item.headers)] = content
            if len(self.entries) > 16:
                self.entries.popitem(last=False)


CAPTION_CACHE = CaptionCache()
CAPTION_WORKER = threading.Lock()


def translate_original_caption(item, transfer):
    while not CAPTION_WORKER.acquire(timeout=0.25):
        transfer.check()
    try:
        transfer.check()
        cached = CAPTION_CACHE.get(item)
        if cached is not None:
            return cached
        original = item.caption_source
        content = CAPTION_CACHE.get(original)
        if content is None:
            try:
                with open_media_file(original, caption_translation.CAPTION_LIMIT, False, transfer, False) as (_, mime, _, src):
                    content = src.read()
            except AppError as error:
                if is_rate_limited(error):
                    error.source_stage = "originalSubtitle"
                raise
            if mime not in SUBTITLE_DEMUXERS or not SUBTITLE_CUE.search(content):
                raise AppError("captionTranslationFailed", 422)
            CAPTION_CACHE.put(original, content)
        target = caption_translation.supported_target(item.target_language)
        transfer.set_stage("translatingSubtitles")
        with TemporaryDirectory(prefix="page-media-translate-") as folder:
            source, output = Path(folder) / "original", Path(folder) / "translated.vtt"
            source.write_bytes(content)
            command = [caption_translation.python_runner(), "-E", caption_translation.__file__,
                       "translate", target, str(source), str(output)]
            try:
                run_media_process(command, MEDIA_TIME_LIMIT, transfer)
            except subprocess.SubprocessError:
                raise AppError("captionTranslationFailed", 422) from None
            translated = output.read_bytes()
        if not SUBTITLE_CUE.search(translated):
            raise AppError("captionTranslationFailed", 422)
        CAPTION_CACHE.put(item, translated)
        return translated
    finally:
        CAPTION_WORKER.release()


@contextmanager
def media_file(item, limit, preview=False, *, transfer=None, stream=False):
    try:
        with ExitStack() as stack:
            fallback = item.caption_source is not None and not preview
            translated = CAPTION_CACHE.get(item) if fallback else None
            if translated is None:
                try:
                    result = stack.enter_context(open_media_file(item, limit, preview, transfer, stream and not fallback))
                except AppError as error:
                    if not (fallback and is_rate_limited(error) and error.source_stage == "subtitle"):
                        raise
                    transfer = transfer or Transfer()
                    translated = translate_original_caption(item, transfer)
            if translated is not None:
                if len(translated) > limit:
                    raise AppError("too_large", 413, limit // MIB)
                if transfer:
                    transfer.mark_translated_caption(caption_translation.supported_target(item.target_language))
                result = (clean_filename(item.label, "vtt", "subtitle"), "text/vtt", len(translated),
                          stack.enter_context(io.BytesIO(translated)))
            yield result
    except OSError as error:
        if disk_full(error):
            raise AppError("disk_full", 507) from error
        raise


def disk_full(error):
    return error.errno == errno.ENOSPC or getattr(error, "winerror", None) in (39, 112)


@contextmanager
def download_buffer(item, transfer, *, named=False):
    if named or (item.kind == "video" and isinstance(transfer, PreparedTransfer)):
        # A normal file can be reopened by FFmpeg while the cache serves previews on Windows.
        with TemporaryDirectory(prefix="page-media-video-") as folder:
            with (Path(folder) / "source").open("w+b") as file:
                yield file
    else:
        with SpooledTemporaryFile(max_size=MIB) as file:
            yield file


@contextmanager
def open_media_file(item, limit, preview, transfer, stream, *, named=False):
    if item.kind == "subtitle":
        limit = min(limit, 8 * MIB)
    source = item.poster if preview and item.kind != "image" else item.url
    if not source:
        raise AppError("no_preview", 404)
    if not preview and (len(item.tracks) > 1 or item.transcode or item.extract_audio or item.embedded_subtitle):
        with processed_media(item, limit, transfer) as result:
            yield result
        return
    if transfer:
        transfer.set_stage("downloading")
    progress = transfer.advance if transfer else None
    track = item.tracks[0] if item.tracks and not preview else None
    deadline = time.monotonic() + (45 if preview else MEDIA_TIME_LIMIT)
    if track and track.mode != "file":
        with download_buffer(item, transfer, named=named) as file:
            suffix, mime, size = copy_track(track, file, limit, deadline, progress, transfer, item)
            name = clean_filename(item.label, suffix, item.kind) if item.label else filename(item.url, suffix, item.kind)
            file.seek(0)
            yield name, mime, size, file
        return
    url, headers = (track.url, track.headers) if track else (source, item.headers)
    retain = (not named and not preview and isinstance(transfer, PreparedTransfer) and transfer.retain_partial
              and item.kind in {"video", "audio", "file"})
    checkpoint = transfer.checkpoint_for(url, headers) if retain else None
    buffer = nullcontext(checkpoint.file) if checkpoint else download_buffer(item, transfer, named=named)
    offset = checkpoint.offset if checkpoint else 0
    with buffer as file:
        kind = track.kind if track else item.kind
        source_stage = kind if not preview and kind in {"video", "audio", "subtitle"} else None
        with fetch_media(url, headers,
                         deadline, progress, direct_track=bool(track), transfer=transfer,
                         source_stage=source_stage, checkpoint=checkpoint) as (final, response):
            attachment = "" if track or preview else attachment_filename(response)
            if track:
                mime = track_mime(final, response, track)
                suffix = "jpg" if track.suffix == "jpeg" else track.suffix
            else:
                mime = media_mime(final, response, "" if preview else item.suffix, item.kind, attachment=attachment)
                expected = "image" if preview else item.kind
                if not mime or MEDIA_TYPES[mime][0] != expected:
                    raise unexpected_media(response, expected)
                suffix = MEDIA_TYPES[mime][1]
            if attachment:
                name = clean_filename(PurePosixPath(attachment).stem, suffix, item.kind)
            elif (track or item.purpose == "cover" or item.kind == "subtitle") and item.label:
                name = clean_filename(item.label, suffix, item.kind)
            else:
                name = filename(item.url if track else final, suffix, item.kind)
            size = response.length
            if stream and size is not None:
                if not size:
                    raise AppError("empty_media", 422)
                if size > limit:
                    raise AppError("too_large", 413, limit // MIB)
                yield name, mime, size, response
                return
            size = copy_bounded(response, file, limit, deadline, progress, offset=offset)
        if not size:
            raise AppError("empty_media", 422)
        file.seek(0)
        yield name, mime, size, file


def build_archive(items, output):
    saved = 0
    skipped = []
    used_bytes = 0
    used_names = set()
    transfer = Transfer()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED) as archive:
        for item in items:
            try:
                with media_file(item, ARCHIVE_LIMIT - used_bytes, transfer=transfer) as (name, _, size, file):
                    stem = PurePosixPath(name).stem
                    suffix = PurePosixPath(name).suffix
                    sequence = 2
                    while name.casefold() in used_names:
                        name = f"{stem}-{sequence}{suffix}"
                        sequence += 1
                    with archive.open(name, "w") as entry:
                        shutil.copyfileobj(file, entry)
                    used_names.add(name.casefold())
                    saved += 1
                    used_bytes += size
            except AppError as error:
                skipped.append({"name": item.label or filename(item.url, item.suffix, item.kind),
                                **error.payload()})
    return saved, skipped


CLIP_LIMIT = 128 * MIB
CLIP_SOURCE_LIMIT = 256 * MIB
CLIP_PREVIEW_PATH = re.compile(r"/api/clip-preview/([A-Za-z0-9_-]{22})/(\d{1,3})")
CLIP_SELECTION_PATH = re.compile(r"/api/clip-selection/([A-Za-z0-9_-]{22})/(\d{1,3})")


def clip_file_source(item, *, for_export=False):
    if item.kind != "video" or item.transcode or len(item.tracks) > 1:
        return None
    source = item.tracks[0] if item.tracks else item
    if item.tracks and source.mode != "file":
        return None
    formats = {"mp4", "m4v"} if for_export else {"mp4", "m4v", "webm", "ogv"}
    return source if source.suffix in formats else None


def requested_span(value, size):
    match = re.fullmatch(r"bytes=(\d{0,18})-(\d{0,18})", value)
    if not match or not any(match.groups()):
        return None
    first, last = match.groups()
    if not first:
        return (max(0, size - int(last)), size - 1) if int(last) else None
    start = int(first)
    end = min(int(last), size - 1) if last else size - 1
    return (start, end) if start <= end else None


@contextmanager
def ranged_video(source, requested=None, validator=None):
    headers = dict(source.headers)
    if requested:
        if not re.fullmatch(r"bytes=(?:\d{1,18}-\d{0,18}|-\d{1,18})", requested):
            raise AppError("invalid_selection", 416)
        headers["Range"] = requested
        if validator:
            headers["If-Range"] = validator[1]
    if not MEDIA_CONNECTIONS.acquire(timeout=CONNECT_TIMEOUT):
        raise AppError("download_busy", 503)
    try:
        with fetch(source.url, headers) as (final, response):
            mime = media_mime(final, response, source.suffix, "video")
            if mime not in {"video/mp4", "application/mp4", "video/x-m4v", "video/webm", "video/ogg"}:
                raise unexpected_media(response, "video")
            if response.status == 206:
                span = re.fullmatch(r"bytes (\d{1,18})-(\d{1,18})/(\d{1,18})", response.getheader("Content-Range", ""))
                if not span:
                    raise AppError("clip_requires_prepare", 422)
                start, end, size = map(int, span.groups())
                expected = requested_span(requested or "", size)
                if (not expected or start != expected[0] or not start <= end <= expected[1]
                        or response.length not in (None, end - start + 1)):
                    raise AppError("clip_requires_prepare", 422)
            else:
                start, end, size = 0, None, response.length
            if size is not None and (not size or size > FILE_LIMIT):
                raise AppError("too_large" if size else "empty_media", 413 if size else 422, FILE_LIMIT // MIB)
            yield final, response, "video/mp4" if mime == "application/mp4" else mime, start, end, size
    finally:
        MEDIA_CONNECTIONS.release()


class ClipRangeInput:
    """Serve one validated MP4 representation to the local FFmpeg process."""
    def __init__(self, source):
        self.source = source
        self.closed = threading.Event()
        self.bytes = 0
        self.lock = threading.Lock()
        self.error = None
        with ranged_video(source, "bytes=0-0") as (final, response, mime, _, end, size):
            validator = range_validator(response)
            if end != 0 or not validator or mime not in {"video/mp4", "video/x-m4v"}:
                raise AppError("clip_requires_prepare", 422)
            if len(response.read(1)) != 1:
                raise AppError("clip_requires_prepare", 422)
            self.final, self.size, self.validator = final, size, validator
            self.bytes = 1

    def write_to(self, destination, start, end):
        while start <= end and not self.closed.is_set():
            stop = min(end, start + 2 * MIB - 1)
            with ranged_video(self.source, f"bytes={start}-{stop}", self.validator) as (final, response, mime, _, last, size):
                if (final != self.final or last is None or size != self.size
                        or mime not in {"video/mp4", "video/x-m4v"}
                        or response.getheader(self.validator[0]) not in (None, self.validator[1])):
                    raise AppError("clip_requires_prepare", 422)
                while start <= last and not self.closed.is_set():
                    amount = min(last + 1 - start, 64 * 1024)
                    with self.lock:
                        budget = min(CLIP_SOURCE_LIMIT, FILE_LIMIT) - self.bytes
                        if budget <= 0:
                            raise AppError("clip_requires_prepare", 422)
                        amount = min(amount, budget)
                        self.bytes += amount
                    chunk = response.read1(amount)
                    with self.lock:
                        self.bytes -= amount - len(chunk)
                    if not chunk:
                        raise AppError("upstream_failed", 502)
                    destination.write(chunk)
                    start += len(chunk)


@contextmanager
def clip_range_relay(source):
    relay = ClipRangeInput(source)
    path = "/" + secrets.token_urlsafe(16) + ".mp4"

    class ClipRelayHandler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            self.connection.settimeout(15)
            if self.path != path or self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
                self.send_error(404)
                return
            requested = self.headers.get("Range")
            span = requested_span(requested, relay.size) if requested else (0, relay.size - 1)
            if not span:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{relay.size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            start, end = span
            try:
                self.send_response(206 if requested else 200)
                self.send_header("Content-Type", "video/mp4")
                self.send_header("Content-Length", str(end - start + 1))
                self.send_header("Accept-Ranges", "bytes")
                if requested:
                    self.send_header("Content-Range", f"bytes {start}-{end}/{relay.size}")
                self.end_headers()
                if self.command == "GET":
                    relay.write_to(self.wfile, start, end)
            except AppError as error:
                relay.error = error
                relay.closed.set()
            except (OSError, http.client.HTTPException):
                # The decoder often closes the previous connection when it seeks.
                pass

        do_HEAD = do_GET

    with ThreadingHTTPServer(("127.0.0.1", 0), ClipRelayHandler) as server:
        worker = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}{path}", relay
        finally:
            relay.closed.set()
            server.shutdown()
            worker.join()


def clip_range(data):
    start, end, mode = data.get("startMs"), data.get("endMs"), data.get("mode")
    if (type(start) is not int or type(end) is not int or not 0 <= start < end <= 10**10
            or end - start > 300_000 or mode not in ("video", "audio")):
        raise AppError("clip_range", 422)
    return start, end, mode


@contextmanager
def render_clip(job, start, end, mode):
    name, mime, size, original = job.media
    demuxer = DEMUXERS.get(PurePosixPath(name).suffix.lower().lstrip("."))
    if job.item.kind != "video" or not mime.startswith("video/") or not demuxer:
        raise AppError("unsupported_media", 422)
    with TemporaryDirectory(prefix="page-media-clip-") as folder:
        root = Path(folder)
        local_name = getattr(original, "name", None)
        if isinstance(local_name, str) and Path(local_name).is_file():
            source = Path(local_name)
        else:
            source = root / "source"
            with source.open("wb") as dst:
                offset = 0
                while offset < size:
                    chunk = job.read_at(offset, min(size - offset, MIB))
                    if not chunk:
                        raise AppError("upstream_failed", 502)
                    dst.write(chunk)
                    offset += len(chunk)
        with encode_clip(job.item, name, source, demuxer, start, end, mode) as result:
            yield result


@contextmanager
def encode_clip(item, name, source, demuxer, start, end, mode, *, seek_http=False):
    executable = ffmpeg_executable()
    if not executable:
        raise AppError("ffmpeg_required", 422)
    with TemporaryDirectory(prefix="page-media-export-") as folder:
        root = Path(folder)
        suffix = "mp4" if mode == "video" else "m4a"
        output = root / ("clip." + suffix)
        stamp = f"{start / 1000:.3f}-{end / 1000:.3f}s"
        origin = item.origin_page or item.source_page
        comment = f"Source: {origin}\nRange: {stamp}" if origin else f"Range: {stamp}"
        input_options = ["-protocol_whitelist", "file,pipe"]
        if seek_http:
            # Only the private relay is reachable through the MOV demuxer. External
            # data references inside the media must stay disabled.
            input_options = ["-protocol_whitelist", "http,tcp", "-seekable", "1", "-rw_timeout", "25000000",
                             "-enable_drefs", "0", "-use_absolute_path", "0"]
        cmd = [executable, "-nostdin", "-hide_banner", "-loglevel", "error", "-nostats", "-progress", "pipe:1",
               "-filter_threads", "1", "-ss", f"{start / 1000:.3f}", "-threads", "2", "-f", demuxer,
               *input_options, "-i", str(source), "-t", f"{(end - start) / 1000:.3f}",
               "-map_metadata", "-1", "-map_chapters", "-1"]
        if mode == "video":
            cmd.extend(["-map", "0:v:0", "-map", "0:a:0?", "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "fast", "-crf", "17", "-threads:v", "2"])
        else:
            cmd.extend(["-map", "0:a:0", "-vn"])
        cmd.extend(["-c:a", "aac", "-b:a", "192k", "-metadata", "comment=" + comment, "-movflags", "+faststart",
                    "-fs", str(CLIP_LIMIT + 1), str(output)])
        kwargs = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
        if seek_http:
            cmd.insert(1, "-xerror")
            kwargs["env"] = {name: value for name, value in os.environ.items() if not name.lower().endswith("_proxy")}
        try:
            result = subprocess.run(cmd, capture_output=True, timeout=600, **kwargs)
        except (OSError, subprocess.TimeoutExpired):
            raise AppError("clip_failed", 502) from None
        if result.returncode:
            if mode == "audio" and b"matches no streams" in result.stderr:
                raise AppError("clip_no_audio", 422)
            raise AppError("clip_failed", 422)
        if output.stat().st_size >= CLIP_LIMIT:
            raise AppError("clip_large", 413)
        positions = re.findall(rb"(?m)^out_time_us=(\d+)", result.stdout)
        if not positions or int(positions[-1]) <= 0 or int(positions[-1]) / 1000 + 100 < end - start:
            raise AppError("clip_range", 422)
        with output.open("rb") as stream:
            yield clean_filename(PurePosixPath(name).stem[:59-len(stamp)] + "_" + stamp, suffix, mode), (
                "video/mp4" if mode == "video" else "audio/mp4"), output.stat().st_size, stream


@contextmanager
def render_range_clip(item, start, end, mode):
    if not ffmpeg_executable():
        raise AppError("ffmpeg_required", 422)
    source = clip_file_source(item, for_export=True)
    if source is None:
        raise AppError("clip_requires_prepare", 422)
    with ExitStack() as stack:
        try:
            url, relay = stack.enter_context(clip_range_relay(source))
            name = item.subtitle_stem() + ".mp4"
            try:
                result = stack.enter_context(encode_clip(item, name, url, "mov", start, end, mode, seek_http=True))
            except AppError:
                if relay.error:
                    raise relay.error from None
                raise
            relay.closed.set()
            if relay.error:
                raise relay.error
        except AppError as error:
            if (error.code == "clip_failed" or transient_error(error)
                    or error.code == "upstream_status" and error.detail in {400, 403, 404, 410, 416}):
                raise AppError("clip_requires_prepare", 422) from None
            raise
        yield (*result, relay.bytes)


class MediaServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt":
            # Two listeners on the same Windows port can silently serve different versions.
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def __init__(self, address, lan, public_origin="", password=""):
        super().__init__(address, MediaHandler)
        self.scans = Scans()
        self.transfers = Transfers()
        self.prepared = PreparedDownloads()
        self.lan = lan
        self.clients = threading.BoundedSemaphore(16)
        self.clips = threading.BoundedSemaphore(1)
        self.archives = threading.BoundedSemaphore(2)
        self.collections = threading.BoundedSemaphore(2)
        self.public_origin = public_origin
        self.public_host = urlsplit(public_origin).netloc
        self.connection_lock = threading.Lock()
        self.authorization = "Basic " + b64encode(f"media:{password}".encode("utf-8")).decode("ascii")

    def service_actions(self):
        self.prepared.maintain()

    def server_close(self):
        if hasattr(self, "prepared"):
            self.prepared.close()
        super().server_close()

    def process_request(self, request, client_address):
        if not self.clients.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.clients.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.clients.release()


class MediaHandler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def handle(self):
        try:
            super().handle()
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError, TimeoutError):
            # The browser can cancel a request while the server is writing it.
            pass

    def log_message(self, *_):
        pass

    def is_public(self):
        public_host = getattr(self.server, "public_host", "")
        return bool(public_host and self.headers.get("Host") == public_host)

    def allowed_host(self):
        if self.is_public():
            return True
        host = self.headers.get("Host", "")
        name, separator, port = host.rpartition(":")
        if not separator or port != str(self.server.server_port):
            return False
        if name in ("127.0.0.1", "localhost"):
            return True
        if self.server.lan:
            try:
                address = ipaddress.IPv4Address(name)
                return address.is_private and not address.is_unspecified
            except ValueError:
                pass
        return False

    def from_workspace_computer(self):
        return (not self.is_public() and self.client_address[0] == "127.0.0.1"
                and self.headers.get("Host", "").rpartition(":")[0] in {"127.0.0.1", "localhost"})

    def do_GET(self):
        self.run_request(self.get)

    def do_POST(self):
        self.run_request(self.post)

    def do_HEAD(self):
        if CLIP_PREVIEW_PATH.fullmatch(urlsplit(self.path).path):
            self.run_request(self.get)
        else:
            self.run_request(self.prepared_file)

    def run_request(self, action):
        try:
            if not self.allowed_host():
                raise AppError("invalid_host", 403)
            if self.is_public() and not secrets.compare_digest(
                self.headers.get("Authorization", "").encode("utf-8"),
                self.server.authorization.encode("ascii"),
            ):
                self.start_response(401, "text/plain; charset=utf-8", 0,
                                    {"WWW-Authenticate": 'Basic realm="Page Media Saver", charset="UTF-8"'})
                return
            action()
        except AppError as error:
            self.json_response(error.payload(), error.status)

    def get(self):
        target = urlsplit(self.path)
        path = target.path
        if path == "/api/instance":
            if not self.from_workspace_computer():
                raise AppError("not_found", 404)
            self.json_response(workspace_identity(self.server.lan, self.server.public_origin, configured_proxy()))
            return
        if path == "/api/connection":
            self.connection_status()
            return
        if path.startswith("/api/download/"):
            self.prepared_file()
            return
        prepared = re.fullmatch(r"/api/prepared/([\w-]{22})", path)
        if prepared:
            self.json_response(self.server.prepared.status(prepared[1]))
            return
        if path in STATIC_FILES:
            name, mime = STATIC_FILES[path]
            self.bytes_response((STATIC / name).read_bytes(), mime)
            return
        transfer_path = TRANSFER_PATH.fullmatch(path)
        if transfer_path:
            self.json_response(self.server.transfers.get(transfer_path[1]).snapshot())
            return
        preview = CLIP_PREVIEW_PATH.fullmatch(path)
        if preview:
            formats = parse_qs(target.query, keep_blank_values=True).get("format", ["0"])
            if len(formats) != 1 or not re.fullmatch(r"\d{1,2}", formats[0]):
                raise AppError("invalid_selection")
            item = self.selected_video(preview[1], int(preview[2]), int(formats[0]))
            self.clip_preview(item)
            return
        match = re.fullmatch(r"/api/(preview|file)/([\w-]{22})/(\d{1,3})", path)
        if not match:
            raise AppError("not_found", 404)
        action, key, index = match.groups()
        items = self.server.scans.get(key)
        if int(index) >= len(items):
            raise AppError("not_found", 404)
        preview = action == "preview"
        limit = PREVIEW_LIMIT if preview else FILE_LIMIT
        item = items[int(index)]
        if preview and item.kind == "image" and item.poster and parse_qs(target.query).get("thumbnail") == ["1"]:
            item = replace(item, url=item.poster, poster="")
        if not preview:
            query = parse_qs(target.query, keep_blank_values=True)
            requested = query.get("format", ["0"])
            if len(requested) != 1 or not re.fullmatch(r"[0-9]{1,2}", requested[0]):
                raise AppError("invalid_selection")
            item = select_download(items, int(index), int(requested[0]))
            transfer_keys = query.get("transfer")
            if transfer_keys:
                if len(transfer_keys) != 1 or not TRANSFER_PATH.fullmatch("/api/transfer/" + transfer_keys[0]):
                    raise AppError("invalid_selection")
                with self.server.transfers.track(transfer_keys[0]) as transfer:
                    self.send_file(item, limit, preview, transfer)
                return
        self.send_file(item, limit, preview)

    def connection_status(self):
        proxy = configured_proxy()
        if self.is_public():
            access = "public"
        else:
            access = "computer" if self.from_workspace_computer() else "lan"
        links = []
        if access == "computer" and self.server.lan:
            for host in lan_ipv4_addresses()[:6]:
                url = f"http://{host}:{self.server.server_port}/"
                links.append({"url": url, "qr": wifi_qr(url)})
        with self.server.connection_lock:
            dependencies = workspace_dependencies(int(time.monotonic() // 8))
        self.json_response({"version": APP_VERSION, "access": access, "lanEnabled": self.server.lan,
                            "phoneLinks": links, "proxy": proxy_status(proxy), **dependencies})

    def selected_video(self, scan, index, variant):
        items = self.server.scans.get(scan)
        if index >= len(items) or items[index].kind != "video":
            raise AppError("invalid_selection")
        return items[index].select_format(variant)

    def clip_preview(self, item):
        source = clip_file_source(item)
        if source is None:
            raise AppError("clip_requires_prepare", 422)
        with ranged_video(source, self.headers.get("Range")) as (_, response, mime, start, end, size):
            headers = {"Content-Disposition": "inline"}
            length = size
            if end is not None:
                headers.update({"Content-Range": f"bytes {start}-{end}/{size}", "Accept-Ranges": "bytes"})
                length = end - start + 1
            self.start_response(response.status, mime, length, headers)
            if self.command == "HEAD":
                return
            try:
                remaining = length if length is not None else FILE_LIMIT
                timeout = time.monotonic() + MEDIA_TIME_LIMIT
                while remaining and time.monotonic() < timeout:
                    chunk = response.read1(min(remaining, 64 * 1024))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
            except (OSError, http.client.HTTPException):
                self.close_connection = True

    def prepared_file(self):
        match = re.fullmatch(r"/api/download/([\w-]{22})/([^/]+)", urlsplit(self.path).path)
        if not match:
            self.start_response(404, "text/plain", 0)
            return
        try:
            with self.server.prepared.read(match[1], unquote(match[2])) as job:
                name, mime, size, _ = job.media
                start, end, status = 0, size - 1, 200
                inline = (job.item.kind in ("video", "audio") and mime.startswith(job.item.kind + "/")
                          and parse_qs(urlsplit(self.path).query).get("inline") == ["1"])
                alias = parse_qs(urlsplit(self.path).query).get("name", [])
                if len(alias) == 1 and len(alias[0]) <= 180:
                    suffix = PurePosixPath(name).suffix
                    stem = alias[0].removesuffix(suffix) if suffix else alias[0]
                    name = clean_filename(stem, suffix.lstrip("."), job.item.kind)
                headers = {"Content-Disposition": "inline" if inline else disposition(name), "Accept-Ranges": "bytes",
                           "ETag": job.etag}
                requested = self.headers.get("Range")
                if self.headers.get("If-Range") not in (None, job.etag):
                    requested = None
                if requested is not None:
                    part = re.fullmatch(r"bytes=(\d{0,20})-(\d{0,20})", requested)
                    if part and (part[1] or part[2]):
                        if part[1]:
                            start = int(part[1])
                            if part[2]:
                                end = min(end, int(part[2]))
                        else:
                            start = max(0, size - int(part[2]))
                    else:
                        start = size
                    if start > end:
                        self.start_response(416, "text/plain", 0, {"Content-Range": f"bytes */{size}"})
                        return
                    status = 206
                    headers["Content-Range"] = f"bytes {start}-{end}/{size}"
                self.start_response(status, mime, end - start + 1, headers)
                if self.command == "HEAD":
                    return
                offset = start
                while offset <= end:
                    chunk = job.read_at(offset, min(256 * 1024, end - offset + 1))
                    if not chunk:
                        self.close_connection = True
                        return
                    self.wfile.write(chunk)
                    offset += len(chunk)
                if not inline and start == 0 and end == size - 1:
                    self.server.prepared.served(match[1])
        except AppError as error:
            # A browser navigation must never save a JSON error as a media file.
            self.start_response(error.status, "text/plain", 0)

    def send_file(self, item, limit, preview, transfer=None):
        with media_file(item, limit, preview, transfer=transfer, stream=not preview) as (name, mime, size, file):
            headers = {} if preview else {"Content-Disposition": disposition(name)}
            if preview:
                headers["Cache-Control"] = "private, max-age=300"
            if transfer:
                transfer.set_stage("sending")
            try:
                self.start_response(200, mime, size, headers, sandbox=preview)
                deadline = time.monotonic() + MEDIA_TIME_LIMIT
                remaining = size
                read = getattr(file, "read1", file.read)
                while remaining:
                    if transfer:
                        transfer.check()
                    if time.monotonic() >= deadline:
                        raise AppError("upstream_failed", 502)
                    chunk = read(min(256 * 1024, remaining))
                    if not chunk:
                        raise AppError("upstream_failed", 502)
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
            except (AppError, OSError, http.client.HTTPException):
                self.close_connection = True

    def post(self):
        origin = self.headers.get("Origin")
        expected_origin = self.server.public_origin if self.is_public() else "http://" + self.headers.get("Host", "")
        if origin and origin != expected_origin:
            raise AppError("invalid_host", 403)
        if self.headers.get_content_type() != "application/json":
            raise AppError("invalid_input")
        path = urlsplit(self.path).path
        prepare = PREPARE_PATH.fullmatch(path)
        # The browser's JSON string can escape every byte of a canonical VTT at most twice.
        body_limit = 2 * LOCAL_CAPTION_LIMIT + JSON_BODY_LIMIT if prepare else JSON_BODY_LIMIT
        size = self.headers.get("Content-Length", "")
        if not re.fullmatch(r"\d{1,7}" if prepare else r"\d{1,6}", size) or not 0 < int(size) <= body_limit:
            raise AppError("invalid_input")
        try:
            data = json.loads(self.rfile.read(int(size)))
        except (ValueError, UnicodeError, RecursionError):
            raise AppError("invalid_input") from None
        if not isinstance(data, dict) or (int(size) > JSON_BODY_LIMIT and "localCaption" not in data):
            raise AppError("invalid_input")
        clip = re.fullmatch(r"/api/clip/([\w-]{22})", path)
        clip_selection = CLIP_SELECTION_PATH.fullmatch(path)
        if clip or clip_selection:
            start, end, mode = clip_range(data)
            if not self.server.clips.acquire(blocking=False):
                raise AppError("clip_busy", 429)
            try:
                with ExitStack() as stack:
                    headers = {}
                    if clip_selection:
                        item = self.selected_video(clip_selection[1], int(clip_selection[2]), data.get("format", 0))
                        filename_out, mime, length, stream, source_bytes = stack.enter_context(
                            render_range_clip(item, start, end, mode))
                        headers["X-Clip-Source-Bytes"] = str(source_bytes)
                    else:
                        name = self.server.prepared.status(clip[1]).get("name")
                        job = stack.enter_context(self.server.prepared.read(clip[1], name))
                        filename_out, mime, length, stream = stack.enter_context(render_clip(job, start, end, mode))
                    headers["Content-Disposition"] = disposition(filename_out)
                    self.start_response(200, mime, length, headers)
                    try:
                        shutil.copyfileobj(stream, self.wfile, 256 * 1024)
                    except (BrokenPipeError, ConnectionError):
                        self.close_connection = True
            except OSError as error:
                raise AppError("disk_full" if disk_full(error) else "clip_failed", 507 if disk_full(error) else 502) from None
            finally:
                self.server.clips.release()
            return
        if prepare:
            index, variant = int(prepare[2]), data.get("format", 0)
            subtitle, task = data.get("subtitle"), data.get("task")
            if (type(variant) is not int or subtitle is not None and type(subtitle) is not int
                    or task is not None and (not isinstance(task, str) or not re.fullmatch(r"[A-Za-z0-9_-]{22}", task))):
                raise AppError("invalid_selection")
            imported = None
            subtitle_key = subtitle
            if "localCaption" in data:
                if "subtitle" in data:
                    raise AppError("invalid_selection")
                imported = local_subtitle(data["localCaption"])
                subtitle_key = hashlib.sha256(imported.content).digest()
            identity = (prepare[1], index, variant, subtitle_key)
            key = self.server.prepared.existing(task, identity) if task else None
            if key is None:
                items = self.server.scans.get(prepare[1], hold_seconds=MEDIA_TIME_LIMIT + 45 * 60)
                if index >= len(items):
                    raise AppError("invalid_selection")
                selection = select_download(items, index, variant, subtitle)
                if imported:
                    if selection.kind != "video":
                        raise AppError("invalid_selection")
                    selection = replace(selection, embedded_subtitle=imported)
                key = self.server.prepared.start(selection, identity, task)
            self.json_response({"ticket": f"/api/prepared/{key}"}, 202)
            return
        release = re.fullmatch(r"/api/prepared/([\w-]{22})", path)
        if release:
            if data.get("retry") is True:
                self.server.prepared.retry(release[1])
                self.json_response({"ticket": path}, 202)
                return
            self.server.prepared.release(release[1])
            self.json_response({"released": True})
            return
        transfer_path = TRANSFER_PATH.fullmatch(path)
        if transfer_path:
            self.server.transfers.get(transfer_path[1]).cancelled.set()
            self.json_response({"cancelled": True})
            return
        if path == "/api/collect":
            urls = data.get("urls")
            if not isinstance(urls, list) or not 1 <= len(urls) <= MAX_SOURCES:
                raise AppError("too_many_links", 400, MAX_SOURCES)
            if any(not isinstance(url, str) or len(url) > URL_LIMIT for url in urls):
                raise AppError("invalid_url")
            if not self.server.collections.acquire(timeout=4 * COLLECTION_POLL):
                raise AppError("collection_busy", 503)
            try:
                options = {
                    "maxBatch": MAX_BATCH, "ffmpeg": bool(ffmpeg_executable()),
                    "version": APP_VERSION, "folderProgress": True, "preparedDownloads": True, "sharedPreparations": True,
                    "recoverableDownloads": True,
                    "audioTracks": True, "clipExport": True, "embeddedSubtitles": True, "localCaptionImport": True,
                    "networkRoute": "proxy" if configured_proxy() else "direct",
                }
                if data.get("stream") is True:
                    self.stream_collection(urls, options)
                else:
                    title, items, sources = scan_collection(urls)
                    shown = items[:MAX_ITEMS]
                    self.json_response({**options, "scan": self.server.scans.put(shown) if shown else None,
                                        "title": title, "total": len(items), "sources": sources,
                                        "items": display_items(shown)})
            finally:
                self.server.collections.release()
            return
        if path == "/api/scan":
            url = data.get("url")
            if not isinstance(url, str):
                raise AppError("invalid_url")
            final, title, items, _ = scan_page(url)
            total = len(items)
            items = items[:MAX_ITEMS]
            self.json_response({
                "scan": self.server.scans.put(items) if items else None,
                "title": title or urlsplit(final).hostname,
                "host": urlsplit(final).hostname,
                "total": total,
                "items": display_items(items),
                "maxBatch": MAX_BATCH, "embeddedSubtitles": True, "localCaptionImport": True,
            })
            return
        match = re.fullmatch(r"/api/archive/([\w-]{22})", path)
        if not match:
            raise AppError("not_found", 404)
        items = self.server.scans.get(match[1])
        indices = data.get("items")
        if (
            not isinstance(indices, list) or not 1 <= len(indices) <= MAX_BATCH
            or any(type(index) is not int or not 0 <= index < len(items) for index in indices)
        ):
            raise AppError("invalid_selection")
        formats = data.get("formats", {})
        subtitles = data.get("subtitles", {})
        selected_keys = {str(index) for index in indices}
        if (not isinstance(formats, dict) or formats.keys() - selected_keys
                or not isinstance(subtitles, dict) or subtitles.keys() - selected_keys):
            raise AppError("invalid_selection")
        choices = [select_download(items, index, formats.get(str(index), 0), subtitles.get(str(index)))
                   for index in dict.fromkeys(indices)]
        if not self.server.archives.acquire(blocking=False):
            raise AppError("busy", 503)
        try:
            self.archive(choices)
        finally:
            self.server.archives.release()

    def probe_collection_client(self):
        connection = getattr(self, "connection", None)
        if connection is None or not select.select([connection], [], [], 0)[0]:
            return
        # With the complete request consumed, readability can indicate a peer closing.
        # Probe the write side to distinguish a full close from a legitimate half-close.
        # Whitespace before the next JSON object preserves the NDJSON stream either way.
        self.wfile.write(b" ")
        self.wfile.flush()

    def stream_collection(self, urls, options):
        # HTTP/1.0 close-delimited NDJSON is supported by fetch streams and urllib.
        self.close_connection = True
        self.start_response(200, "application/x-ndjson; charset=utf-8", None,
                            {"Connection": "close", "X-Accel-Buffering": "no"})
        scan = None
        published = []
        keys = set()
        updates = collection_updates(urls, self.probe_collection_client)
        try:
            for count, completed, latest in updates:
                done = len(completed) == count
                title, ranked, sources = ranked_collection(completed)
                candidates = ranked if done else ()
                limit = MAX_ITEMS - len(published)
                if not done and latest is not None:
                    # Reserve slots for unseen sources; auto captions must not displace later videos.
                    items = completed[latest][1]
                    candidates = [item for item in items if media_priority(item) == 0]
                    if not candidates and items:
                        candidates = [min(items, key=media_priority)]
                    limit = min(limit, MAX_ITEMS // count)
                added = []
                for item in candidates:
                    if len(added) >= limit:
                        break
                    key = (item.kind, item.url)
                    if key not in keys:
                        added.append(item)
                        keys.add(key)
                if added:
                    if scan is None:
                        scan = self.server.scans.put(added, active=True)
                    else:
                        self.server.scans.extend(scan, added)
                    published.extend(added)
                if done and scan is not None:
                    published = self.server.scans.update_subtitles(scan, ranked)
                event = {**options, "scan": scan, "title": title, "total": len(ranked),
                         "sources": sources, "items": display_items(published), "done": done,
                         "sourceCount": count, "completedSources": len(completed)}
                self.wfile.write(json.dumps(event, separators=(",", ":")).encode() + b"\n")
                self.wfile.flush()
        finally:
            updates.close()
            if scan is not None:
                self.server.scans.finish(scan)

    def archive(self, items):
        with SpooledTemporaryFile(max_size=MIB) as output:
            saved, skipped = build_archive(items, output)
            if not saved:
                raise AppError("archive_empty", 422, skipped[0])
            if skipped:
                with zipfile.ZipFile(output, "a") as archive:
                    lines = ["Skipped files / 未下载的文件", ""]
                    for item in skipped:
                        reason = item["error"]
                        if reason == "upstream_status":
                            reason += f" (HTTP {item['detail']})"
                            if "retryAfter" in item:
                                reason += f" · Retry-After: {item['retryAfter']} s"
                        lines.append(f"{item['name']} · Prepare file / 准备文件 · {reason}")
                    notes = "\n".join(lines)
                    archive.writestr("PAGE-MEDIA-SKIPPED.txt", notes)
            size = output.tell()
            output.seek(0)
            headers = {
                "Content-Disposition": disposition("page-media.zip"),
                "X-Saved-Count": str(saved),
                "X-Skipped-Count": str(len(skipped)),
            }
            self.start_response(200, "application/zip", size, headers)
            shutil.copyfileobj(output, self.wfile)

    def start_response(self, status, mime, size, headers=None, sandbox=False):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        if size is not None:
            self.send_header("Content-Length", str(size))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        policy = (
            "sandbox; default-src 'none'" if sandbox else
            "default-src 'self'; connect-src 'self' blob:; img-src 'self' blob:; media-src 'self' blob:; object-src 'none'; "
            "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        self.send_header("Content-Security-Policy", policy)
        headers = headers or {}
        self.send_header("Cache-Control", headers.pop("Cache-Control", "no-store"))
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()

    def bytes_response(self, body, mime, status=200):
        self.start_response(status, mime, len(body))
        self.wfile.write(body)

    def json_response(self, data, status=200):
        body = json.dumps(data, ensure_ascii=True).encode("utf-8")
        self.bytes_response(body, "application/json; charset=utf-8", status)


def lan_ipv4_addresses():
    # UDP connect asks the OS which interface it would use. No datagram is sent.
    candidates = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
            route.connect(("192.0.2.1", 9))
            candidates.append(route.getsockname()[0])
    except OSError:
        pass
    try:
        records = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET, socket.SOCK_STREAM)
        candidates.extend(record[4][0] for record in records)
    except OSError:
        pass
    private_lans = tuple(ipaddress.ip_network(net) for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
    return [host for host in dict.fromkeys(candidates)
            if any(ipaddress.IPv4Address(host) in network for network in private_lans)]


def startup_proxy(value):
    if value != "auto":
        return parse_proxy(value)
    try:
        return parse_proxy("system")
    except ValueError:
        return recover_fake_ip_proxy()


@lru_cache(maxsize=24)
def wifi_qr(url):
    try:
        import qrcode
    except ImportError:
        return ()
    code = qrcode.QRCode(border=4, error_correction=qrcode.constants.ERROR_CORRECT_M)
    code.add_data(url)
    code.make(fit=True)
    return tuple("".join("1" if dark else "0" for dark in row) for row in code.get_matrix())


def proxy_status(proxy):
    if proxy is None:
        return "direct"
    try:
        with socket.create_connection(("127.0.0.1", proxy.port), timeout=1):
            return "reachable"
    except OSError:
        return "unreachable"


def binary_version(executable, flag="--version"):
    if not executable:
        return None
    options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    try:
        result = subprocess.run([executable, flag], capture_output=True, check=True, timeout=4,
                                text=True, errors="replace", **options)
        match = re.search(r"\d+\.\d+(?:\.\d+)?", result.stdout.partition("\n")[0])
        return match[0] if match else ""
    except (OSError, subprocess.SubprocessError):
        return None


def extractor_versions():
    # Match providers.resolve(), which intentionally runs the worker with -E.
    import sys

    script = """
import importlib
import importlib.metadata
import json
versions = {}
for dist, module in (("yt-dlp", "yt_dlp.extractor"), ("gallery-dl", "gallery_dl.extractor")):
    try:
        importlib.import_module(module)
        versions[dist] = importlib.metadata.version(dist)
    except (ImportError, importlib.metadata.PackageNotFoundError):
        versions[dist] = None
print(json.dumps(versions))
"""
    try:
        result = subprocess.run([sys.executable, "-E", "-B", "-c", script], capture_output=True,
                                check=True, timeout=12, text=True)
        return json.loads(result.stdout)
    except (subprocess.SubprocessError, OSError, ValueError):
        return {"yt-dlp": None, "gallery-dl": None}


@lru_cache(maxsize=1)
def workspace_dependencies(_time_slot):
    with ThreadPoolExecutor(max_workers=4) as pool:
        extractors = pool.submit(extractor_versions)
        ffmpeg = pool.submit(binary_version, ffmpeg_executable(), "-version")
        node = pool.submit(binary_version, shutil.which("node"))
        deno = pool.submit(binary_version, shutil.which("deno"))
        runtimes = {"node": node.result(), "deno": deno.result()}
    return {"extractors": extractors.result(), "ffmpeg": ffmpeg.result(), "runtimes": runtimes,
            "captionLanguages": [tag for tag in caption_translation.MODELS if caption_translation.installed(tag)]}


def workspace_identity(lan, public_origin, proxy):
    return {"workspace": WORKSPACE_ID, "version": APP_VERSION, "lan": lan,
            "public": bool(public_origin), "proxyPort": proxy.port if proxy else None}


def existing_workspace(ports, identity):
    for port in ports:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=0.28)
        try:
            conn.request("GET", "/api/instance")
            with conn.getresponse() as response:
                if response.status == 200 and json.loads(response.read(1024)) == identity:
                    return port
        except (OSError, ValueError, RecursionError, http.client.HTTPException):
            pass
        finally:
            conn.close()
    return None


def workspace_ports(preferred):
    ports = tuple(range(preferred, min(65536, preferred + 4)))
    try:
        requested, actual = map(int, LAUNCH_PORT.read_text(encoding="ascii").split())
        if requested == preferred and 1 <= actual <= 65535:
            return tuple(dict.fromkeys((actual, *ports)))
    except (OSError, ValueError):
        pass
    return ports


def remember_workspace_port(preferred, actual):
    pending = LAUNCH_PORT.with_name(LAUNCH_PORT.name + "." + secrets.token_hex(6))
    try:
        pending.write_text(f"{preferred} {actual}\n", encoding="ascii")
        pending.replace(LAUNCH_PORT)
    except OSError:
        try:
            pending.unlink(missing_ok=True)
        except OSError:
            pass


def bind_workspace(address, ports, lan, public_origin, password):
    for port in ports:
        try:
            return MediaServer((address, port), lan, public_origin, password)
        except OSError as error:
            if error.errno not in {errno.EADDRINUSE, errno.EACCES} and getattr(error, "winerror", None) not in (10013, 10048):
                raise
    return None


def open_workspace(port):
    import webbrowser
    webbrowser.open(f"http://127.0.0.1:{port}/")


def print_requirements_hint(versions):
    if any(version is None for version in versions.values()):
        import sys
        missing = ", ".join(name for name, version in versions.items() if version is None)
        print(f"Missing/unavailable: {missing}. Install in this Python environment:", flush=True)
        requirements = str(Path(__file__).resolve().with_name("requirements.txt"))
        if os.name == "nt":
            executable = sys.executable.replace("'", "''")
            requirements = requirements.replace("'", "''")
            print(f"  PowerShell: & '{executable}' -m pip install -r '{requirements}'", flush=True)
        else:
            import shlex
            print("  " + shlex.join([sys.executable, "-m", "pip", "install", "-r", requirements]), flush=True)


def print_diagnostics(proxy, proxy_mode):
    import sys

    print(f"Page Media Saver v{APP_VERSION} ({Path(__file__).resolve()})")
    print(f"Python: {sys.version.split()[0]} ({sys.executable})")
    versions = extractor_versions()
    for name, version in versions.items():
        print(f"{name}: {version or 'not available to the extractor worker'}")
    print_requirements_hint(versions)
    binaries = (("FFmpeg", ffmpeg_executable(), "-version"), ("node", shutil.which("node"), "--version"),
                ("deno", shutil.which("deno"), "--version"))
    for name, executable, flag in binaries:
        if not executable:
            print(f"{name}: not found")
            continue
        version = binary_version(executable, flag)
        print(f"{name}: {version or ('cannot execute' if version is None else 'version unavailable')} ({executable})")
    if not binaries[0][1]:
        print("For merging and clipping, install FFmpeg or on Windows install requirements.txt.")
    print("YouTube JS support: Node 22+ or Deno 2.3+.")
    print(f"Outbound route: {proxy.url if proxy else 'direct'} (mode: {proxy_mode})")
    proxy_ready = True
    if proxy:
        proxy_ready = proxy_status(proxy) == "reachable"
        if proxy_ready:
            print("Local proxy port: reachable")
        else:
            print("Local proxy port: unreachable. Start the proxy or select its current HTTP port.")
    print("LAN IPv4: " + (", ".join(lan_ipv4_addresses()) or "no private LAN address detected"))
    return all(versions.values()) and proxy_ready


def main():
    global FILE_LIMIT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=f"Page Media Saver v{APP_VERSION}")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--lan", action="store_true", help="Allow other devices on the local network")
    parser.add_argument("--public-origin", default="", help="HTTPS origin of a forwarding reverse proxy")
    parser.add_argument("--proxy", default=os.environ.get(PROXY_ENV, ""),
                        help="Outbound proxy: auto, system, direct, or http://127.0.0.1:PORT")
    parser.add_argument("--doctor", action="store_true", help="Check local dependencies and exit")
    parser.add_argument("--open", action="store_true", help="Open the workspace in the default browser after startup")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("--port must be between 0 and 65535")
    file_limit = os.environ.get("PAGE_MEDIA_MAX_FILE_MIB", "8192")
    if not re.fullmatch(r"[1-9][0-9]{0,8}", file_limit):
        parser.error("PAGE_MEDIA_MAX_FILE_MIB must be a positive integer (MiB, up to 9 digits)")
    FILE_LIMIT = int(file_limit) * MIB
    try:
        proxy = startup_proxy(args.proxy)
    except ValueError as error:
        if args.proxy == "system" and str(error) == "The system does not have an HTTP proxy configured":
            parser.error("No system HTTP proxy is configured. Use --proxy auto to start with a direct connection.")
        parser.error("--proxy requires a configured loopback HTTP proxy. Use --proxy auto for direct fallback "
                     "or supply http://127.0.0.1:PORT.")
    if args.doctor:
        mode = args.proxy if args.proxy in ("auto", "system", "direct") else "explicit" if args.proxy else "direct"
        parser.exit(0 if print_diagnostics(proxy, mode) else 1)
    if proxy:
        os.environ[PROXY_ENV] = proxy.url
    else:
        os.environ.pop(PROXY_ENV, None)
    public_origin = args.public_origin.rstrip("/")
    password = os.environ.get("PAGE_MEDIA_PASSWORD", "")
    if public_origin:
        parts = urlsplit(public_origin)
        if (parts.scheme != "https" or not parts.hostname or parts.username is not None or
                parts.path or parts.query or parts.fragment or not password):
            parser.error("--public-origin requires an HTTPS origin and PAGE_MEDIA_PASSWORD")
    address = "0.0.0.0" if args.lan else "127.0.0.1"
    ports = (args.port,)
    launcher = args.open and args.port and not public_origin
    if launcher:
        # Keep an existing compatible workspace and its downloads when opened again.
        remembered_ports = workspace_ports(args.port)
        existing = existing_workspace(remembered_ports, workspace_identity(args.lan, public_origin, proxy))
        if existing is not None:
            remember_workspace_port(args.port, existing)
            print(f"Using the running workspace: http://127.0.0.1:{existing}/", flush=True)
            open_workspace(existing)
            return
        # Prefer the same port after the service stops so existing phone links work again.
        ports = (*remembered_ports, 0)
    server = bind_workspace(address, ports, args.lan, public_origin, password)
    if server is None:
        parser.exit(1, f"Port {args.port} is unavailable. Stop the previous server with Ctrl+C "
                       "or choose another --port.\n")
    with server:
        if launcher:
            remember_workspace_port(args.port, server.server_port)
        print(f"Page Media Saver: http://127.0.0.1:{server.server_port}", flush=True)
        print(f"Version: {APP_VERSION}", flush=True)
        print(f"Outbound route: {proxy.url if proxy else 'direct'}", flush=True)
        print(f"FFmpeg: {ffmpeg_executable() or 'not found'}", flush=True)
        if args.lan:
            hosts = lan_ipv4_addresses()
            for host in hosts:
                print(f"Phone / same Wi-Fi: http://{host}:{server.server_port}", flush=True)
            if not hosts:
                print(f"For phone access, find the Wi-Fi IPv4 address on the computer "
                      f"(Windows: ipconfig), then open it with port {server.server_port}.", flush=True)
        if public_origin:
            print(f"Reverse proxy: {public_origin}", flush=True)
        if args.open:
            threading.Thread(target=open_workspace, args=(server.server_port,),
                             daemon=True).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
