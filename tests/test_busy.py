"""How much one request, or one file, can keep the server busy, so that there is always room for others."""
import threading
import time
import zipfile

import numpy as np
import pytest
from epubs import book, epub
from helpers import Detector, held, make_comic, sign_in
from PIL import Image
from pydantic import ValidationError

from panelglide import archive, busy, carry, catalog, chapters, contents, epub as module, exports, fetch, lists, match, pages, worker, xmls
from panelglide.archive import ArchiveError, list_pages, read_comicinfo
from panelglide.busy import FETCHING, PICTURES, READING, Busy, NotKept, Room, Turns
from panelglide.catalog import Catalog
from panelglide.epub import opened
from panelglide.exchange import About
from panelglide.guard import Measured
from panelglide.pages import PageCache, page_names
from panelglide.scan import scan
from panelglide.xmls import TooMuch, parsed

SAID = {"title": "A", "authors": [], "roles": [], "series": "", "series_index": None, "publisher": "", "year": None, "description": "", "language": "", "isbn": "",
        "genres": [], "labels": [], "characters": [], "teams": [], "arcs": [], "stars": None}


# --- what a file can hold ---

def many(path, files=3000):
    with zipfile.ZipFile(path, "w") as z:
        for n in range(files):
            z.writestr(f"{n}.txt", b"")
    return path


def test_a_zip_with_a_list_of_files_that_is_too_long(tmp_path, monkeypatch):
    path = many(tmp_path / "x.cbz")
    assert list_pages(path) == [] and carry.added(path, {"a": b"x"})
    monkeypatch.setattr(archive, "MAX_DIRECTORY", 100_000)
    monkeypatch.setattr(carry, "MAX_DIRECTORY", 100_000)
    for read in (list_pages, read_comicinfo):
        with pytest.raises(ArchiveError, match="too many files"):
            read(path)
    assert carry.added(path, {"a": b"x"}) is None


def test_a_large_file_with_a_short_list_is_read(tmp_path, monkeypatch):
    monkeypatch.setattr(archive, "MAX_DIRECTORY", 100_000)
    with zipfile.ZipFile(tmp_path / "x.cbz", "w") as z:
        z.writestr("0.jpg", b"x" * 1_000_000)
    assert len(archive.read_page(tmp_path / "x.cbz", "0.jpg")) == 1_000_000


def test_xml_with_too_many_elements():
    assert len(parsed(b"<a>" + b"<b c='1'/>" * 50_000 + b"</a>")) == 50_000
    for much in (b"<b/>" * xmls.MOST_PARTS, b"<b " + b" ".join(b"a%d=''" % n for n in range(xmls.MOST_PARTS)) + b"/>"):
        with pytest.raises(TooMuch):
            parsed(b"<a>" + much + b"</a>")
    with pytest.raises(ValueError, match="not a reading list"):
        lists.read(b"<ReadingList><Books>" + b"<Book/>" * xmls.MOST_PARTS + b"</Books></ReadingList>")


def test_details_that_are_too_large_to_be_changed(tmp_path, monkeypatch):
    path = tmp_path / "x.cbz"
    make_comic(path)
    (tmp_path / "metadata.opf").write_bytes(b'<package xmlns="http://www.idpf.org/2007/opf"><metadata/>' + b"<x/>" * 500 + b"</package>")
    with zipfile.ZipFile(path, "a") as z:
        z.writestr("ComicInfo.xml", "<ComicInfo>" + "<Tag/>" * 500 + "</ComicInfo>")
    assert carry.copy(path, SAID, own=True)[0] == "x.cbz"
    monkeypatch.setattr(carry, "MOST_PARTS", 400)
    name, _, pieces = carry.copy(path, SAID, own=True)      # the file as it is, with the details beside it
    (tmp_path / "copy.zip").write_bytes(b"".join(pieces))
    with zipfile.ZipFile(tmp_path / "copy.zip") as z:
        assert name == "x.zip" and z.read("x.cbz") == path.read_bytes() and b"<x/>" not in z.read("metadata.opf")


