"""Fetching from the internet, for covers and Match: never from inside the home network.

Each name is looked up once, every address checked, and the connection made to the checked one, so a second lookup
cannot point it elsewhere. Redirects are checked the same way."""
import http.client
import ipaddress
import socket
import ssl
import time
from importlib.metadata import PackageNotFoundError, version
from urllib.parse import urljoin, urlsplit

from .archive import ArchiveError
from .pages import picture as as_picture

LIMIT = 20 * 1024 ** 2
REDIRECTS = 3
try:
    AGENT = f"PanelGlide/{version('panelglide')}"
except PackageNotFoundError:
    AGENT = "PanelGlide"


class FetchError(Exception):
    """Says what went wrong, fit to show. `status` is the answer's, when there was one."""

    def __init__(self, text, status=None):
        super().__init__(text)
        self.status = status


def _public(address):
    ip = ipaddress.ip_address(address.split("%")[0])
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


def _address(host, port, resolve, allow):
    try:
        found = resolve(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as e:
        raise FetchError(f"{host} could not be found") from e
    addresses = [info[4][0] for info in found]
    if not addresses:
        raise FetchError(f"{host} could not be found")
    for address in addresses:
        if address not in allow and not _public(address):
            raise FetchError(f"{host} is not on the internet, so it is not fetched")
    return addresses[0]


class _Pinned(http.client.HTTPSConnection):
    """HTTPS to a checked address, with the certificate checked for the name."""

    def __init__(self, host, address, **more):
        super().__init__(host, **more)
        self.address = address

    def connect(self):
        sock = socket.create_connection((self.address, self.port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


def get(url, *, limit=LIMIT, headers=None, timeout=10, resolve=socket.getaddrinfo, allow=frozenset()):
    """The body and content type at `url`. `allow` lets tests reach addresses of their own.

    `timeout` is for the whole fetch, redirects included, so a server sending a byte now and then cannot hold it."""
    deadline = time.monotonic() + timeout
    origin = None
    for _ in range(REDIRECTS + 1):
        try:
            parts = urlsplit(url)
            here = (parts.scheme, parts.hostname, parts.port)
            url.encode("ascii")
            if any(c.isspace() for c in url):
                raise ValueError("a space")
        except (ValueError, UnicodeError) as e:
            raise FetchError("This is not a web address that can be fetched") from e
        if origin is None:
            origin = here
        elif here != origin:
            headers = None      # a password is for the host it was given to
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise FetchError("Only http and https addresses can be fetched")
        port = parts.port or (443 if parts.scheme == "https" else 80)
        address = _address(parts.hostname, port, resolve, allow)
        if parts.scheme == "https":
            connection = _Pinned(parts.hostname, address, port=port, timeout=timeout, context=ssl.create_default_context())
        else:
            connection = http.client.HTTPConnection(address, port, timeout=timeout)
        path = parts.path or "/"
        if parts.query:
            path += "?" + parts.query
        if time.monotonic() > deadline:
            raise FetchError(f"{parts.hostname} took too long")
        try:
            host = parts.hostname if ":" not in parts.hostname else f"[{parts.hostname}]"
            if parts.port:
                host += f":{parts.port}"
            connection.request("GET", path, headers={"Host": host, "User-Agent": AGENT, **(headers or {})})
            answer = connection.getresponse()
            if answer.status in (301, 302, 303, 307, 308) and answer.getheader("Location"):
                url = urljoin(url, answer.getheader("Location"))
                continue
            if answer.status != 200:
                raise FetchError(f"{parts.hostname} answered {answer.status}", answer.status)
            chunks, size = [], 0
            while chunk := answer.read1(min(65536, limit + 1 - size)):      # what has come, not a full chunk
                chunks.append(chunk)
                size += len(chunk)
                if size > limit:
                    break
                if time.monotonic() > deadline:
                    raise FetchError(f"{parts.hostname} took too long")
            body = b"".join(chunks)
            if len(body) > limit:
                raise FetchError(f"This is larger than {limit // 1024 ** 2} MB")
            return body, answer.getheader("Content-Type", "")
        except (OSError, http.client.HTTPException) as e:
            raise FetchError(f"{parts.hostname} could not be reached") from e
        finally:
            connection.close()
    raise FetchError("Too many redirects")


def picture(url):
    """The picture at `url`, as a JPEG the right way up."""
    data, _ = get(url)
    try:
        return as_picture(data)
    except ArchiveError as e:
        raise FetchError(str(e)) from e
