"""Fetching pictures from the internet, never from inside the home network."""
import io
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from PIL import Image
from test_uploads import client, folders, store  # noqa: F401 (fixtures)
from test_app import library  # noqa: F401

from panelglide import fetch
from panelglide.fetch import FetchError, get


def resolving(address):
    return lambda *a, **k: [(None, None, None, "", (address, 80))]


@pytest.mark.parametrize("address", ["127.0.0.1", "10.1.2.3", "192.168.1.5", "172.16.0.9", "169.254.169.254", "::1",
                                     "fe80::1", "::ffff:10.0.0.1", "0.0.0.0", "224.0.0.1", "100.64.0.1", "fc00::1",
                                     # An IPv4 address inside an IPv6 one
                                     "64:ff9b::a00:1", "64:ff9b::c0a8:105", "64:ff9b:1::a00:1", "2002:a00:1::1", "::a00:1", "::7f00:1", "::ffff:0:a00:1", "fec0::1",
                                     "2001:0:4136:e378:8000:63bf:3fff:fdd2"])
def test_private_addresses_are_refused(address):
    with pytest.raises(FetchError, match="not on the internet"):
        get("http://example.com/x.png", resolve=resolving(address))


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://example.com/y", "javascript:1", "http://", "example.com/x"])
def test_only_web_addresses(url):
    with pytest.raises(FetchError):
        get(url)


def png():
    out = io.BytesIO()
    Image.new("RGB", (30, 40), "red").save(out, "PNG")
    return out.getvalue()


class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/away":
            self.send_response(302)
            self.send_header("Location", "http://inside.test/x.png")
            self.end_headers()
            return
        if self.path == "/other":
            self.send_response(302)
            self.send_header("Location", f"http://elsewhere.test:{self.server.server_port}/echo")
            self.end_headers()
            return
        if self.path in ("/echo", "/same"):
            if self.path == "/same":
                self.send_response(302)
                self.send_header("Location", "/echo")
                self.end_headers()
                return
            said = (self.headers.get("Authorization") or "none").encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(said)))
            self.end_headers()
            self.wfile.write(said)
            return
        if self.path == "/slow":       # a byte now and then, never quite timing out
            self.send_response(200)
            self.send_header("Content-Length", "100")
            self.end_headers()
            for _ in range(100):
                try:
                    self.wfile.write(b"x")
                    self.wfile.flush()
                except OSError:
                    return
                time.sleep(.2)
            return
        if self.path == "/drip":       # headers a byte at a time
            try:
                self.wfile.write(b"HTTP/1.1 200 OK\r\nX-Long: ")
                for _ in range(60):
                    self.wfile.write(b"x")
                    self.wfile.flush()
                    time.sleep(.1)
            except OSError:
                pass
            return
        if self.path.startswith("/r"):
            left = int(self.path[2:])
            self.send_response(302)
            self.send_header("Location", f"/r{left - 1}" if left > 1 else "/pic.png")
            self.end_headers()
            return
        body = {"/pic.png": png(), "/page.html": b"<html>hello</html>", "/big": b"x" * (21 * 1024 ** 2)}.get(self.path)
        self.send_response(200 if body else 404)
        self.send_header("Content-Length", str(len(body or b"")))
        self.end_headers()
        self.wfile.write(body or b"")

    def log_message(self, *_):
        pass


@pytest.fixture
def site():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://pictures.test:{server.server_port}"
    server.shutdown()


def hosts(host, *a, **k):
    return [(None, None, None, "", ({"pictures.test": "127.0.0.1", "elsewhere.test": "127.0.0.1", "inside.test": "10.0.0.1"}[host], 80))]


def local(url, **more):
    return get(url, resolve=hosts, allow={"127.0.0.1"}, **more)


def test_a_picture_comes_back(site):
    data, _ = local(f"{site}/pic.png")
    assert data == png()


def test_three_redirects_are_followed_but_not_four(site):
    assert local(f"{site}/r3")[0] == png()
    with pytest.raises(FetchError, match="redirect"):
        local(f"{site}/r4")


def test_a_refusal_carries_its_status(site):
    with pytest.raises(FetchError) as e:
        local(f"{site}/nothing")
    assert e.value.status == 404


def test_too_large(site):
    with pytest.raises(FetchError, match="larger than 20 MB"):
        local(f"{site}/big")