def test_long_names_in_a_file_with_panels():
    assert About(authors=["a" * 1000]).authors
    with pytest.raises(ValidationError):
        About(authors=["a" * 1001])


# --- books ---

def test_a_chapter_with_too_many_tags(tmp_path, monkeypatch):
    path = epub(tmp_path / "x.epub", {"a.xhtml": "<p>One</p>" * 20})
    assert chapters.chapter(path, 0, "").count("<p") == 20
    monkeypatch.setattr(chapters, "MOST_TAGS", 10)
    with pytest.raises(ArchiveError, match="too many parts"):
        chapters.chapter(path, 0, "")


def test_contents_are_read_once_until_the_file_changes(tmp_path, monkeypatch):
    read, real = [], chapters.opened
    monkeypatch.setattr(chapters, "opened", lambda path: read.append(path) or real(path))
    path = book(tmp_path / "x.epub", 3)
    first = chapters.contents(path)
    first["contents"].clear()
    first["sizes"].clear()
    assert len(chapters.contents(path)["contents"]) == len(chapters.contents(path)["sizes"]) == 3 and len(read) == 1
    book(path, 5)
    assert len(chapters.contents(path)["contents"]) == 5


def test_the_cover_of_a_book_is_looked_for_in_a_limited_text(tmp_path, monkeypatch):
    path = epub(tmp_path / "x.epub", {"a.xhtml": "<p>Long</p>" * 50, "b.xhtml": "<p>Long</p>" * 50})
    seen, real = [], module.Epub.seen
    monkeypatch.setattr(module.Epub, "seen", lambda self, name: seen.append(name) or real(self, name))
    with opened(path) as one:
        assert one.cover() is None and len(seen) == 2
        monkeypatch.setattr(module, "MAX_DOCUMENT", 1000)
        assert one.cover() is None and len(seen) == 3


def test_notes_of_very_many_books_have_one_limit(books_client, monkeypatch):
    key = next(c["id"] for c in books_client.get("/api/comics").json() if c["title"] == "Novel")
    assert books_client.put(f"/api/comics/{key}/bookmarks/1/0", json={"note": "Good"}).status_code == 204
    text = books_client.get("/api/notes").text
    assert "Good" in text
    asked, real = [], exports.whereabouts
    monkeypatch.setattr(exports, "whereabouts", lambda *a: asked.append(a[-1]) or real(*a))
    books_client.get("/api/notes")
    monkeypatch.setattr(exports, "MOST_READ", 0)
    text = books_client.get("/api/notes").text
    assert len(asked) == 1 and asked[0] <= contents.MAX_BOOK and "## Part 2" in text and "Good" in text


def test_a_place_is_kept_also_when_too_many_books_are_read(books_client, monkeypatch):
    monkeypatch.setattr(READING, "wait", .05)
    key = next(c["id"] for c in books_client.get("/api/comics").json() if c["title"] == "Novel")
    end = held(READING, 4)
    try:
        assert books_client.put(f"/api/comics/{key}/place", json={"page": 1, "panel": 2}).status_code == 204
    finally:
        end()
    place = next(c for c in books_client.get("/api/comics").json() if c["id"] == key)["place"]
    assert (place["page"], place["panel"]) == (1, 2)


# --- files that cannot be read ---

def test_a_file_that_cannot_be_opened_is_not_tried_again_at_once(tmp_path, monkeypatch):
    path, tried = tmp_path / "bad.cbz", []
    path.write_bytes(b"PK\x03\x04" + b"x" * 100)
    monkeypatch.setattr(pages, "list_pages", lambda p: tried.append(p) or list_pages(p))
    comic = {"size": 104, "mtime": 1, "fingerprint": "f"}
    for _ in range(3):
        with pytest.raises(ArchiveError):
            page_names(path, comic)
    assert len(tried) == 1
    monkeypatch.setattr(pages.time, "monotonic", lambda now=time.monotonic(): now + pages.AT_LEAST + 5)
    with pytest.raises(ArchiveError):
        page_names(path, comic)
    assert len(tried) == 2
    make_comic(path)
    assert len(page_names(path, {**comic, "size": path.stat().st_size})) == 2       # another file


