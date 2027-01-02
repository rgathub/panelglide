"""A CBZ or CBR can be a magazine: shown in whole pages, and never searched for panels."""
import shutil

import pytest
from helpers import by_title, make_comic, rows, sign_in

from panelglide import scan as scanning
from panelglide.exchange import comics_of
from panelglide.scan import scan
from panelglide.store import Store

GOOD = "Good, Vol. 1"


def say(client, key, kind):
    return client.put(f"/api/comics/{key}/kind", json={"kind": kind}).status_code


def many(client, *keys, magazine=True):
    return client.put("/api/magazines", json={"comics": keys, "magazine": magazine}).json()


@pytest.fixture
def good(client):
    sign_in(client)
    return by_title(client)[GOOD]["id"]


def finish(store, key, panels=({"x": 0, "y": 0, "w": 1, "h": .5}, {"x": 0, "y": .5, "w": 1, "h": .5})):
    """As the worker does."""
    while (comic := store.claim())["id"] != key:
        pass
    pages = [{"name": f"{n}.png", "width": 900, "height": 1200, "mode": "panels", "panels": list(panels), "reason": ""} for n in range(2)]
    assert store.finish(comic, {"schema": 1, "comic": {k: comic[k] for k in ("path", "size", "mtime", "fingerprint")}, "pages": pages})


def test_its_panels_are_never_looked_for(client, store, good):
    store.set_finding(True)
    assert say(client, good, "magazine") == 204 and by_title(client)[GOOD]["magazine"]
    claimed = []
    while one := store.claim():
        claimed.append(one["id"])
    assert claimed and good not in claimed
    assert client.post(f"/api/comics/{good}/process").status_code == 409
    store.ask(good)
    assert not store.asked(good) and store.claim() is None
    assert say(client, good, "comic") == 204 and "magazine" not in by_title(client)[GOOD]
    assert store.claim()["id"] == good


def test_one_that_is_worked_on_is_let_go(client, store, good):
    store.set_finding(True)
    while (comic := store.claim())["id"] != good:
        pass
    assert store.finds(comic)
    say(client, good, "magazine")
    assert not store.finds(comic)
    store.release(good)
    assert (store.claim() or {"id": None})["id"] != good and store.claim() is None


def test_what_was_read_and_found_stays(client, store, good):
    store.set_finding(True)
    finish(store, good)
    at = f"/api/comics/{good}"
    assert client.put(f"{at}/place", json={"page": 1, "panel": 1}).status_code == 204
    before = client.get(at).json()
    say(client, good, "magazine")
    now = client.get(at).json()
    assert now["place"] == {"page": 1, "panel": 0} and now["page_count"] == 2
    assert [(p["mode"], p["panels"], p["width"]) for p in now["pages"]] == [("full", [], 900)] * 2
    assert client.put(f"{at}/pages/0/panels", params={"version": now["version"]}, json={"mode": "full", "panels": []}).status_code == 409
    say(client, good, "comic")
    assert client.get(at).json()["pages"] == before["pages"]


def test_an_epub_is_a_comic_or_a_book_and_others_a_comic_or_a_magazine(books_client):
    there = by_title(books_client)
    epub, one = there["Epub comic"]["id"], there["one"]["id"]
    assert say(books_client, epub, "magazine") == say(books_client, one, "book") == 409
    assert say(books_client, one, "comic") == 204
    assert many(books_client, epub, one, there["Novel"]["id"]) == {"changed": 1, "left": 2}
    assert [t for t, c in by_title(books_client).items() if c.get("magazine")] == ["one"]
    assert many(books_client, one, magazine=False) == {"changed": 1, "left": 0}


def test_it_stays_one_through_scans_moves_and_a_better_file(client, store, library, good):
    say(client, good, "magazine")
    path = library / store.comic(good)["path"]

    def marked():
        scan(store, library.parent)
        return {r["id"]: r["magazine"] for r in rows(store).values() if r["fingerprint"] == store.comic(good)["fingerprint"]}
    assert marked() == {good: 1}
    (library / "elsewhere").mkdir()
    shutil.move(path, library / "elsewhere" / "other name.cbz")
    assert marked() == {good: 1} and store.comic(good)["path"] == "elsewhere/other name.cbz"
    make_comic(library / "elsewhere" / "other name.cbz", pages=5, colour=77)       # a better scan takes its name
    assert marked() == {good: 1}
    shutil.copy(library / "elsewhere" / "other name.cbz", library / "copy.cbz")
    scan(store, library.parent)
    with store.db() as db:
        both = [r[0] for r in db.execute("SELECT id FROM comics WHERE magazine=1")]
    assert len(both) == 2
    say(client, good, "comic")
    with store.db() as db:
        assert not db.execute("SELECT 1 FROM comics WHERE magazine=1").fetchone()
    scan(store, library.parent)
    assert not any(r["magazine"] for r in rows(store).values())


