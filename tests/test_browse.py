"""What an app of its own needs from the API: panels, the text of books, series, authors, Home and what changed."""
import time

import pytest
from epubs import epub
from fastapi.testclient import TestClient
from helpers import NEW, give, make_comic, rows, sign_in, work

from panelglide.scan import scan


def app(client, store, user="admin"):
    c = TestClient(client.app, base_url="http://testserver/api/v1/")
    c.headers["Authorization"] = f"Bearer {store.add_key(user, 'Phone', None)['key']}"
    return c


@pytest.fixture
def phone(client, store):
    sign_in(client)
    return app(client, store)


@pytest.fixture
def good(store):
    return rows(store)["Good, Vol. 1"]["id"]


@pytest.fixture
def saga(store, library):
    for n in (10, 2, 1):
        make_comic(library / f"S/Saga Vol. {n} (9)/{n}.cbz", colour=20 + n)
    scan(store, library.parent)
    return {n: rows(store)[f"Saga Vol. {n}"]["id"] for n in (1, 2, 10)}


def refused(answer, status):
    assert answer.status_code == status and answer.headers["content-type"] == "application/problem+json", answer.text


def ids(answer):
    return [c["id"] for c in answer.json()["items"]]


def test_signing_in_from_an_app(client, store, kid):
    c = TestClient(client.app, base_url="http://testserver/api/v1/")
    def ask(name, password, **more):
        return c.post("sign-in", json={"name": name, "password": password, "app": "Phone", **more})
    refused(ask("Kid", "wrong one"), 401)
    refused(ask("Nobody", NEW), 401)
    refused(ask("Kid", NEW, app=" "), 422)
    answer = ask("kid", NEW)
    assert answer.status_code == 201 and answer.headers["cache-control"] == "no-store" and not answer.cookies and not c.cookies
    headers = {"Authorization": f"Bearer {answer.json()['key']}"}
    assert c.get("me", headers=headers).json()["name"] == "Kid" and [k["name"] for k in kid.get("/api/me/keys").json()] == ["Phone"]
    assert c.delete("me/key", headers=headers).status_code == 204
    refused(c.get("me", headers=headers), 401)
    assert ask("admin", "secret").status_code == 201 and not store.keys("admin")[0]["admin"]       # never an admin key
    store.save_user(kid.id, disabled=True)
    refused(ask("Kid", NEW), 401)
    store.save_user(name="Ann", password="a first one", change=True)
    refused(ask("Ann", "a first one"), 403)
    for _ in range(20):
        last = ask("Ann", "guess")
    refused(last, 429)
    assert TestClient(client.app).post("/api/login", json={"name": "Ann", "password": "a first one"}).status_code == 429       # the same limit


def test_panels_are_for_every_reader(client, phone, store, library, kid, good):
    child = app(client, store, kid.id)
    refused(child.get(f"comics/{good}/panels"), 404)
    give(client, kid, good)
    refused(child.get(f"comics/{good}/panels"), 409)
    assert store.comic(good)["priority"] > 0 and not child.get(f"comics/{good}").json()["panels"]       # first in line now
    work(store, library)
    found = child.get(f"comics/{good}/panels").json()
    assert found["total"] == 2 and found["version"] == store.comic(good)["fingerprint"] and child.get(f"comics/{good}").json()["panels"]
    assert found["items"][0].keys() == {"number", "width", "height", "mode", "panels", "corrected"}


def test_the_text_of_a_book_without_the_right_to_download(client, phone, store, library, kid, good):
    epub(library / "A book.epub", {"a.xhtml": '<h1 id="top">One</h1><p>Words <i>here</i></p><script>bad()</script><img src="p.jpg"/><a href="b.xhtml#x">on</a>', "b.xhtml": '<p id="x">More</p>'},
         {"p.jpg": b"\xff\xd8\xff"}, metadata="<dc:title>A book</dc:title>")
    scan(store, library.parent)
    book = rows(store)["A book"]["id"]
    child = app(client, store, kid.id)
    refused(child.get(f"comics/{book}/parts/0"), 404)
    give(client, kid, book, good)
    refused(child.get(f"comics/{book}/file"), 403)
    table = child.get(f"comics/{book}/contents").json()
    assert [(e["title"], e["part"], e["depth"]) for e in table["items"]] == [("Part 1", 0, 0), ("Part 2", 1, 0)] and len(table["sizes"]) == 2
    html = child.get(f"comics/{book}/parts/0").json()["html"]
    assert 'data-p="1"' in html and 'data-chapter="1" data-to="x"' in html and "bad()" not in html
    picture = html.split('src="')[1].split('"')[0].replace("&amp;", "&")
    assert picture.startswith(f"/api/v1/comics/{book}/pictures?") and child.get(f"http://testserver{picture}").headers["content-type"] == "image/jpeg"
    assert TestClient(client.app).get(picture).status_code == 401
    agent = TestClient(client.app, headers={"Authorization": f"Bearer {store.add_key('admin', 'Agent', None, admin=True)['key']}"})
    assert agent.get(picture).headers["content-type"] == "image/jpeg"       # an admin key is told of names that an address does not know
    refused(child.get(f"comics/{book}/parts/2"), 404)
    refused(child.get(f"comics/{book}/pictures", params={"name": "../secret"}), 404)
    refused(child.get(f"comics/{good}/parts/0"), 422)
    refused(child.get(f"comics/{book}/panels"), 422)