def test_a_folder_that_is_away_is_tried_again(tmp_path):
    comic = {"size": 1, "mtime": 1, "fingerprint": "f"}
    with pytest.raises(OSError):
        page_names(tmp_path / "x.cbz", comic)
    make_comic(tmp_path / "x.cbz")
    assert len(page_names(tmp_path / "x.cbz", comic)) == 2


def test_a_page_that_cannot_be_read_is_not_tried_again_at_once(tmp_path, monkeypatch):
    make_comic(tmp_path / "x.cbz", pages=2, bad=0)
    stat, tried, real = (tmp_path / "x.cbz").stat(), [], pages.read_page
    monkeypatch.setattr(pages, "read_page", lambda path, name, *_: tried.append(name) or real(path, name))
    comic, cache = {"id": "a", "size": stat.st_size, "mtime": int(stat.st_mtime), "fingerprint": "f" * 40}, PageCache(tmp_path / "cache", 10 ** 9)
    for _ in range(3):
        with pytest.raises(ArchiveError):
            cache.get(tmp_path / "x.cbz", comic, 0, 400)
    assert len(tried) == 1 and cache.get(tmp_path / "x.cbz", comic, 1, 400)


# --- when a lot is going on ---

def test_turns():
    turns = Turns(1, .05, 1)
    end = held(turns, 1)
    with pytest.raises(Busy):
        with turns.turn():
            pass
    turns.wait = 10
    got = threading.Thread(target=lambda: turns.turn().__enter__())
    got.start()
    while turns.waiting._value:
        time.sleep(.01)
    began = time.monotonic()
    with pytest.raises(Busy):       # one waits already
        with turns.turn():
            pass
    assert time.monotonic() - began < 5
    end()
    got.join(10)
    assert not got.is_alive()


def test_one_comic_does_not_take_all_places_for_pages(tmp_path, monkeypatch):
    monkeypatch.setattr(pages, "PATIENCE", .05)
    cache = PageCache(tmp_path / "cache", 10 ** 9)
    with cache._slot("a"), cache._slot("a"), cache._slot("a"):
        with pytest.raises(Busy):
            with cache._slot("a"):
                pass
        with cache._slot("b"):
            with pytest.raises(Busy):
                with cache._slot("c"):
                    pass
    with cache._slot("a"):
        pass
    assert not cache.doing


def scans(path, size):
    """Two comics of one page."""
    found = []
    for name in "ab":
        file = path / f"{name}.cbz"
        with zipfile.ZipFile(file, "w") as z, z.open("0.png", "w") as f:
            Image.new("1", size).save(f, "PNG")
        found.append((file, {"id": name, "size": file.stat().st_size, "mtime": int(file.stat().st_mtime), "fingerprint": name * 40}))
    return found


@pytest.mark.parametrize("size, most", [((10_100, 10_000), 1), ((1000, 1000), 2)])
def test_very_large_pages_are_made_one_at_a_time(tmp_path, monkeypatch, size, most):
    cache, now, seen = PageCache(tmp_path / "cache", 10 ** 9, lambda: 125_000_000), [], []
    def decode(data, most):
        now.append(1)
        time.sleep(.3)
        seen.append(len(now))
        now.pop()
        return np.zeros((10, 10, 3), np.uint8)
    monkeypatch.setattr(pages, "decode", decode)
    both = [threading.Thread(target=cache.get, args=(file, comic, 0, 400)) for file, comic in scans(tmp_path, size)]
    for one in both:
        one.start()
    for one in both:
        one.join(30)
    assert len(seen) == 2 and max(seen) == most


def test_a_very_large_page_that_waits_too_long_can_be_asked_again(tmp_path, monkeypatch):
    monkeypatch.setattr(pages.LARGE_ONES, "wait", .05)
    cache, (file, comic) = PageCache(tmp_path / "cache", 10 ** 9, lambda: 125_000_000), scans(tmp_path, (10_100, 10_000))[0]
    end = held(pages.LARGE_ONES, 1)
    with pytest.raises(Busy):
        cache.get(file, comic, 0, 400)
    end()
    assert cache.get(file, comic, 0, 400)