def test_a_failed_one_opens_and_shows_no_error(client, store, good):
    store.set_finding(True)
    while store.claim()["id"] != good:
        pass
    store.fail(good, "It did not work")
    assert client.get(f"/api/comics/{good}").json()["state"] == "failed"
    say(client, good, "magazine")
    opened = client.get(f"/api/comics/{good}").json()
    assert (opened["state"], opened["error"], opened["finding"]) == ("done", "", False) and opened["pages"]


def test_figures_about_panels_leave_it_out(client, store, good):
    def counts():
        return sum(client.get("/api/status").json()["libraries"][0]["counts"].values())
    before = counts()
    say(client, good, "magazine")
    store.know_file(store.comic(good)["fingerprint"], pages=7)
    stats = client.get("/api/stats").json()
    assert counts() == before - 1 and stats["magazines"] == 1 and stats["pages"] >= 7
    assert by_title(client)[GOOD]["page_count"] == 7


def test_the_mark_survives_an_upgrade(tmp_path):
    with Store(tmp_path).db() as db:
        db.execute("ALTER TABLE comics DROP COLUMN magazine")
        db.execute("DROP TABLE magazines")
        db.execute("ALTER TABLE libraries DROP COLUMN guided")
        db.execute("ALTER TABLE collections DROP COLUMN library")
        db.execute("PRAGMA user_version=42")
    with Store(tmp_path).db() as db:
        assert db.execute("SELECT count(*) FROM magazines").fetchone()[0] == 0 and not db.execute("SELECT magazine FROM comics").fetchall()


def test_one_that_cannot_be_read_says_so(client, store, library, good):
    """No pages at all would take the place of those that were kept on a phone."""
    say(client, good, "magazine")
    (library / store.comic(good)["path"]).write_bytes(b"broken")
    assert client.get(f"/api/comics/{good}").status_code == 422


def test_one_that_waited_to_be_found_again_has_its_panels_later(client, store, good):
    store.set_finding(True)
    finish(store, good)
    store.set_finding(False)
    client.post(f"/api/comics/{good}/process")
    assert store.comic(good)["state"] == "queued"
    say(client, good, "magazine")
    say(client, good, "comic")
    assert store.comic(good)["state"] == "done" and store.claim() is None


def test_the_check_up_does_not_offer_to_find_its_panels(client, store, good):
    store.set_finding(True)
    while store.claim()["id"] != good:
        pass
    store.fail(good, "It did not work")
    failed = lambda: [one["id"] for one in client.get("/api/checkup").json()["failed"]]
    assert failed() == [good]
    say(client, good, "magazine")
    assert failed() == []


def test_its_panels_are_not_exchanged(client, store, good):
    store.set_finding(True)
    finish(store, good)
    me = store.user(client.get("/api/me").json()["id"])
    assert good in [c["id"] for c in comics_of(store, me)]
    say(client, good, "magazine")
    assert good not in [c["id"] for c in comics_of(store, me)]
    assert client.get(f"/api/comics/{good}/panels/file").status_code == 409


def test_what_the_worker_is_at_is_taken_from_it(client, store, good):
    """It can be at the last page, after which it does not look again."""
    store.set_finding(True)
    finish(store, good)
    before = store.read_panels(good)
    client.post(f"/api/comics/{good}/process")
    while (comic := store.claim())["id"] != good:
        pass
    say(client, good, "magazine")
    assert not store.finish(comic, {**before, "pages": []}) and not store.page_done(good, 1, 2)
    store.fail(good, "Too late")
    assert store.read_panels(good) == before and (store.comic(good)["state"], store.comic(good)["error"]) == ("done", "")


