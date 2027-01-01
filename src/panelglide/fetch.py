"""Fetching from the internet, for covers and Match: never from inside the home network.

Each name is looked up once, every address checked, and the connection made to the checked one, so a second lookup
cannot point it elsewhere. Redirects are checked the same way."""
import hashlib
import http.client
import ipaddress
import os
import socket
import ssl
import threading
import time
from urllib.parse import urljoin, urlsplit

from . import __version__
from .archive import ArchiveError
from .pages import picture as as_picture

LIMIT = 20 * 1024 ** 2
REDIRECTS = 3
HOME = 56       # bits that the addresses of one home share: providers give each one /56, or less
AGENT = f"PanelGlide/{__version__}"
QUIET = 15      # seconds that a download may bring nothing


class FetchError(Exception):
    """Says what went wrong, fit to show. `status` is the answer's, when there was one."""

    def __init__(self, text, status=None):
        super().__init__(text)
        self.status = status


class Stopped(FetchError):
    """Somebody stopped this download."""


NAT64 = ipaddress.ip_network("64:ff9b::/96")
INSIDE = [ipaddress.ip_network(n) for n in ("::/96", "::ffff:0:0:0/96", "64:ff9b:1::/48", "fec0::/10")]
"""IPv4 addresses in old or local forms, and the addresses that home networks had before fc00::."""


def _public(address):
    ip = ipaddress.ip_address(address.split("%")[0])
    if ip.version == 6:
        if any(ip in network for network in INSIDE):
            return False
        # A gateway can turn these into the IPv4 address they hold, so that one counts
        held = ip.ipv4_mapped or ip.sixtofour or (ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF) if ip in NAT64 else None)
        ip = held or ip
    return ip.is_global and not ip.is_multicast


def _near(address):
    """Whether this IPv6 address is in the network that the server itself is in. At home, what is there has addresses of the internet too.

    None if nobody can tell, as in a container that has only an address of its own network."""
    if ":" not in address:
        return False
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_DGRAM) as s:        # sends nothing, only tells from where it would
            s.connect((address, 9))
            own = s.getsockname()[0].split("%")[0]
    except OSError:
        return False
    if not ipaddress.ip_address(own).is_global:
        return None
    return ipaddress.ip_address(address.split("%")[0]) in ipaddress.ip_network((own, HOME), strict=False)