def test_very_large_pages_that_wait_hold_up_no_others(tmp_path, monkeypatch):
    monkeypatch.setattr(pages, "PATIENCE", .5)
    (tmp_path / "large").mkdir()
    large, other = scans(tmp_path / "large", (10_100, 10_000)), scans(tmp_path, (1000, 1000))[0]
    other[1]["id"] = "c"
    cache, read, real = PageCache(tmp_path / "cache", 10 ** 9, lambda: 125_000_000), [], pages.read_page
    monkeypatch.setattr(pages, "read_page", lambda path, name, pixels: read.append(pixels) or real(path, name, pixels))
    end = held(pages.LARGE_ONES, 1)
    waiting = [threading.Thread(target=cache.get, args=(*large[n], 0, width)) for n, width in ((0, 400), (0, 800), (1, 400))]
    for one in waiting:
        one.start()
    while pages.LARGE_ONES.waiting._value:
        time.sleep(.01)
    assert not cache.doing and set(read) == {100_000_000}       # nor is any read with the higher limit before its turn
    assert cache.get(*other, 0, 400)
    with pytest.raises(Busy):       # enough wait
        cache.get(*large[1], 0, 800)
    end()
    for one in waiting:
        one.join(30)
    assert read.count(125_000_000) == 3


def test_a_page_is_read_as_soon_as_the_limit_allows_it(tmp_path):
    limit = [100_000_000]
    cache, (file, comic) = PageCache(tmp_path / "cache", 10 ** 9, lambda: limit[0]), scans(tmp_path, (10_100, 10_000))[0]
    with pytest.raises(ArchiveError, match="too many pixels"):
        cache.get(file, comic, 0, 400)
    limit[0] = 125_000_000
    assert cache.get(file, comic, 0, 400)


def test_a_busy_server_says_so(client, store, monkeypatch):
    sign_in(client)
    def busy(*_):
        raise Busy("The server is busy. Try again in a moment")
    key = client.get("/api/comics").json()[0]["id"]
    monkeypatch.setattr(PageCache, "get", busy)
    r = client.get(f"/api/comics/{key}/pages/0")
    assert r.status_code == 429 and r.json() == {"detail": "The server is busy. Try again in a moment"}
    made = store.add_key("admin", "app", None)["key"]
    r = client.get(f"/api/v1/comics/{key}/pages/0", headers={"Authorization": f"Bearer {made}"})
    assert r.status_code == 429 and r.headers["content-type"] == "application/problem+json" and "busy" in r.json()["detail"]


def test_those_who_wait_take_no_threads():
    import asyncio
    room, go, inside = Room(2, 10), threading.Event(), []

    def slow(n):
        inside.append(n)
        go.wait(10)
        return n

    async def all_of_them():
        waiting = [asyncio.create_task(room.work(slow)(n)) for n in range(60)]
        while len(inside) < 2:
            await asyncio.sleep(.01)
        await asyncio.sleep(.1)
        assert len(inside) == 2 and await asyncio.wait_for(asyncio.to_thread(lambda: "free"), 5) == "free"
        room.wait = .05
        with pytest.raises(Busy):
            await room.work(slow)(99)
        go.set()
        return await asyncio.gather(*waiting)
    assert asyncio.run(all_of_them()) == list(range(60)) and 99 not in inside


def test_many_searches_at_a_provider_at_once():
    providers = match.Providers()
    end_all, there = threading.Event(), threading.Barrier(match.ASKING + 1)

    def slow():
        there.wait(10)
        end_all.wait(10)
    threads = [threading.Thread(target=providers.ask, args=(slow,)) for _ in range(match.ASKING)]
    for t in threads:
        t.start()
    there.wait(10)
    with pytest.raises(match.Busy):
        providers.ask(slow)
    end_all.set()
    for t in threads:
        t.join(10)
    assert providers.ask(lambda: "again") == "again"


def test_many_pictures_from_the_internet_at_once(client, monkeypatch):
    sign_in(client)
    monkeypatch.setattr(FETCHING, "wait", .05)
    monkeypatch.setattr(fetch, "picture", lambda url: b"x")
    ask = lambda: client.post("/api/pictures", json={"url": "https://a.example/x.jpg"}).status_code
    end = held(FETCHING, 4)
    try:
        assert ask() == 429
    finally:
        end()
    assert ask() == 200


