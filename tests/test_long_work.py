"""Work that takes long or much memory: it is done once, has an end, and leaves room for others."""
import io
import json
import time
import zipfile
from types import SimpleNamespace

import numpy as np
import pytest
from epubs import epub
from helpers import article, comic, held, make_comic, rows, send, sign_in, with_info
from PIL import Image

from panelglide import archive, contents, exchange, fetch, lists, people, scan as scanning, store as stored, uploads
from panelglide.archive import ArchiveError, decode
from panelglide.busy import COPIES
from panelglide.exchange import Exchange
from panelglide.fetch import FetchError
from panelglide.libraries import Folders
from panelglide.match import _result
from panelglide.pages import DECODING, LARGE_ONES
from panelglide.scan import scan
from panelglide.uploads import Problem


def saved(im, **more):
    out = io.BytesIO()
    im.save(out, "PNG", **more)
    return out.getvalue()


def test_transparent_pictures_look_the_same_and_take_less_memory(monkeypatch):
    see = np.random.default_rng(1).integers(0, 256, (700, 40, 4), np.uint8)
    im = Image.fromarray(see, "RGBA")
    wanted = np.asarray(Image.alpha_composite(Image.new("RGBA", im.size, "white"), im).convert("RGB"))
    made, real = [], Image.new
    with monkeypatch.context() as m:
        m.setattr(archive.Image, "new", lambda mode, size, *more: made.append(size[1]) or real(mode, size, *more))
        shown = decode(saved(im))
    assert (shown == wanted).all() and max(made) <= archive.STRIP
    few = im.convert("RGB").quantize(20)
    shown = few.copy()
    shown.info["transparency"] = 3
    assert (decode(saved(few, transparency=3)) == np.asarray(Image.alpha_composite(Image.new("RGBA", im.size, "white"), shown.convert("RGBA")).convert("RGB"))).all()
    assert decode(saved(Image.new("LA", (30, 600), (0, 0)))).min() == 255


def test_places_in_a_book_with_very_many_entries(tmp_path, monkeypatch):
    path = tmp_path / "x.epub"
    epub(path, {"a.xhtml": "".join(f'<p id="n{n}">A paragraph.</p>' for n in range(3000))})
    entries = [{"title": str(n), "chapter": 0, "to": f"n{n}"} for n in range(3000)]
    some = [{"title": f"p{n}", "chapter": 0, "to": "", "panel": n} for n in range(1, 3000, 7)]
    sizes = [100] + [1] * 300_000
    monkeypatch.setattr(contents, "contents", lambda *_: {"sizes": sizes, "contents": entries})
    spots = [(0, n, n) for n in range(2900)]
    began = time.perf_counter()
    found = contents.whereabouts(path, None, spots)["places"]
    assert time.perf_counter() - began < 3
    assert [p["entry"] for p in found] == sorted(p["entry"] for p in found) and found[-1]["entry"] > 2800
    monkeypatch.setattr(contents, "contents", lambda *_: {"sizes": sizes, "contents": some})
    assert [p["title"] for p in contents.whereabouts(path, None, [(0, 0, 0), (0, 1, 1), (0, 8, 14), (0, 15, 15)])["places"]] == ["", "p1", "p8", "p15"]


def file_with(**more):
    page = {"width": 9, "height": 9, "mode": "full"}
    return {"format": "panelglide-panels", "version": 1, "pages": [page], **more}


def test_a_file_with_panels_with_too_much_in_it(monkeypatch):
    exchange._read(json.dumps(file_with()).encode())
    monkeypatch.setattr(exchange, "MAX_PARTS", 1000)
    monkeypatch.setattr(exchange.Version, "model_validate_json", lambda data: pytest.fail("it was parsed"))
    for much in ([[]] * 1100, [{}] * 1100, {str(n): 0 for n in range(1100)}):
        with pytest.raises(Problem):
            exchange._read(json.dumps(file_with(else_=much)).encode())


def test_the_first_bad_page_is_enough():
    with pytest.raises(exchange.ValidationError) as e:
        exchange.Shared.model_validate(file_with(pages=[{}] * 500))
    assert e.value.error_count() < 10


@pytest.fixture
def pages(store, tmp_path, monkeypatch):
    """An importer that notes each page it opens."""
    make_comic(tmp_path / "comics" / "x.cbz", 6)
    scan(store, tmp_path)
    one = Exchange(store, Folders(tmp_path))
    one.comic, one.opened, real = next(iter(store.comic(r["id"]) for r in rows(store).values())), [], exchange.read_page

    def read(path, name, *_):
        one.opened.append(name)
        return real(path, name)
    monkeypatch.setattr(exchange, "read_page", read)
    return one


