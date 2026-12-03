from dataclasses import dataclass
from functools import lru_cache
import http.client
from ipaddress import IPv6Address, ip_address, ip_network
import json
import os
import re
import socket
import ssl
import time
from urllib.parse import urlencode, urlsplit
import urllib.request


NAT64 = ip_network("64:ff9b::/96")
BENCHMARK_RANGE = ip_network("198.18.0.0/15")
DNS_HOST = "cloudflare-dns.com"
DNS_ADDRESS = "1.1.1.1"
PROXY_ENV = "PAGE_MEDIA_PROXY"


def is_public_ip(value):
    try:
        address = ip_address(value)
    except ValueError:
        return False
    if isinstance(address, IPv6Address):
        if address.ipv4_mapped:
            address = address.ipv4_mapped
        elif address.sixtofour or address.teredo or address in NAT64:
            return False
    return address.is_global and not address.is_multicast and not address.is_reserved


class AddressBlocked(OSError):
    def __init__(self, value):
        self.code = "private_address"
        try:
            address = ip_address(value)
        except ValueError:
            pass
        else:
            if isinstance(address, IPv6Address) and address.ipv4_mapped:
                address = address.ipv4_mapped
            if address in BENCHMARK_RANGE:
                self.code = "reserved_dns_address"
        super().__init__(self.code)


