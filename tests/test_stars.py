"""Star ratings: each user's own, and those in the files."""
import json
import sqlite3
import time
from datetime import date

import pytest
from epubs import epub
from test_access import give, kid  # noqa: F401
from test_app import OPF, client, library, mount, rows, sign_in, store  # noqa: F401 (fixtures)
from test_comicinfo import with_info

from panelglide.scan import comicinfo, scan
from panelglide.store import Store

GOOD, OTHER = "Good, Vol. 1", "Other Vol. 3"


def rate(c, stars, *comics):
    return c.put("/api/stars", json={"comics": comics, "stars": stars}).status_code


def of(c, title=GOOD):
    found = next(e for e in c.get("/api/comics").json() if e["title"] == title)
    return found["stars"], found["stars_file"]


def says(library, value):  # noqa: F811
    text = OPF.replace("</metadata>", f'<meta name="calibre:rating" content="{value}"/></metadata>')
    (library / "A" / "Good (1)" / "metadata.opf").write_text(text, "utf-8")


@pytest.fixture
def good(client, store, library):  # noqa: F811
    sign_in(client)
    scan(store, library.parent)
    return rows(store)[GOOD]["id"]


def test_ones_own_stars(client, store, good):  # noqa: F811
    other = rows(store)[OTHER]["id"]
    assert of(client) == (None, None)
    assert rate(client, 4, good, other, "gone") == 204 and of(client) == of(client, OTHER) == (4, None)
    assert client.get(f"/api/comics/{good}").json()["stars"] == 4
    assert rate(client, 2, good) == 204 and of(client) == (2, None)
    assert rate(client, None, good) == 204 and of(client) == (None, None) and of(client, OTHER) == (4, None)
    for wrong in (0, 6, 3.5, "many"):
        assert rate(client, wrong, good) == 422


def test_nobody_sees_those_of_others_or_rates_what_is_hidden(client, kid, store, good):  # noqa: F811
    assert rate(client, 5, good) == 204
    assert rate(kid, 1, good) == 204        # as for a comic that is not there
    with store.db() as db:
        assert [tuple(r) for r in db.execute("SELECT user_id, stars FROM ratings")] == [("admin", 5)]
    give(client, kid, good)
    assert of(kid) == (None, None) and rate(kid, 1, good) == 204
    assert of(kid) == (1, None) and of(client) == (5, None)
    store.delete_user(kid.get("/api/me").json()["id"])
    with store.db() as db:
        assert db.execute("SELECT count(*) FROM ratings").fetchone()[0] == 1


@pytest.mark.parametrize("text, stars", [("8", 4), ("7.0", 3.5), ("10", 5), ("1", .5), ("0", None), ("12", None), ("-2", None), ("nan", None), ("good", None), ("", None)])
def test_stars_of_calibre(client, store, library, good, text, stars):  # noqa: F811
    says(library, text)
    scan(store, library.parent)
    assert of(client) == (None, stars)


@pytest.mark.parametrize("text, stars", [("4.37", 4.4), ("5", 5), ("0", None), ("0.01", None), ("5.5", None), ("inf", None), ("x", None)])
def test_stars_of_comicinfo(text, stars):
    assert comicinfo(f"<ComicInfo><CommunityRating>{text}</CommunityRating></ComicInfo>".encode()) == ({} if stars is None else {"stars": stars})


def test_ones_own_calibre_comes_before_the_community(client, store, library, good):  # noqa: F811
    path = library / "A" / "Good (1)" / "a.cbz"
    path = path if path.exists() else next((library / "A" / "Good (1)").glob("*.cbz"))
    with_info(path, "<ComicInfo><CommunityRating>2</CommunityRating></ComicInfo>", pages=4)
    scan(store, library.parent)
    assert of(client) == (None, 2)
    says(library, 9)
    scan(store, library.parent)
    assert of(client) == (None, 4.5)
    rate(client, 1, good)
    scan(store, library.parent)
    assert of(client) == (1, 4.5)       # a scan leaves one's own alone


def test_a_moved_file_keeps_its_stars(client, store, library, good):  # noqa: F811
    rate(client, 3, good)
    folder = library / "A" / "Good (1)"
    folder.rename(library / "A" / "Good (9)")
    scan(store, library.parent)
    assert rows(store)[GOOD]["id"] == good and of(client) == (3, None)


def test_the_highest_of_a_year(client, store, good):  # noqa: F811
    other, now = rows(store)[OTHER]["id"], date.today().year
    rate(client, 3, good)
    rate(client, 5, other)
    year = client.get("/api/stats/year").json()
    assert [(c["title"], c["stars"]) for c in year["rated"]] == [(OTHER, 5), (GOOD, 3)]
    with store.db() as db:
        db.execute("UPDATE ratings SET at=? WHERE comic_id=?", (time.time() - 2 * 366 * 86400, other))
    year = client.get("/api/stats/year").json()
    assert [c["title"] for c in year["rated"]] == [GOOD] and now - 2 in year["years"]
    assert [c["title"] for c in client.get(f"/api/stats/year?year={now - 2}").json()["rated"]] == [OTHER]


def test_upgrade_from_23(tmp_path):
    Store(tmp_path)
    with sqlite3.connect(tmp_path / "panelglide.db") as db:
        for change in ("INSERT INTO comic_info VALUES ('f', '{}')", "ALTER TABLE comics DROP COLUMN stars", "ALTER TABLE comics DROP COLUMN splits", "DROP TABLE ratings", "DROP TABLE forgotten", "PRAGMA user_version=23"):
            db.execute(change)
    db.close()
    with Store(tmp_path).db() as db:
        assert db.execute("SELECT count(*) FROM ratings").fetchone()[0] == 0 and not db.execute("SELECT stars FROM comics").fetchall()
        assert db.execute("SELECT count(*) FROM comic_info").fetchone()[0] == 0        # so each is read again
    assert (tmp_path / "panelglide-before-v25.db").is_file()


def test_stars_inside_epubs_that_were_looked_into_before(tmp_path):
    comics = tmp_path / "comics"
    comics.mkdir()
    epub(comics / "a.epub", {"c.xhtml": "<p>" + "Many words. " * 300 + "</p>"}, metadata='<dc:title>A</dc:title><meta name="calibre:rating" content="8"/>')
    store = mount(Store(tmp_path / "data"))
    scan(store, tmp_path)
    with store.db() as db:
        assert db.execute("SELECT stars FROM comics").fetchone()[0] == 4
        # As version 23 left it: looked into, without a word of stars
        found = json.loads(db.execute("SELECT found FROM epubs").fetchone()[0])
        for part in (found, *(v for v in found.values() if isinstance(v, dict))):
            part.pop("stars", None)
        db.execute("UPDATE epubs SET found=?", (json.dumps(found),))
        for change in ("ALTER TABLE comics DROP COLUMN stars", "ALTER TABLE comics DROP COLUMN splits", "DROP TABLE ratings", "DROP TABLE forgotten", "PRAGMA user_version=23"):
            db.execute(change)
    store = Store(tmp_path / "data")
    scan(store, tmp_path)
    with store.db() as db:
        assert [tuple(r) for r in db.execute("SELECT stars, kind FROM comics")] == [(4, "book")]