def test_an_upload_that_is_asked_about_very_often(uploads_client):
    c = uploads_client
    key = c.post("/api/uploads", json={"library": "uploads", "name": "a.cbz", "size": 5}).json()["id"]
    uploads = next(cell.cell_contents for r in c.app.routes if getattr(r, "path", "") == "/api/uploads/{upload_id}/finish" for cell in r.endpoint.__closure__ if hasattr(cell.cell_contents, "locks"))
    lock = uploads._lock(key)
    lock.wait = .05
    end = held(lock, 1)
    try:
        assert c.post(f"/api/uploads/{key}/finish").status_code == 429 and c.delete(f"/api/uploads/{key}").status_code == 429
    finally:
        end()
    assert c.delete(f"/api/uploads/{key}").status_code == 204


# --- one comic, one request ---

def test_a_comic_whose_pages_take_too_long(store, library, monkeypatch):
    scan(store, library.parent)
    store.set_finding(True)
    comic, tried = store.claim(), []

    def slow(path, name, *_):
        tried.append(name)
        raise ArchiveError("7-Zip failed")
    monkeypatch.setattr(worker, "list_pages", lambda path: [f"{n}.jpg" for n in range(50)])
    monkeypatch.setattr(worker, "read_page", slow)
    monkeypatch.setattr(worker, "IN_VAIN", -1)
    worker.process(store, library.parent, comic, Detector())
    assert len(tried) <= 2 + worker.AHEAD       # of 50, with those that were read ahead
    failed = store.comic(comic["id"])
    assert failed["state"] == "failed" and "too long" in failed["error"]


@pytest.mark.parametrize("kind, path, size, status", [
    ("application/json", "/api/me/preferences", 6, 413), ("application/problem+json", "/api/me/preferences", 6, 413),
    ("application/json", "/api/details/rows", 6, 422), ("application/json", "/api/me/preferences", 1, 204)])
def test_long_json(client, kind, path, size, status):
    sign_in(client)
    body = b'{"x": "' + b"a" * (size * 1024 ** 2) + b'"}'
    assert client.put(path, content=body, headers={"Content-Type": kind}).status_code == status
    assert Measured.TEXT < Measured.MOST


def test_a_search_with_very_many_words(client, store, monkeypatch):
    done, real = [], catalog.folded
    monkeypatch.setattr(catalog, "folded", lambda text: done.append(text) or real(text))
    found = Catalog(store, None, store.user_named("admin"))
    assert found.search("good " * 500) and len(done) <= 1 + 2 + 2      # the words, each title, and its place in the order


# --- what is made and listed once ---