def test_a_page_is_not_a_picture(site, monkeypatch):
    monkeypatch.setattr(fetch, "get", local)
    with pytest.raises(FetchError, match="not a JPEG, PNG or WebP"):
        fetch.picture(f"{site}/page.html")
    assert fetch.picture(f"{site}/pic.png")[:3] == b"\xff\xd8\xff"     # as a JPEG


def test_a_redirect_into_the_home_network_is_refused(site):
    with pytest.raises(FetchError, match="not on the internet"):
        local(f"{site}/away")


def test_pictures_endpoint_refuses_private(client):
    answer = client.post("/api/pictures", json={"url": "http://127.0.0.1/x.png"})
    assert answer.status_code == 422 and "not on the internet" in answer.json()["detail"]


def test_pictures_endpoint_gives_the_picture(client, monkeypatch, site):
    monkeypatch.setattr(fetch, "get", local)
    answer = client.post("/api/pictures", json={"url": f"{site}/pic.png"})
    assert answer.status_code == 200 and answer.headers["content-type"] == "image/jpeg"


def test_a_password_does_not_follow_a_redirect_to_another_host(site):
    secret = {"Authorization": "Basic c2VjcmV0"}
    assert local(f"{site}/same", headers=secret)[0] == b"Basic c2VjcmV0"
    assert local(f"{site}/other", headers=secret)[0] == b"none"


def test_a_slow_answer_is_given_up_on_as_a_whole(site):
    start = time.monotonic()
    with pytest.raises(FetchError, match="too long"):
        local(f"{site}/slow", timeout=1)
    assert time.monotonic() - start < 3


@pytest.mark.parametrize("url", ["http://pictures.test:abc/", "http://[::1/", "https://exa mple.com/", "http://pictures.test/é"])
def test_a_malformed_address_is_a_plain_refusal(url):
    with pytest.raises(FetchError):
        local(url)


@pytest.mark.parametrize("address", ["93.184.215.14", "2606:4700::1111", "64:ff9b::808:808", "2002:808:808::1", "::ffff:8.8.8.8"])
def test_public_addresses_are_not_refused(address):
    assert fetch._public(address)


def several(*addresses):
    return lambda *a, **k: [(None, None, None, "", (address, 80)) for address in addresses]


def test_the_next_address_is_tried_when_one_does_not_answer(site):
    # Nothing listens on 127.0.0.2
    data, _ = get(f"{site}/pic.png", resolve=several("127.0.0.2", "127.0.0.1"), allow={"127.0.0.1", "127.0.0.2"})
    assert data == png()


def test_one_private_address_among_several_refuses_them_all(site):
    with pytest.raises(FetchError, match="not on the internet"):
        get(f"{site}/pic.png", resolve=several("127.0.0.1", "10.0.0.1"), allow={"127.0.0.1"})


def test_addresses_that_hang_share_the_time(site, monkeypatch):
    waits = []

    def hang(address, timeout=None, *a, **k):
        waits.append(timeout)
        time.sleep(timeout)
        raise TimeoutError
    monkeypatch.setattr(fetch.socket, "create_connection", hang)
    start = time.monotonic()
    with pytest.raises(FetchError, match="could not be reached"):
        get(f"{site}/pic.png", resolve=several("127.0.0.1", "127.0.0.2", "127.0.0.3"),
            allow={"127.0.0.1", "127.0.0.2", "127.0.0.3"}, timeout=.9)
    assert len(waits) == 3 and time.monotonic() - start < 1.5


def test_slow_headers_are_given_up_on_as_a_whole(site):
    start = time.monotonic()
    with pytest.raises(FetchError, match="too long"):
        local(f"{site}/drip", timeout=1)
    assert time.monotonic() - start < 2


def test_connecting_and_its_encryption_share_the_time(monkeypatch):
    silent = socket.socket()       # accepts, and never says anything
    silent.bind(("127.0.0.1", 0))
    silent.listen()
    connect = socket.create_connection

    def slowly(*a, **k):
        time.sleep(.8)
        return connect(*a, **k)
    monkeypatch.setattr(fetch.socket, "create_connection", slowly)
    start = time.monotonic()
    with pytest.raises(FetchError):
        get(f"https://pictures.test:{silent.getsockname()[1]}/x", resolve=hosts, allow={"127.0.0.1"}, timeout=1)
    assert time.monotonic() - start < 1.5
    silent.close()