def test_one_that_is_said_while_a_scan_reads_its_new_file(client, store, library, good, monkeypatch):
    """What the scan knew of it is from before that."""
    real = scanning._set_kind

    def late(db, comic_id, entry, before):
        db.execute("UPDATE comics SET magazine=1 WHERE id=?", (comic_id,))
        real(db, comic_id, entry, before)
    monkeypatch.setattr(scanning, "_set_kind", late)
    make_comic(library / store.comic(good)["path"], pages=3, colour=5)
    scan(store, library.parent)
    with store.db() as db:
        assert db.execute("SELECT count(*) FROM magazines WHERE fingerprint=?", (store.comic(good)["fingerprint"],)).fetchone()[0] == 1


def test_an_epub_that_is_the_same_file_stays_a_comic(client, store, library, good):
    with store.db() as db:
        size, mark = db.execute("SELECT size, fingerprint FROM comics WHERE id=?", (good,)).fetchone()
        other = next(c["id"] for c in client.get("/api/comics").json() if c["id"] != good)
        db.execute("UPDATE comics SET path='Same.EPUB', size=?, fingerprint=? WHERE id=?", (size, mark, other))
    say(client, good, "magazine")
    assert (store.comic(good)["magazine"], store.comic(other)["magazine"]) == (1, 0)
    with store.db() as db:
        scanning._set_kind(db, other, {"kind": "comic"}, None)
        assert not db.execute("SELECT magazine FROM comics WHERE id=?", (other,)).fetchone()[0]
        db.execute("UPDATE comics SET magazine=1 WHERE id=?", (other,))
        scanning._set_kind(db, other, {"kind": "comic"}, None)
        assert not db.execute("SELECT magazine FROM comics WHERE id=?", (other,)).fetchone()[0]


def test_a_file_it_had_before_says_nothing_later(client, store, library, good):
    path = library / store.comic(good)["path"]
    first = path.read_bytes()
    say(client, good, "magazine")
    make_comic(path, pages=3, colour=5)
    scan(store, library.parent)
    say(client, good, "comic")
    path.write_bytes(first)
    scan(store, library.parent)
    assert not store.comic(good)["magazine"]
    with store.db() as db:
        assert not db.execute("SELECT 1 FROM magazines").fetchone()


def test_a_file_that_others_have_makes_them_magazines_at_once(client, store, library, good):
    """As when the admin says it of one of them."""
    make_comic(library / "Plain.cbz", pages=3, colour=99)
    scan(store, library.parent)
    plain = by_title(client)["Plain"]["id"]
    say(client, good, "magazine")
    assert not store.comic(plain)["magazine"]
    shutil.copyfile(library / "Plain.cbz", library / store.comic(good)["path"])
    scan(store, library.parent)
    assert store.comic(good)["magazine"] and store.comic(plain)["magazine"]


def test_nothing_waits_for_one_that_was_marked_meanwhile(client, store, good):
    store.set_finding(True)
    finish(store, good)
    store.set_finding(False)
    with store.db() as db:      # after whoever asks has looked at it
        db.execute("UPDATE comics SET magazine=1 WHERE id=?", (good,))
        db.execute("INSERT OR REPLACE INTO settings VALUES (?, 'true')", (f"asked:{good}",))
    store.retry(good)
    assert store.comic(good)["state"] == "done"
    with store.db() as db:
        db.execute("UPDATE comics SET state='queued' WHERE id=?", (good,))
    assert not store.wanted()
    before = {**dict(store.comic(good)), "magazine": 0}
    assert not store.take_panels(before, {"done": False, "whole": True, "pages": {}, "names": [], "fixes": {}, "again": {}, "finder": "pair-1"})


def test_one_that_is_renamed_stays_one_when_another_takes_its_name(client, store, library):
    """One scan sees both, and the file at the old name first."""
    sign_in(client)
    make_comic(library / "Latest.cbz", colour=41)
    scan(store, library.parent)
    assert many(client, by_title(client)["Latest"]["id"])["changed"] == 1
    (library / "Latest.cbz").rename(library / "Older.cbz")
    make_comic(library / "Latest.cbz", pages=3, colour=42)
    scan(store, library.parent)
    both = by_title(client)
    assert both["Latest"]["magazine"] and both["Older"]["magazine"]
    say(client, both["Latest"]["id"], "comic")      # not the other, and it stays one
    make_comic(library / "Copy.cbz", colour=41)
    scan(store, library.parent)
    assert {t for t, c in by_title(client).items() if c.get("magazine")} == {"Copy", "Older"}