def in_threads(count, call, said):

    def one():
        try:
            said.append(call())
        except Exception as e:
            said.append(type(e))
    threads = [threading.Thread(target=one) for _ in range(count)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    return said


def test_many_ask_for_the_pages_of_one_file(tmp_path, monkeypatch):
    tried, comic, refused = [], {"size": 1, "mtime": 1}, []

    def slow(path):
        tried.append(path)
        if "bad" in str(path):
            until = time.monotonic() + 10
            while len(refused) < 6 and time.monotonic() < until:      # one reads, five wait
                time.sleep(.01)
            raise ArchiveError("damaged")
        return ["0.jpg"]
    monkeypatch.setattr(pages, "list_pages", slow)
    monkeypatch.setattr(pages, "WAITING", 5)
    said = in_threads(12, lambda: page_names(tmp_path / "bad.cbz", comic), refused)
    assert len(tried) == 1 and said.count(ArchiveError) == 6 and said.count(Busy) == 6
    said = in_threads(12, lambda: page_names(tmp_path / "good.cbz", comic, patient=True), [])      # work in the background is not refused
    assert len(tried) == 2 and said == [("0.jpg",)] * 12
    assert not pages._lists.doing and not pages._lists.waiting


def test_who_waits_for_a_file_gets_it_also_when_all_places_are_taken_again(tmp_path):
    lists, a = pages._Lists(), ("a", 1, 1)
    lists.doing = {a, *range(pages.LISTS - 1)}
    said = []
    waits = threading.Thread(target=lambda: said.append(lists.get(a, False)))
    waits.start()
    while not lists.waiting:
        time.sleep(.01)
    with lists.turn:
        lists.known[a] = ("0.jpg",)
        lists.doing = set(range(pages.LISTS))       # another one was faster
        lists.turn.notify_all()
    waits.join(5)
    assert said == [("0.jpg",)]


def test_files_that_failed_long_ago_do_not_pass_the_limit(tmp_path, monkeypatch):
    lists, go, there = pages._Lists(), threading.Event(), []
    monkeypatch.setattr(pages, "list_pages", lambda path: there.append(path) or go.wait(10) and ["0.jpg"])
    monkeypatch.setattr(pages, "PATIENCE", .3)
    keys = [(str(n), 1, 1) for n in range(pages.LISTS + 8)]
    for key in keys:
        lists.failed.known[key] = time.monotonic() - 1, "damaged"
    waiting = iter(keys)
    refused = []

    def one():
        try:
            lists.get(next(waiting), False)
        except Busy:
            refused.append(1)
    threads = [threading.Thread(target=one) for _ in keys]
    for thread in threads:
        thread.start()
    until = time.monotonic() + 5
    while len(refused) < 8 and time.monotonic() < until:
        time.sleep(.01)
    assert len(there) == pages.LISTS and len(refused) == 8
    go.set()
    for thread in threads:
        thread.join(10)


def test_a_failure_that_came_at_once_is_soon_tried_again(tmp_path, monkeypatch):
    failed, path = pages._Failed(), tmp_path / "folder" / "x.cbr"
    now = time.monotonic()
    monkeypatch.setattr(pages.time, "monotonic", lambda: now)
    failed.add("quick", ArchiveError(f"cannot open {path}"), path, now - .1)
    failed.add("slow", ArchiveError("7-Zip took too long"), path, now - 120)
    with pytest.raises(ArchiveError) as e:
        failed.check("quick")
    assert str(e.value) == "cannot open x.cbr"     # not the folders of the server
    now += pages.AT_LEAST + 1
    failed.check("quick")
    with pytest.raises(ArchiveError):
        failed.check("slow")
    now += pages.AGAIN
    failed.check("slow")


def test_a_picture_in_the_cache_does_not_wait(client, library, monkeypatch):
    sign_in(client)
    key = client.get("/api/comics").json()[0]["id"]
    assert client.get(f"/api/comics/{key}/pages/0").status_code == client.get(f"/api/comics/{key}/cover").status_code == 200
    monkeypatch.setattr(PICTURES, "wait", .05)
    monkeypatch.setattr(PICTURES, "most", 0)
    PICTURES.limits.clear()
    monkeypatch.setattr(pages, "_lists", pages._Lists())        # as after a restart
    monkeypatch.setattr(pages, "list_pages", lambda path: pytest.fail("the file was opened"))
    try:
        assert client.get(f"/api/comics/{key}/pages/0").status_code == client.get(f"/api/comics/{key}/cover").status_code == 200
        assert client.get(f"/api/comics/{key}/pages/1").status_code == 429
    finally:
        PICTURES.limits.clear()


def test_what_is_not_kept_is_made_afterwards():
    import asyncio
    asked = []

    def cover():
        asked.append(busy.ONLY_KEPT.get())
        if busy.ONLY_KEPT.get():
            raise NotKept
        return "made"
    assert asyncio.run(Room(1, 1).pictures(cover)()) == "made" and asked == [True, False] and not busy.ONLY_KEPT.get()


def test_pictures_beside_a_comic_have_the_same_limit(client):
    ends = {r.path: r.endpoint for r in client.app.routes if hasattr(r, "endpoint")}
    import inspect
    for path in ("/api/comics/{comic_id}/pages/{number}", "/api/comics/{comic_id}/cover", "/api/comics/{comic_id}/files/{name}/picture"):
        assert inspect.iscoroutinefunction(ends[path]), path