def _addresses(host, port, resolve, allow):
    try:
        found = resolve(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as e:
        raise FetchError(f"{host} could not be found") from e
    addresses = list(dict.fromkeys(info[4][0] for info in found))
    if not addresses:
        raise FetchError(f"{host} could not be found")
    sure = []
    for address in addresses:
        near = address not in allow and (not _public(address) or _near(address))
        if near:
            raise FetchError(f"{host} is not on the internet, so it is not fetched")
        if near is not None:
            sure.append(address)
    if not sure:
        raise FetchError(f"{host} has only an IPv6 address, and whether that is on the internet cannot be told from here, so it is not fetched")
    return sure


class _Pinned(http.client.HTTPSConnection):
    """HTTPS to a checked address, with the certificate checked for the name."""

    def __init__(self, host, address, **more):
        super().__init__(host, **more)
        self.address = address

    def connect(self):
        end = time.monotonic() + self.timeout
        sock = socket.create_connection((self.address, self.port), self.timeout)
        sock.settimeout(max(.001, end - time.monotonic()))
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


def _connected(parts, port, addresses, deadline, quiet=None):
    """A connection to the first address that answers. Each gets its share of the time that is left, and no more than `quiet`."""
    context = ssl.create_default_context() if parts.scheme == "https" else None
    for i, address in enumerate(addresses):
        left = deadline - time.monotonic()
        if left <= 0:
            break
        share = min(left / (len(addresses) - i), quiet or left)
        if context:
            connection = _Pinned(parts.hostname, address, port=port, timeout=share, context=context)
        else:
            connection = http.client.HTTPConnection(address, port, timeout=share)
        try:
            connection.connect()
        except OSError as e:
            connection.close()
            problem = e
            continue
        connection.sock.settimeout(max(.001, deadline - time.monotonic()))
        return connection
    else:
        raise FetchError(f"{parts.hostname} could not be reached") from problem
    raise FetchError(f"{parts.hostname} took too long")


def _cut(sock, late):
    """Ends the connection under whoever still waits for it."""
    late.set()
    try:
        socket.socket.shutdown(sock, socket.SHUT_RDWR)       # not the one of SSLSocket, which is not for another thread
    except OSError:
        pass


def _take(url, receive, *, limit, headers, timeout, resolve, allow, quiet=None):
    """Gives what is at `url` to `receive`, piece by piece, and returns its content type. `quiet`: how long connecting or one piece may take."""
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
        addresses = _addresses(parts.hostname, port, resolve, allow)
        path = parts.path or "/"
        if parts.query:
            path += "?" + parts.query
        connection = _connected(parts, port, addresses, deadline, quiet)
        if quiet:
            connection.sock.settimeout(min(quiet, max(.001, deadline - time.monotonic())))
        late = threading.Event()
        cut = threading.Timer(max(0, deadline - time.monotonic()), _cut, [connection.sock, late])      # for headers that never end
        cut.daemon = True
        cut.start()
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
            size = 0
            while chunk := answer.read1(min(65536, limit + 1 - size)):      # what has come, not a full chunk
                size += len(chunk)
                if size > limit:
                    break
                receive(chunk)
                if time.monotonic() > deadline:
                    raise FetchError(f"{parts.hostname} took too long")
            if late.is_set():       # cut, so there can be more
                raise FetchError(f"{parts.hostname} took too long")
            if size > limit:
                raise FetchError(f"This is larger than {limit // 1024 ** 2} MB")
            return answer.getheader("Content-Type", "")
        except (OSError, http.client.HTTPException) as e:
            raise FetchError(f"{parts.hostname} {'took too long' if late.is_set() or isinstance(e, TimeoutError) else 'could not be reached'}") from e
        finally:
            cut.cancel()
            connection.close()
    raise FetchError("Too many redirects")


def get(url, *, limit=LIMIT, headers=None, timeout=10, resolve=socket.getaddrinfo, allow=frozenset()):
    """The body and content type at `url`. `allow` lets tests reach addresses of their own.

    `timeout` is for the whole fetch, redirects included, so a server sending a byte now and then cannot hold it."""
    chunks = []
    kind = _take(url, chunks.append, limit=limit, headers=headers, timeout=timeout, resolve=resolve, allow=allow)
    return b"".join(chunks), kind


def download(url, to, *, size, sha256, told=lambda done: None, stopping=lambda: False, timeout=3600, resolve=socket.getaddrinfo, allow=frozenset()):
    """Writes the file at `url` to `to` as it comes. It gets its name only if it is this one, and else nothing stays. `told` hears how much is there."""
    part, seen, done = to.with_name(to.name + ".part"), hashlib.sha256(), 0
    try:
        with open(part, "wb") as out:
            def receive(chunk):
                nonlocal done
                if stopping():
                    raise Stopped("The download was stopped")
                try:
                    out.write(chunk)
                except OSError as e:        # or it would look like one of the connection
                    raise _unwritten(e) from e
                seen.update(chunk)
                done += len(chunk)
                told(done)
            _take(url, receive, limit=size, headers=None, timeout=timeout, resolve=resolve, allow=allow, quiet=QUIET)
        if done < size:
            raise FetchError("The download ended before its end")
        if seen.hexdigest() != sha256:
            raise FetchError("What came is not the file that was expected")
        os.replace(part, to)
    except OSError as e:
        raise _unwritten(e) from e
    finally:
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass


def _unwritten(e):
    return FetchError(f"The file could not be written: {e.strerror or e}")


def picture(url):
    """The picture at `url`, as a JPEG the right way up."""
    data, _ = get(url)
    try:
        return as_picture(data)
    except ArchiveError as e:
        raise FetchError(str(e)) from e
