"""Age ratings of comics, and the limit of each user."""
import shutil

import pytest
from epubs import comic as epub_comic
from fastapi.testclient import TestClient
from helpers import NEW, make_comic, rows, sign_in, titles, with_info, work
from test_access import EVERYONE, WHO, ask

from panelglide.archive import ArchiveError
from panelglide.scan import scan

GOOD, OTHER = "Good, Vol. 1", "Other Vol. 3"


def rate(client, age, *comics):
    return client.put("/api/ages", json={"comics": comics, "age": age}).status_code


@pytest.fixture
def kid(client):
    sign_in(client)
    key = client.post("/api/users", json={"name": "Kid", "password": NEW, "tag_access": "all", "age_limit": 13}).json()["id"]
    c = TestClient(client.app)
    assert sign_in(c, NEW, "Kid") == 200
    c.id = key
    c.may = lambda **change: client.put(f"/api/users/{key}", json=change).status_code
    c.profile = lambda: next(u for u in client.get("/api/users").json() if u["id"] == key)
    return c


def test_a_limit_hides_older_ratings_and_comics_without_one(client, store, library, kid):
    scan(store, library.parent)
    good, other = (rows(store)[t]["id"] for t in (GOOD, OTHER))
    assert titles(kid) == [] and kid.profile()["without_rating"] == 2
    seen = []
    for age in (0, 10, 13, 17, 18, None):
        assert rate(client, age, good) == 204
        seen.append(titles(kid))
    assert seen == [[GOOD]] * 3 + [[]] * 3
    rate(client, 17, good)
    assert kid.profile()["without_rating"] == 1       # the other one is too old for them
    assert kid.may(unrated=True) == 204
    assert titles(kid) == [OTHER] and kid.profile()["without_rating"] == 0
    rate(client, 13, good)
    assert titles(kid) == [GOOD, OTHER]
    assert kid.may(age_limit=10) == 204 and titles(kid) == [OTHER]
    assert kid.may(name="Kid") == 204 and kid.profile()["age_limit"] == 10       # as it was when it is not sent
    assert kid.may(age_limit="none") == 204 and titles(kid) == [GOOD, OTHER] and kid.profile()["age_limit"] is None
    assert titles(client) == [GOOD, OTHER]
    assert kid.may(age_limit=12) == 422 and rate(client, 12, good) == 422
    assert other


def test_a_comic_has_to_pass_tags_and_libraries_too(client, store, library, kid):
    scan(store, library.parent)
    good, other = (rows(store)[t]["id"] for t in (GOOD, OTHER))
    rate(client, 0, good, other)
    tag = client.post("/api/tags", json={"name": "Kid"}).json()["id"]
    client.put(f"/api/tags/{tag}/comics", json={"comics": [good], "tagged": True})
    kid.may(tag_access="only", tags=[tag])
    assert titles(kid) == [GOOD]
    kid.may(tag_access="except")
    assert titles(kid) == [OTHER]
    kid.may(tag_access="all", all_libraries=False, libraries=[])
    assert titles(kid) == [] and kid.get("/api/me").json()["libraries"] == []


def test_every_address_hides_a_comic_that_is_too_old(client, store, library, kid):
    work(store, library)
    comic = rows(store)[GOOD]["id"]
    rate(client, 17, comic)
    mine = kid.post("/api/collections", json={"name": "Mine"}).json()["id"]
    for name, who in WHO.items():
        if who == EVERYONE and name != "POST /api/logout":
            answer = ask(kid, name, comic, mine)
            assert "Good" not in answer.text and comic not in answer.text, name
            if "{comic_id}" in name:
                assert answer.status_code == 404, name
    assert kid.get("/api/me").json()["libraries"] == []       # a name can tell what is hidden


def test_only_the_admin_rates(client, store, library, kid):
    scan(store, library.parent)
    good = rows(store)[GOOD]["id"]
    rate(client, 0, good)
    kid.may(edit=True, fix=True, upload=True)
    assert rate(kid, None, good) == 403