def test_series_and_their_volumes(client, phone, saga, kid):
    [found] = [s for s in phone.get("series").json()["items"] if s["name"] == "Saga"]
    assert (found["library"], found["comics"], found["cover_of"]) == ("main", 3, saga[1])
    volumes = phone.get("comics", params={"library": "main", "series": found["key"], "limit": 2})
    assert ids(volumes) == [saga[1], saga[2]] and volumes.json()["total"] == 3
    assert ids(phone.get("http://testserver" + volumes.links["next"]["url"])) == [saga[10]]
    refused(phone.get("comics", params={"series": found["key"]}), 422)
    assert phone.get("comics", params={"library": "main", "series": "none"}).json()["total"] == 0
    refused(phone.get("series", params={"library": "none"}), 404)


def test_some_titles_at_once(phone, saga):
    answer = phone.get("comics", params={"id": [saga[2], saga[1], "none"], "limit": 1})
    assert answer.json()["total"] == 2 and set(ids(answer)) == {saga[1], saga[2]} and not answer.links
    refused(phone.get("comics", params={"id": ["x"] * 201}), 422)


def test_authors(client, phone, store, kid, good):
    found = phone.get("authors").json()["items"]
    name = store.comic(good)["authors"]
    assert name in [a["name"] for a in found]
    assert good in ids(phone.get("comics", params={"author": name}))
    about = phone.get("author", params={"name": name}).json()
    assert about["name"] == name and about["photo"] is None and about["text"] == ""
    refused(phone.get("author/photo", params={"name": name}), 404)
    refused(phone.get("author", params={"name": "Nobody"}), 404)
    refused(app(client, store, kid.id).get("author", params={"name": name}), 404)


def test_home(client, phone, store, saga, kid):
    phone.put(f"comics/{saga[1]}/progress", json={"finished": True})
    phone.put(f"comics/{saga[10]}/progress", json={"page": 0})
    shelves = {s["id"]: [c["id"] for c in s["items"]] for s in phone.get("home").json()["items"]}
    assert shelves["continue_reading"] == [saga[10]] and shelves["read_again"] == [saga[1]] and set(saga.values()) <= set(shelves["recently_added"])
    assert app(client, store, kid.id).get("home").json() == {"items": [], "total": 0}
    refused(phone.get("home", params={"library": "none"}), 404)


def test_what_changed(client, phone, store, library, good, kid):
    first = phone.get("changes").json()
    assert set(first["changed"]) == {r["id"] for r in rows(store).values()} and first["deleted"] == []

    def since(point, c=phone):
        found = c.get("changes", params={"since": point}).json()
        return set(found["changed"]), set(found["deleted"]), found["next"]
    everything = phone.get("comics").json()     # which counts pages, and is no change
    assert everything["total"] == 2 and since(first["next"]) == (set(), set(), first["next"])
    for change in (lambda: phone.put(f"comics/{good}/stars", json={"stars": 4}), lambda: phone.put(f"comics/{good}/progress", json={"page": 1}),
                   lambda: phone.put(f"comics/{good}/hidden"), lambda: store.edit({"id": "admin"}, [good], lambda i, now: {"genres": ["New"]}), lambda: work(store, library)):
        before = phone.get("changes").json()["next"]
        change()
        assert since(before)[:2] == ({good}, set())
        again = since(before)       # when the answer was lost
        assert again[0] == {good} and since(again[2])[:2] == (set(), set())
    before = phone.get("changes").json()["next"]
    (library / store.comic(good)["path"]).unlink()
    make_comic(library / "New.cbz", colour=50)
    scan(store, library.parent)
    assert since(before)[:2] == ({rows(store)["New"]["id"]}, {good})

    # Many answers in a row are lost, while things go on changing
    before = phone.get("changes").json()["next"]
    other = rows(store)["Other Vol. 3"]["id"]
    for stars in (1, 2, 3, 4, 5):
        phone.put(f"comics/{other}/stars", json={"stars": stars})
        assert since(before)[:2] == ({other}, set())

    # what a user may see changes too
    child, other = app(client, store, kid.id), rows(store)["Other Vol. 3"]["id"]
    point = child.get("changes").json()["next"]
    give(client, kid, other)
    seen, gone, point = since(point, child)
    assert (seen, gone) == ({other}, set())
    give(client, kid, other, tagged=False)
    assert since(point, child)[:2] == (set(), {other})
    refused(phone.get("changes", params={"since": point}), 410)      # of another key
    refused(phone.get("changes", params={"since": first["next"]}), 410)       # too long ago
    with store.db() as db:
        assert db.execute("SELECT max(n) FROM (SELECT count(*) AS n FROM sync_marks GROUP BY key_id)").fetchone()[0] == 3


def test_what_changed_is_quick_in_a_large_library(phone, store, good):
    with store.db() as db:
        columns = [r[1] for r in db.execute("PRAGMA table_info(comics)") if r[1] not in ("id", "path")]
        db.execute(f"INSERT INTO comics (id, path, {', '.join(columns)}) SELECT 'x' || value, 'x' || value, {', '.join(columns)} FROM comics, generate_series(1, 20000) WHERE id=?"
                   .replace("generate_series(1, 20000)", "(WITH RECURSIVE n(value) AS (SELECT 1 UNION ALL SELECT value + 1 FROM n WHERE value < 20000) SELECT value FROM n)"), (good,))
    point = phone.get("changes").json()["next"]
    began = time.perf_counter()
    assert phone.get("changes", params={"since": point}).json() == {"changed": [], "deleted": [], "next": point}
    assert time.perf_counter() - began < 5
