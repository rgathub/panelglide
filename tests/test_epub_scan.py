import os
import shutil
from pathlib import Path

import pytest
from epubs import book, comic, epub, protection
from helpers import make_comic, mount, rows
from old_databases import TWENTYTHREE

from panelglide.scan import LibraryUnavailable, scan
from panelglide.store import Store
from panelglide.worker import take

ADMIN = {"id": "admin"}
SERIES = '<dc:title>The Third</dc:title><dc:creator>Someone Else</dc:creator><dc:subject>Horror</dc:subject><meta name="calibre:series" content="Night"/><meta name="calibre:series_index" content="3"/>'


@pytest.fixture
def root(tmp_path):
    (tmp_path / "comics").mkdir()
    make_comic(tmp_path / "comics" / "one.cbz")
    return tmp_path / "comics"


@pytest.fixture
def store(tmp_path):
    return mount(Store(tmp_path / "data"))


def titles(store):
    return [r["title"] for r in store.library(ADMIN)]


def reasons(store):
    return {r["path"]: r["reason"] for r in store.left_out("main")}


def test_comics_and_books_come_in(root, store, tmp_path):
    comic(root / "c.epub", metadata=SERIES, rtl=True)
    book(root / "b.epub", metadata="<dc:title>Novel</dc:title>")
    book(root / "p.epub", chapters=4, extra=protection("http://www.w3.org/2001/04/xmlenc#aes128-cbc"))
    (root / "x.epub").write_bytes(b"PK\3\4 nothing")
    scan(store, tmp_path)
    assert sorted(titles(store)) == ["Novel", "The Third", "one"]
    assert reasons(store) == {"p.epub": "locked", "x.epub": "broken"}
    row = rows(store)["The Third"]
    assert (row["series"], row["series_index"], row["authors"], row["direction"], row["kind"], row["state"]) == ("Night", 3, "Someone Else", "rtl", "comic", "queued")


def test_the_files_beside_it_say_it_better(root, store, tmp_path):
    (root / "Someone" / "T (1)").mkdir(parents=True)
    comic(root / "Someone" / "T (1)" / "c.epub", metadata=SERIES)
    (root / "Someone" / "T (1)" / "metadata.opf").write_text('<package xmlns="http://www.idpf.org/2007/opf"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
                                                            "<dc:title>By Calibre</dc:title></metadata></package>", "utf-8")
    scan(store, tmp_path)
    row = rows(store)["By Calibre"]
    assert (row["series"], row["authors"]) == ("Night", "Someone Else")


def test_the_series_of_an_epub_3(root, store, tmp_path):
    comic(root / "c.epub", metadata='<dc:title>T</dc:title><meta property="belongs-to-collection" id="c1">Saga</meta><meta refines="#c1" property="group-position">2</meta>')
    scan(store, tmp_path)
    assert (rows(store)["T"]["series"], rows(store)["T"]["series_index"]) == ("Saga", 2)


def test_books_are_never_looked_at_for_panels(root, store, tmp_path):
    book(root / "b.epub", metadata="<dc:title>Novel</dc:title>")
    scan(store, tmp_path)
    row = rows(store)["Novel"]
    assert (row["kind"], row["state"], row["page_count"]) == ("book", "done", 3) and reasons(store) == {}
    store.set_finding(True)
    assert take(store, tmp_path)["title"] == "one" and take(store, tmp_path) is None        # never looked at for panels
    store.retry(row["id"])
    assert store.comic(row["id"])["state"] == "done"
    assert (store.libraries()[0]["comics"], store.libraries()[0]["books"]) == (1, 1)


def test_a_person_has_the_last_word(root, store, tmp_path):
    book(root / "b.epub", metadata="<dc:title>Novel</dc:title>")
    comic(root / "c.epub", metadata="<dc:title>Art</dc:title>")
    scan(store, tmp_path)
    store.say_kind([rows(store)["Novel"]["fingerprint"]], "comic")
    scan(store, tmp_path)
    assert sorted(titles(store)) == ["Art", "Novel", "one"] and rows(store)["Novel"]["state"] == "queued"
    art = rows(store)["Art"]
    store.save_place("admin", art["id"], 7, 2)
    store.bookmark("admin", art["id"], 7, 2, "")
    store.say_kind([art["fingerprint"]], "book")
    scan(store, tmp_path)
    now = store.comic(art["id"])
    assert (now["kind"], now["state"], now["page_count"]) == ("book", "done", 10)
    assert next(r["page"] for r in store.library(ADMIN) if r["id"] == art["id"]) == 0 and store.bookmarks("admin", art["id"]) == []