def test_the_rating_of_the_file_counts_until_the_admin_sets_one(client, store, library, kid):
    path = library / "C" / "x.cbz"
    with_info(path, "<ComicInfo><Title>Night</Title><AgeRating>Teen</AgeRating></ComicInfo>")
    scan(store, library.parent)
    key = rows(store)["Night"]["id"]
    def now():
        c = client.get(f"/api/comics/{key}").json()
        return c["age"], c["age_file"], c["rated"]
    assert now() == (13, 13, False) and titles(kid) == ["Night"]
    rate(client, 18, key)
    assert now() == (18, 13, True) and titles(kid) == []
    scan(store, library.parent)
    assert now() == (18, 13, True)
    with_info(path, "<ComicInfo><Title>Night</Title><AgeRating>Everyone</AgeRating></ComicInfo>", pages=3)
    scan(store, library.parent)
    assert now() == (18, 0, True) and titles(kid) == []
    rate(client, None, key)
    assert now() == (0, 0, False) and titles(kid) == ["Night"]
    with_info(path, "<ComicInfo><Title>Night</Title></ComicInfo>", pages=4)
    scan(store, library.parent)
    assert now() == (None, None, False) and titles(kid) == []


def test_a_rating_moves_along_with_the_file(client, store, library, kid):
    scan(store, library.parent)
    rate(client, 10, rows(store)[OTHER]["id"])
    old = library / "B" / "Other Vol. 3 (2)" / "other - B.cbz"
    (library / "Z").mkdir()
    old.rename(library / "Z" / "Other Vol. 3.cbz")
    scan(store, library.parent)
    assert titles(kid) == [OTHER]


def test_someone_with_a_limit_is_told_that_uploads_can_stay_hidden(client, store, kid):
    kid.may(upload=True)
    said = lambda: kid.get("/api/uploads", params={"library": "main"}).json()["hidden"]
    assert said() is True
    kid.may(unrated=True)
    assert said() is True       # else an answer without a link would tell of a hidden copy
    kid.may(age_limit="none")
    assert said() is False


def test_a_copy_found_by_a_scan_has_the_admins_rating(client, store, library, kid):
    path = library / "C" / "x.cbz"
    with_info(path, "<ComicInfo><Title>Night</Title><AgeRating>Teen</AgeRating></ComicInfo>")
    scan(store, library.parent)
    rate(client, 18, rows(store)["Night"]["id"])
    (library / "D").mkdir()
    (library / "D" / "x.cbz").write_bytes(path.read_bytes())
    scan(store, library.parent)
    assert titles(client).count("Night") == 2 and titles(kid) == []


def test_a_file_that_cannot_be_read_for_now_keeps_its_rating(client, store, library, kid, monkeypatch):
    with_info(library / "C" / "x.cbz", "<ComicInfo><Title>Night</Title><AgeRating>Adults Only 18+</AgeRating></ComicInfo>")
    scan(store, library.parent)
    kid.may(unrated=True)
    assert titles(kid) == [GOOD, OTHER]
    with store.db() as db:
        db.execute("DELETE FROM comic_info")

    def fail(path):
        raise ArchiveError("not now")
    monkeypatch.setattr("panelglide.scan.read_comicinfo", fail)
    scan(store, library.parent)
    with store.db() as db:
        assert [r[0] for r in db.execute("SELECT age FROM comics WHERE path LIKE 'C/%'")] == [18]
    assert len(titles(kid)) == 2


def test_a_rated_file_that_replaces_another_keeps_its_rating(client, store, library):
    scan(store, library.parent)
    sign_in(client)
    make_comic(library / "one.cbz", pages=3, colour=91)
    make_comic(library / "two.cbz", colour=92)
    scan(store, library.parent)
    assert rate(client, 18, rows(store)["one"]["id"]) in (200, 204)
    shutil.copyfile(library / "one.cbz", library / "two.cbz")
    scan(store, library.parent)
    assert [r["age_set"] for r in rows(store).values() if r["path"] == "two.cbz" and not r["missing"]] == [18]


def test_a_comic_that_becomes_a_book_keeps_the_rating_of_its_file(client, store, library):
    epub_comic(library / "Drawn.epub", extra={"ComicInfo.xml": "<ComicInfo><Title>Drawn</Title><AgeRating>Adults Only 18+</AgeRating></ComicInfo>"})
    scan(store, library.parent)
    one = next(r for r in rows(store).values() if r["path"].endswith("Drawn.epub"))
    assert (one["kind"], one["age"]) == ("comic", 18)
    sign_in(client)
    assert client.put(f"/api/comics/{one['id']}/kind", json={"kind": "book"}).status_code in (200, 204)
    scan(store, library.parent)
    one = store.comic(one["id"])
    assert (one["kind"], one["age"]) == ("book", 18)