NAMES = [f"{n}.png" for n in range(6)]


def test_shapes_are_looked_at_again_with_another_limit(pages, store, monkeypatch):
    real = exchange.read_page
    monkeypatch.setattr(exchange, "read_page", lambda path, name, pixels: real(path, name) if pixels > 100_000_000 else (_ for _ in ()).throw(ArchiveError("page too large")))
    assert pages.shapes(pages.comic, ["0.png"]) == {"0.png": (0, 0)}
    store.set("largest_page", 200)
    assert pages.shapes(pages.comic, ["0.png"]) == {"0.png": (900, 1200)}


def test_shapes_of_pages_are_kept_between_tries(pages):
    first = pages.shapes(pages.comic, NAMES)
    assert first == pages.shapes(pages.comic, NAMES) and set(first.values()) == {(900, 1200)} and pages.opened == NAMES


def test_pages_that_cannot_be_read_have_an_end(pages, monkeypatch):
    now = [0]

    def slow(path, name, *_):
        pages.opened.append(name)
        now[0] += 40
        raise ArchiveError("damaged")
    monkeypatch.setattr(exchange, "read_page", slow)
    monkeypatch.setattr(exchange.time, "monotonic", lambda: now[0])
    with pytest.raises(exchange.Damaged):
        pages.shapes(pages.comic, NAMES)
    assert not pages.fits(pages.comic, [SimpleNamespace(width=900, height=1200)] * 6)      # not suggested, instead of an error
    pages.opened = pages.opened[:2]
    assert set(pages.shapes(pages.comic, NAMES[:2]).values()) == {(0, 0)} and len(pages.opened) == 2


def test_slow_pages_that_can_be_read_are_all_read(pages, monkeypatch):
    now = [0]

    def slow(path, name, *_, real=exchange.read_page):
        now[0] += 400
        return real(path, name)
    monkeypatch.setattr(exchange, "read_page", slow)
    monkeypatch.setattr(exchange.time, "monotonic", lambda: now[0])
    assert set(pages.shapes(pages.comic, NAMES).values()) == {(900, 1200)}