def test_a_protected_one_stays_out_whatever_is_said(root, store, tmp_path):
    book(root / "p.epub", extra=protection("http://www.w3.org/2001/04/xmlenc#aes128-cbc"))
    scan(store, tmp_path)
    store.say_kind([store.left_out("main")[0]["fingerprint"]], "comic")
    scan(store, tmp_path)
    assert reasons(store) == {"p.epub": "locked"} and titles(store) == ["one"]


def test_a_comic_that_is_there_as_cbz_too_appears_once(root, store, tmp_path):
    comic(root / "Same.epub", metadata="<dc:title>Epub</dc:title>")
    scan(store, tmp_path)
    assert sorted(titles(store)) == ["Epub", "one"]
    make_comic(root / "same.cbz", colour=7)
    scan(store, tmp_path)
    assert sorted(titles(store)) == ["one", "same"] and reasons(store) == {"Same.epub": "twin"}
    (root / "same.cbz").unlink()
    scan(store, tmp_path)
    assert "Epub" in titles(store) and reasons(store) == {}


def test_a_novel_named_like_a_comic_is_not_that_comic(root, store, tmp_path):
    book(root / "one.epub", metadata="<dc:title>The novel</dc:title>")
    scan(store, tmp_path)
    assert sorted(titles(store)) == ["The novel", "one"] and reasons(store) == {}


def test_only_new_and_changed_files_are_opened(root, store, tmp_path, monkeypatch):
    book(root / "b.epub")
    comic(root / "c.epub")
    scan(store, tmp_path)
    monkeypatch.setattr("panelglide.scan.look", lambda *a: pytest.fail("opened again"))
    monkeypatch.setattr("panelglide.scan.fingerprint", lambda *a: pytest.fail("read again"))
    scan(store, tmp_path)
    monkeypatch.undo()
    comic(root / "b.epub", 12, metadata="<dc:title>Now a comic</dc:title>")
    os.utime(root / "b.epub", (1, 1))
    scan(store, tmp_path)
    assert "Now a comic" in titles(store) and reasons(store) == {}


def test_a_moved_book_keeps_its_place(root, store, tmp_path):
    book(root / "b.epub", metadata="<dc:title>Novel</dc:title>")
    scan(store, tmp_path)
    key = rows(store)["Novel"]["id"]
    store.save_place("admin", key, 1, 3)
    (root / "sub").mkdir()
    shutil.move(root / "b.epub", root / "sub" / "b.epub")
    assert scan(store, tmp_path)["moved"] == 1
    assert store.comic(key)["path"] == "sub/b.epub" and store.comic(key)["page_count"] == 3


def test_upgrade_from_20(tmp_path):
    store = Store(tmp_path)
    with store.db() as db:
        db.execute("INSERT INTO comics (id, path, size, mtime, fingerprint, title, added) VALUES ('a','a.cbz',1,2,'f','A',5)")
        for change in (*TWENTYTHREE, "ALTER TABLE progress DROP COLUMN share", "ALTER TABLE progress DROP COLUMN upto", "DROP INDEX same_file", "DROP INDEX shelved", "DROP TABLE epubs", "DROP TABLE epub_kinds", "DROP TABLE left_out", "ALTER TABLE comics DROP COLUMN kind",
                       "PRAGMA user_version=20"):
            db.execute(change)
    store = Store(tmp_path)
    assert store.comic("a")["kind"] == "comic" and store.left_out() == []
    assert (tmp_path / "panelglide-before-v42.db").is_file()


def test_a_book_named_like_a_comic_can_be_called_a_comic(root, store, tmp_path):
    book(root / "one.epub", metadata="<dc:title>The novel</dc:title>")
    scan(store, tmp_path)
    store.say_kind([rows(store)["The novel"]["fingerprint"]], "comic")
    scan(store, tmp_path)
    assert rows(store)["The novel"]["kind"] == "comic" and sorted(titles(store)) == ["The novel", "one"] and reasons(store) == {}


def test_folders_that_move_during_a_scan(root, store, tmp_path, monkeypatch):
    """As Calibre does, when it gives its folders other names."""
    for n, name in enumerate(("a", "b", "c")):
        (root / name).mkdir()
        make_comic(root / name / f"{name}.cbz", colour=60 + n)
    scan(store, tmp_path)
    make_comic(root / "a" / "new.cbz", colour=99)
    (root / "gone").mkdir()
    book(root / "gone" / "x.epub")
    real = os.walk

    def walk(top, onerror=None):
        for folder, names, files in real(top, onerror=onerror):
            yield folder, names, files
            if folder == str(root):
                (root / "b").rename(root / "z")         # it was listed, and is not there when its turn comes
            if folder == str(root / "gone"):
                shutil.rmtree(root / "gone")
    monkeypatch.setattr("panelglide.scan.os.walk", walk)
    with pytest.raises(LibraryUnavailable, match="moved while this library was scanned"):
        scan(store, tmp_path)
    monkeypatch.undo()
    assert {"new", "a", "b", "c"} <= set(titles(store)) and not any(r["missing"] for r in store.library(ADMIN)) and reasons(store) == {}
    key = rows(store)["b"]["id"]
    scan(store, tmp_path)
    assert store.comic(key)["path"] == "z/b.cbz" and sorted(titles(store)) == ["a", "b", "c", "new", "one"]