class ProxyError(OSError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class LocalProxy:
    port: int

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"

    def tunnel(self, sock, target, dial=socket.socket.connect):
        address, port = target[:2]
        if not is_public_ip(address):
            raise AddressBlocked(address)
        if port not in (80, 443):
            raise ProxyError("proxy_port_unsupported")
        ip = ip_address(address)
        if isinstance(ip, IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        authority = f"[{ip}]:{port}" if ip.version == 6 else f"{ip}:{port}"
        try:
            if sock.family == socket.AF_INET6:
                sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
                endpoint = ("::ffff:127.0.0.1", self.port, 0, 0)
            else:
                endpoint = ("127.0.0.1", self.port)
            dial(sock, endpoint)
            request = f"CONNECT {authority} HTTP/1.1\r\nHost: {authority}\r\n\r\n".encode("ascii")
            sock.sendall(request)
            reply = bytearray()
            expires = time.monotonic() + (sock.gettimeout() or 8)
            while not reply.endswith(b"\r\n\r\n") and len(reply) < 8192 and time.monotonic() < expires:
                part = sock.recv(1)
                if not part:
                    break
                reply.extend(part)
        except OSError as error:
            raise ProxyError("proxy_failed") from error
        if not reply.endswith(b"\r\n\r\n") or not re.match(rb"HTTP/1\.[01] 2\d\d(?: |\r\n)", reply):
            raise ProxyError("proxy_failed")

    def resolve(self, host, port, family=0, kind=0, protocol=0, flags=0, *, lookup=socket.getaddrinfo):
        can_resolve = public_dns_name(host, port, family, kind, flags)
        try:
            records = lookup(host, port, family, kind, protocol, flags)
        except socket.gaierror:
            if not can_resolve:
                raise
            records = []
        public = [record for record in records if is_public_ip(record[4][0])]
        if public:
            return public
        if not can_resolve:
            return records
        if records and not any(AddressBlocked(record[4][0]).code == "reserved_dns_address" for record in records):
            return records

        result = cloudflare_answers(self, host, family, int(time.monotonic() // 20))
        answers = []
        for address in result:
            if is_public_ip(address):
                answers.extend(lookup(address, port, family, kind, protocol, flags | socket.AI_NUMERICHOST))
        if not answers:
            if records:
                return records
            raise socket.gaierror(socket.EAI_NONAME, "No public DNS answer")
        return answers


def public_dns_name(host, port, family, kind, flags):
    return bool(
        port in (80, 443) and family in (0, socket.AF_INET, socket.AF_INET6)
        and kind in (0, socket.SOCK_STREAM) and not flags & socket.AI_NUMERICHOST
        and isinstance(host, str) and len(host) <= 253
        and re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)+", host)
        and re.search(r"[a-zA-Z]", host.rsplit(".", 1)[-1])
        and not host.lower().endswith((".localhost", ".local", ".internal", ".home.arpa", ".lan"))
    )


@lru_cache(maxsize=128)
def cloudflare_answers(proxy, host, family, _cache_window):
    types = ("AAAA",) if family == socket.AF_INET6 else ("A",)
    if not family:
        types = ("A", "AAAA")
    for kind in types:
        query = urlencode({"name": host, "type": kind})
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as transport:
                transport.settimeout(6)
                proxy.tunnel(transport, (DNS_ADDRESS, 443))
                context = ssl.create_default_context()
                with context.wrap_socket(transport, server_hostname=DNS_HOST) as secure:
                    request = (
                        f"GET /dns-query?{query} HTTP/1.1\r\nHost: {DNS_HOST}\r\n"
                        "Accept: application/dns-json\r\nConnection: close\r\n\r\n"
                    )
                    secure.sendall(request.encode("ascii"))
                    with http.client.HTTPResponse(secure) as response:
                        response.begin()
                        if response.status != 200:
                            raise ProxyError("proxy_dns_failed")
                        body = response.read(32769)
            if len(body) > 32768:
                raise ProxyError("proxy_dns_failed")
            data = json.loads(body)
            if not isinstance(data, dict) or data.get("Status") not in (0, 3):
                raise ProxyError("proxy_dns_failed")
            expected = 1 if kind == "A" else 28
            records = data.get("Answer") or []
            addresses = tuple(
                reply["data"] for reply in records if isinstance(reply, dict)
                and reply.get("type") == expected and isinstance(reply.get("data"), str)
                and is_public_ip(reply["data"])
            )
        except ProxyError:
            raise
        except (OSError, ValueError, TypeError, http.client.HTTPException) as error:
            raise ProxyError("proxy_dns_failed") from error
        if addresses or data["Status"] == 3:
            return addresses
    return ()


def parse_proxy(value):
    if value == "system":
        system_proxies = getattr(urllib.request, "getproxies_registry", urllib.request.getproxies)()
        value = system_proxies.get("https") or system_proxies.get("http") or ""
        if not value:
            raise ValueError("The system does not have an HTTP proxy configured")
    if not value or value == "direct":
        return None
    parts = urlsplit(value if "://" in value else "http://" + value)
    if (parts.scheme != "http" or parts.hostname not in ("127.0.0.1", "localhost")
            or not parts.port or parts.username is not None or parts.password is not None
            or parts.path not in ("", "/") or parts.query or parts.fragment):
        raise ValueError("Use an HTTP proxy at http://127.0.0.1:PORT")
    return LocalProxy(parts.port)


def saved_windows_proxies():
    if os.name != "nt":
        return ()
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Internet Settings") as key:
            saved, _ = winreg.QueryValueEx(key, "ProxyServer")
    except OSError:
        return ()
    if not isinstance(saved, str):
        return ()
    options = {}
    for setting in saved.split(";"):
        scheme, separator, address = setting.partition("=")
        if separator:
            options[scheme.strip().lower()] = address.strip()
        elif setting.strip():
            options["default"] = setting.strip()
    candidates = []
    for name in ("https", "http", "default"):
        try:
            proxy = parse_proxy(options.get(name, ""))
        except ValueError:
            continue
        if proxy and proxy not in candidates:
            candidates.append(proxy)
    return tuple(candidates)


def recover_fake_ip_proxy():
    # A tunnel client can leave ProxyEnable off while still providing DNS and a local HTTP port.
    candidates = saved_windows_proxies()
    if not candidates:
        return None
    try:
        records = socket.getaddrinfo(DNS_HOST, 443, type=socket.SOCK_STREAM)
    except OSError:
        return None
    if not any(AddressBlocked(entry[4][0]).code == "reserved_dns_address" for entry in records):
        return None
    for proxy in candidates:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as transport:
                transport.settimeout(2)
                proxy.tunnel(transport, (DNS_ADDRESS, 443))
            return proxy
        except OSError:
            continue
    return None


def configured_proxy():
    return parse_proxy(os.environ.get(PROXY_ENV, ""))