def test_pages_on_a_share_that_is_away_are_tried_again(pages, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(exchange, "there", lambda path: False)
        m.setattr(exchange, "shape", lambda data: (_ for _ in ()).throw(ArchiveError("7-Zip failed")))
        assert set(pages.shapes(pages.comic, NAMES).values()) == {(0, 0)}
    assert set(pages.shapes(pages.comic, NAMES).values()) == {(900, 1200)}


def test_a_list_that_names_one_title_very_often(store, monkeypatch):
    asked = []
    monkeypatch.setattr(lists.Titles, "_find", lambda self, entry, real=lists.Titles._find: asked.append(1) or real(self, entry))
    with store.db() as db:
        titles = lists.Titles(db, {"id": "admin"} | {k: 1 for k in ("admin",)})
        entry = {"series": "Saga", "number": "1", "volume": "", "year": ""}
        assert {titles.find(entry)[0] for _ in range(50)} == {"missing"} and len(asked) == 1
        titles.find({**entry, "year": "2001"})
    assert len(asked) == 2


@pytest.mark.parametrize("said", ["damaged", ""])
def test_a_comicinfo_that_cannot_be_read_is_tried_once(store, tmp_path, monkeypatch, caplog, said):
    with_info(tmp_path / "comics" / "x.cbz", "<ComicInfo><Title>X</Title></ComicInfo>")
    asked, trouble = [], [ArchiveError(said)]

    def read(path, real=scanning.read_comicinfo):
        asked.append(path)
        if trouble:
            raise trouble[0]
        return real(path)
    monkeypatch.setattr(scanning, "read_comicinfo", read)
    for _ in range(3):
        scan(store, tmp_path)
    assert len(asked) == 1 and [m for m in caplog.messages if "no ComicInfo.xml" in m] == [f"no ComicInfo.xml read from x.cbz: {said or 'ArchiveError'}"]
    later = time.monotonic() + scanning.AGAIN + 1
    monkeypatch.setattr(scanning, "time", SimpleNamespace(time=time.time, monotonic=lambda: later))
    trouble[:] = [OSError("away")]      # a share, which can come back
    for _ in range(2):
        scan(store, tmp_path)
    assert len(asked) == 3
    with monkeypatch.context() as m:
        m.setattr(scanning, "there", lambda path: False)
        trouble[:] = [ArchiveError("7-Zip failed")]     # as it says of a RAR file on such a share
        for _ in range(2):
            scan(store, tmp_path)
    assert len(asked) == 5
    trouble.clear()
    scan(store, tmp_path)
    assert "X" in rows(store)


def test_long_lists_have_a_line_that_ends(client, monkeypatch):
    sign_in(client)
    monkeypatch.setattr(stored.LISTING, "wait", .1)
    end = held(stored.LISTING, 1)
    try:
        assert client.get("/api/comics").status_code == 429
    finally:
        end()
    assert client.get("/api/comics").status_code == 200


def test_copies_with_details_have_a_limit(client, store, monkeypatch):
    sign_in(client)
    monkeypatch.setattr(COPIES, "wait", .1)
    key = next(iter(rows(store).values()))["id"]
    end = held(COPIES, 4)
    try:
        assert client.get(f"/api/comics/{key}/file", params={"details": True, "look": True}).status_code == 429
        assert client.get(f"/api/comics/{key}/file").status_code == 200
    finally:
        end()
    assert client.get(f"/api/comics/{key}/file", params={"details": True, "look": True}).status_code == 204


def test_reading_the_first_page_of_an_upload_takes_no_turn(uploads_client, monkeypatch):
    free = []

    def read(path, name, *_, real=uploads.read_page):
        free.append(DECODING.free._value)
        return real(path, name)
    monkeypatch.setattr(uploads, "read_page", read)
    assert send(uploads_client, "x.cbz", comic(3)).status_code == 200 and free == [2]


def test_a_very_large_first_page_of_an_upload_waits_for_other_large_ones(uploads_client, monkeypatch):
    def comic_of(size):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z, z.open("0.png", "w") as f:
            Image.new("1", size).save(f, "PNG")
        return out.getvalue()
    assert send(uploads_client, "large.cbz", comic_of((10_100, 10_000))).status_code == 422
    assert uploads_client.put("/api/largest-page", json={"megapixels": 125}).status_code == 204
    monkeypatch.setattr(LARGE_ONES, "wait", .1)
    end = held(LARGE_ONES, 1)
    try:
        assert send(uploads_client, "large.cbz", comic_of((10_100, 10_000))).status_code == 429
        assert send(uploads_client, "small.cbz", comic_of((1000, 1000))).status_code == 200
    finally:
        end()


# --- what comes from the internet ---

def test_texts_of_a_provider_are_cut_and_can_be_stored():
    found = _result("google", 1, title="a" * 9000, series={"x": 1}, publisher="half \ud800 letter", description="b\udfff", authors=["A" * 9000, None, 5, ["x"]],
                    genres=["x"] * 5000, roles=[["B" * 9000, "Writer"], [None, "Writer"]])
    assert len(found["title"]) == 500 and found["series"] == "" and found["publisher"] == "half ? letter"
    assert [len(a) for a in found["authors"]] == [500, 1] and len(found["genres"]) == 1000 and [len(n) for n, _ in found["roles"]] == [500]
    json.dumps(found, ensure_ascii=False).encode()


def test_choosing_an_author_waits_for_no_search(store):
    one = people.People(store, get=lambda *a, **k: (b"{}", ""), wait=0)
    one.turn(True)
    for _ in range(people.ASKING):
        one._asking.acquire()
    with pytest.raises(people.Busy):
        one._again("wikipedia", "7")


def test_an_article_with_an_odd_title(store):
    one = people.People(store, wait=0)
    one._pages = lambda *a, **k: [article(7, "A" + "(" * 60_000)]
    began = time.perf_counter()
    one._wikipedia([], "A")
    assert time.perf_counter() - began < 1


def v6(own):
    class Socket:
        def __init__(self, *_):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def connect(self, address):
            pass

        def getsockname(self):
            return own, 9, 0, 0
    return Socket


def test_an_address_that_may_be_at_home(monkeypatch):
    far, old = "2606:4700::1", "93.184.216.34"
    resolve = lambda *found: lambda *a, **k: [(None, None, None, "", (address, 80)) for address in found]
    monkeypatch.setattr(fetch.socket, "socket", v6("fd00::5"))      # a container's own network, which says nothing of the one at home
    assert fetch._addresses("x.test", 80, resolve(far, old), ()) == [old]
    with pytest.raises(FetchError, match="IPv6"):
        fetch._addresses("x.test", 80, resolve(far), ())
    monkeypatch.setattr(fetch.socket, "socket", v6("2a00:1:2:3::5"))
    assert fetch._addresses("x.test", 80, resolve(far, old), ()) == [far, old]
    with pytest.raises(FetchError, match="not on the internet"):
        fetch._addresses("x.test", 80, resolve("2a00:1:2:9::1", old), ())