def test_a_folder_that_cannot_be_read_is_named(root, store, tmp_path, monkeypatch):
    def walk(top, onerror=None):
        onerror(PermissionError(13, "Permission denied", str(root / "Closed" / "Folder")))
        yield from ()
    monkeypatch.setattr("panelglide.scan.os.walk", walk)
    with pytest.raises(LibraryUnavailable) as e:
        scan(store, tmp_path)
    assert str(e.value) == "The folder Closed/Folder cannot be read: Permission denied. Nothing was changed"


@pytest.mark.parametrize("make", [lambda p: make_comic(p.with_suffix(".cbz"), colour=61), lambda p: book(p.with_suffix(".epub"), metadata="<dc:title>x</dc:title>")])
def test_one_seen_at_both_places_during_a_scan_is_moved(root, store, tmp_path, monkeypatch, make):
    for name in ("A", "M"):
        (root / name).mkdir()
    make(root / "A" / "x")
    scan(store, tmp_path)
    key = rows(store)["x"]["id"]
    store.save_place("admin", key, 1, 0)
    real = os.walk

    def walk(top, onerror=None):
        for folder, names, files in real(top, onerror=onerror):
            yield folder, names, files
            if folder == str(root / "A"):       # it was listed there, and is found again in M
                (root / "A").rename(root / "M" / "A2")
    monkeypatch.setattr("panelglide.scan.os.walk", walk)
    with pytest.raises(LibraryUnavailable, match="moved while"):
        scan(store, tmp_path)
    monkeypatch.undo()
    scan(store, tmp_path)
    assert sorted(titles(store)) == ["one", "x"]
    row = next(r for r in store.library(ADMIN) if r["title"] == "x")
    assert (row["id"], row["page"], row["missing"]) == (key, 1, 0) and store.comic(key)["path"].startswith("M/A2/")


def test_a_link_to_nothing_is_not_a_file_that_moved(root, store, tmp_path, monkeypatch):
    make_comic(root / "gone.cbz", colour=62)
    make_comic(root / "link.cbz", colour=63)
    scan(store, tmp_path)
    (root / "gone.cbz").unlink()
    stat, link = Path.stat, Path.is_symlink
    broken = lambda p: p.name == "link.cbz"

    def failing(self, **more):
        if broken(self):
            raise FileNotFoundError(2, "No such file", str(self))
        return stat(self, **more)
    monkeypatch.setattr(Path, "stat", failing)
    monkeypatch.setattr(Path, "is_symlink", lambda self: broken(self) or link(self))
    assert scan(store, tmp_path)["missing"] == 1


def test_forget_files_that_cannot_be_read(root, store, tmp_path):
    for name in ("a.epub", "b.epub"):
        (root / name).write_bytes(b"not a zip")
    scan(store, tmp_path)
    assert set(reasons(store)) == {"a.epub", "b.epub"}
    store.forget_left_out("main", "a.epub")
    assert set(reasons(store)) == {"b.epub"} and store.count_left_out() == {"main": 1}
    scan(store, tmp_path)
    assert set(reasons(store)) == {"b.epub"} and (root / "a.epub").is_file()        # it stays forgotten, and stays there
    (root / "a.epub").write_bytes(b"other, but still not a zip")
    scan(store, tmp_path)
    assert set(reasons(store)) == {"a.epub", "b.epub"}        # another file, so it is news
    store.forget_left_out("main", None)
    assert reasons(store) == {} and store.count_left_out() == {}
    assert (root / "a.epub").is_file() and (root / "b.epub").is_file()


def test_tiny_pictures_are_no_pages(root, store, tmp_path):
    dot = b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
    files = {f"dot{n}.jpg": dot.ljust(900, b"\0") for n in range(400)}
    epub(root / "b.epub", {"c0.xhtml": "<p>A few words of a book.</p>" + "".join(f'<img src="{name}" alt=""/>' for name in files)}, files,
         metadata="<dc:title>Novel</dc:title>")
    comic(root / "c.epub", metadata="<dc:title>Art</dc:title>")
    scan(store, tmp_path)
    assert (rows(store)["Novel"]["kind"], rows(store)["Art"]["kind"]) == ("book", "comic")
