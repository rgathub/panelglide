"""What an admin key may do with the API: manage the library."""
import hashlib
import io

import epubs
import pytest
from fastapi.testclient import TestClient
from helpers import NEW, comic, make_comic, rows, sign_in, with_info, work
from PIL import Image

from panelglide.scan import scan


def with_key(client, store, user="admin", admin=True):
    c = TestClient(client.app, base_url="http://testserver/api/v1/")
    c.headers["Authorization"] = f"Bearer {store.add_key(user, 'Agent', None, admin=admin)['key']}"
    return c


@pytest.fixture
def agent(client, store):
    sign_in(client)
    return with_key(client, store)


@pytest.fixture
def good(store):
    return rows(store)["Good, Vol. 1"]["id"]


def refused(answer, status):
    assert answer.status_code == status and answer.headers["content-type"] == "application/problem+json", answer.text
    return answer.json()["detail"]


def test_making_an_admin_key(client, store, kid):
    sign_in(client)
    def make(c, password, **more):
        return c.post("/api/me/keys", json={"name": "Agent", "password": password, "admin": True, **more})
    assert make(kid, NEW).status_code == 403 and not kid.get("/api/me/keys").json()
    assert make(client, "wrong").status_code == 403
    key = make(client, "secret").json()["key"]
    [found] = client.get("/api/me/keys").json()
    assert found["admin"] is True and round((found["expires"] - found["created"]) / 86400) == 90
    assert make(client, "secret", days=None).status_code == 200 and client.get("/api/me/keys").json()[0]["expires"] is None
    headers = {"Authorization": f"Bearer {key}"}
    assert TestClient(client.app).get("/api/v1/me", headers=headers).json()["admin"] is True
    refused_there = TestClient(client.app).get("/opds", headers=headers)
    assert refused_there.status_code == 403 and "admin key" in refused_there.text
    assert TestClient(client.app).get("/koreader/users/auth", headers={"x-auth-user": "admin", "x-auth-key": hashlib.md5(key.encode()).hexdigest()}).status_code == 401


def test_it_ends_when_its_user_is_no_longer_an_admin(client, store, kid):
    sign_in(client)
    assert client.put(f"/api/users/{kid.id}", json={"admin": True}).status_code < 300
    agent, reader = with_key(client, store, kid.id), with_key(client, store, kid.id, admin=False)
    assert agent.get("state").status_code == reader.get("me").status_code == 200
    with store.db() as db:      # however it ended
        db.execute("UPDATE users SET admin=0 WHERE id=?", (kid.id,))
    assert agent.get("state").status_code == agent.get("me").status_code == 401 and reader.get("me").status_code == 200
    with store.db() as db:
        db.execute("UPDATE users SET admin=1 WHERE id=?", (kid.id,))
    assert client.put(f"/api/users/{kid.id}", json={"admin": False}).status_code < 300
    assert client.put(f"/api/users/{kid.id}", json={"admin": True}).status_code < 300
    assert agent.get("state").status_code == 401 and reader.get("me").status_code == 200        # not back with the right


def test_libraries(agent, store, library):
    make_comic(library.parent / "manga" / "One.cbz")
    assert agent.get("folders").json()["items"] == [{"name": "data"}, {"name": "manga"}]
    made = agent.post("libraries", json={"name": "Manga", "folder": "manga"})
    assert made.status_code == 201 and made.json()["name"] == "Manga" and made.json()["find_panels"] is False
    refused(agent.post("libraries", json={"name": "Manga", "folder": "manga"}), 409)
    refused(agent.post("libraries", json={"name": "Out", "folder": "../x", "new": True}), 409)
    key = made.json()["id"]
    changed = agent.patch(f"libraries/{key}", json={"name": "Mangas", "find_panels": True}).json()
    assert (changed["name"], changed["find_panels"]) == ("Mangas", True)
    refused(agent.patch(f"libraries/{key}", json={"folder": "x"}), 422)
    refused(agent.patch("libraries/none", json={}), 404)
    assert agent.post(f"libraries/{key}/scan").status_code == agent.post("scan").status_code == 202
    state = agent.get("state").json()
    assert [one["id"] for one in state["libraries"]] == ["main", key] and state["libraries"][0]["panels"] == {"waiting": 2, "working": 0, "done": 0, "failed": 0}


def test_how_sure_the_panel_finder_must_be(agent, client, store):
    def state():
        return agent.get("state").json()
    store.set("finder", "own")
    assert [state()[k] for k in ("finder", "least_sureness", "most_sureness")] == ["own", 50, 90] and state()["libraries"][0]["sureness"] == 60
    assert agent.patch("libraries/main", json={"sureness": 75}).json()["sureness"] == 75
    assert client.get("/api/status").json()["libraries"][0]["sure"] == 75        # the same number as in the web app
    assert agent.patch("libraries/main", json={"find_panels": False}).json()["sureness"] == 75
    store.set("finder", "pair")
    assert state()["least_sureness"] == 70 and state()["libraries"][0]["sureness"] == 85        # each finder has its own
    for wrong in (60, 49, 91, "high"):
        refused(agent.patch("libraries/main", json={"name": "New", "sureness": wrong}), 422)
    assert state()["libraries"][0]["name"] == "Comics" and state()["libraries"][0]["sureness"] == 85     # all of it or nothing
    store.set("finder", "own")
    assert state()["libraries"][0]["sureness"] == 75
    refused(with_key(client, store, admin=False).patch("libraries/main", json={"sureness": 75}), 403)


def test_names_that_are_meant_to_differ(agent, client, store, library):
    for name, more in (("Night World 1", "<Series>Night World</Series><Publisher>M&amp;C</Publisher>"), ("Nightworld 1", "<Series>Nightworld</Series><Publisher>m&amp;c</Publisher>")):
        with_info(library / f"{name}.cbz", f"<ComicInfo>{more}</ComicInfo>")
    scan(store, library.parent)

    def spelled():
        return {one["kind"]: one for one in agent.get("checkup").json()["spellings"]}

    def apart(**body):
        return agent.post("checkup/apart", json=body)
    series, publishers = (spelled()[kind] for kind in ("series", "publishers"))
    assert series["library"] == "main" and publishers["library"] is None
    names = [n["name"] for n in series["names"]]
    refused(apart(kind="series", names=names), 422)
    refused(apart(kind="series", library="none", names=names), 404)
    refused(apart(kind="publishers", library="main", names=["M&C", "m&c"]), 422)
    refused(apart(kind="series", library="main", names=["Night World", "Saga"]), 422)
    refused(apart(kind="series", library="main", names=["Night World", "Night World"]), 422)
    refused(with_key(client, store, admin=False).post("checkup/apart", json={"kind": "series", "library": "main", "names": names}), 403)
    assert spelled().keys() == {"series", "publishers"}
    # What the check-up says can be sent back
    assert apart(kind="series", library=series["library"], names=names).status_code == 204 and spelled().keys() == {"publishers"}
    assert apart(kind="publishers", library=None, names=[n["name"] for n in publishers["names"]]).status_code == 204 and not spelled()
    with_info(library / "NIGHTWORLD 2.cbz", "<ComicInfo><Series>NIGHTWORLD</Series></ComicInfo>")
    scan(store, library.parent)
    assert len(spelled()["series"]["names"]) == 3       # there is another one


def test_a_name_that_an_address_does_not_know(agent, client, store):
    wrong = agent.get("comics", params={"search": "Good"})
    assert "It takes: q, library," in refused(wrong, 422) and wrong.json()["field"] == "search"
    refused(agent.get("state", params={"x": 1}), 422)
    refused(agent.post("libraries/main/scan", params={"panel": False}), 422)
    assert store.get("scan") is None or agent.get("state").json()["scanning"] is False
    assert agent.get("comics", params={"q": "Good", "limit": 1}).status_code == 200
    comic = rows(store)["Good, Vol. 1"]["id"]
    assert agent.get(f"comics/{comic}/cover", params={"v": "abc", "width": 300}).status_code == 200      # `v` can be everywhere
    refused(agent.get("author/photo", params={"name": store.comic(comic)["authors"], "v": "abc"}), 404)
    assert [agent.request(m, f"comics/{comic}/file", params={"x": 1}).status_code for m in ("GET", "HEAD")] == [422, 422]
    reader = with_key(client, store, admin=False)       # as before, for apps that always sent something more
    found = reader.get("comics", params={"search": "Good", "é\r\nX: 1": "x", "limit": 1})
    assert found.status_code == 200 and found.json()["total"] == reader.get("comics").json()["total"]
    assert found.headers["PanelGlide-Ignored"] == "search, %C3%A9%0D%0AX%3A%201" and "x" not in found.headers
    assert "PanelGlide-Ignored" not in reader.get("comics", params={"q": "Good"}).headers
    refused(TestClient(client.app).get("/api/v1/comics", params={"search": "x"}), 401)
    assert TestClient(client.app).get("/api/v1/openapi.json", params={"x": 1}).status_code == 200


def test_where_details_are_from(agent, good):
    path = f"comics/{good}/details"
    assert agent.get(path).json()["match"] is None
    after = agent.patch(path, json={"year": 2007, "match": {"provider": "comicvine", "id": "111970"}}).json()
    assert after["year"] == 2007 and {**after["match"], "at": ""} == {"provider": "comicvine", "name": "Comic Vine", "id": "111970", "at": ""} and after["match"]["at"].endswith("Z")
    assert agent.patch(path, json={"title": "Typed"}).json()["match"] == after["match"]
    assert agent.patch(path, json={"match": {"provider": "metron", "id": "34760"}}).json()["match"]["name"] == "Metron"       # alone, for what was saved before
    refused(agent.patch(path, json={"year": 1990, "match": {"provider": "none", "id": "1"}}), 422)
    assert agent.get(path).json()["year"] == 2007
    assert agent.patch(path, json={"reset": ["title", "year"]}).json()["match"] is None


def test_details(agent, store, good):
    before = agent.get(f"comics/{good}/details").json()
    assert before["title"] == "Good, Vol. 1" and before["corrected"] == [] and before["panels"] == "waiting" and before["cover"] == "found"
    after = agent.patch(f"comics/{good}/details", json={"number": 7, "tags": ["Mine"], "authors": ["Ann"], "roles": [{"name": "Ann", "role": "Writer"}], "cover_page": 0, "version": before["version"]}).json()
    assert (after["number"], after["tags"], after["roles"], after["cover"]) == (7, ["Mine"], [{"name": "Ann", "role": "Writer"}], "page")
    assert after["title"] == before["title"] and {"number", "tags", "authors", "roles"} <= set(after["corrected"])
    again = agent.patch(f"comics/{good}/details", json={"reset": ["number", "tags", "authors", "roles"]}).json()
    assert (again["number"], again["tags"], again["roles"]) == (before["number"], before["tags"], before["roles"])
    refused(agent.patch(f"comics/{good}/details", json={"title": ""}), 422)
    refused(agent.patch(f"comics/{good}/details", json={"titel": "X"}), 422)
    refused(agent.patch(f"comics/{good}/details", json={"cover_page": 0, "version": "old"}), 409)
    refused(agent.patch(f"comics/{good}/details", json={"cover_page": 99, "version": before["version"]}), 422)
    refused(agent.patch("comics/none/details", json={"title": "X"}), 404)


def test_covers(agent, good, monkeypatch):
    file = io.BytesIO()
    Image.new("RGB", (60, 90), "red").save(file, "PNG")
    assert agent.put(f"comics/{good}/cover", content=file.getvalue()).status_code == 204
    assert agent.get(f"comics/{good}/details").json()["cover"] == "own"
    refused(agent.put(f"comics/{good}/cover", content=b"no picture"), 422)
    refused(agent.post(f"comics/{good}/cover", json={"url": "http://127.0.0.1/a.png"}), 422)
    monkeypatch.setattr("panelglide.fetch.picture", lambda url: file.getvalue())
    assert agent.post(f"comics/{good}/cover", json={"url": "https://example.org/a.png"}).status_code == 204
    assert agent.delete(f"comics/{good}/cover").status_code == 204
    assert agent.get(f"comics/{good}/details").json()["cover"] == "found"


def test_looking_details_up(agent):
    found = agent.get("providers").json()
    assert found["total"] == 3 and not any(p["ready"] for p in found["items"])
    refused(agent.get("matches", params={"provider": "google", "q": "x"}), 409)
    refused(agent.get("matches"), 422)


def test_ages_tags_genres_and_names(agent, store, good):
    assert agent.put(f"comics/{good}/age", json={"age": 13}).status_code == 204
    assert (lambda d: (d["age"], d["age_set"]))(agent.get(f"comics/{good}/details").json()) == (13, True)
    assert agent.delete(f"comics/{good}/age").status_code == 204 and not agent.get(f"comics/{good}/details").json()["age_set"]
    refused(agent.put(f"comics/{good}/age", json={"age": 14}), 422)

    tag = agent.post("access-tags", json={"name": "Kids"}).json()["id"]
    refused(agent.post("access-tags", json={"name": "kids"}), 409)
    assert agent.put(f"access-tags/{tag}/comics/{good}").status_code == 204
    assert agent.get(f"comics/{good}/details").json()["access_tags"] == [tag]
    assert agent.patch(f"access-tags/{tag}", json={"name": "Young"}).json() == {"id": tag, "name": "Young", "comics": 1, "users": []}
    assert agent.delete(f"access-tags/{tag}/comics/{good}").status_code == 204 and agent.get("access-tags").json()["items"][0]["comics"] == 0
    refused(agent.put(f"access-tags/none/comics/{good}"), 404)

    genre = agent.get("genres").json()["items"][0]
    assert agent.post("genres/rename", json={"name": genre, "now": "Comics"}).status_code == 204
    assert agent.get("genres").json()["changed"] == [{"name": genre, "now": "Comics", "library": None}]
    refused(agent.post("genres/rename", json={"name": "Comics", "now": "a, b"}), 422)
    assert agent.post("genres/undo", json={"name": genre}).status_code == 204
    refused(agent.post("genres/undo", json={"name": genre}), 404)

    found = agent.get("names/authors", params={"limit": 1}).json()
    author = found["items"][0]["name"]
    assert found["limit"] == 1 and agent.post("names/authors/rename", json={"name": author, "now": "Someone Else"}).status_code == 204
    assert agent.get("names/authors").json()["changed"] == [{"name": author, "now": "Someone Else", "library": None}]
    assert agent.post("names/authors/undo", json={"name": author}).status_code == 204
    refused(agent.post("names/series/rename", json={"name": "Good", "now": "Better"}), 404)      # of which library?


def test_panels(agent, store, library, good):
    refused(agent.get(f"comics/{good}/panels"), 409)
    work(store, library)
    found = agent.get(f"comics/{good}/panels").json()
    assert found["total"] == len(found["items"]) == 2 and not found["items"][0]["corrected"]
    half = [{"x": 0, "y": 0, "w": 1, "h": .5}, {"x": 0, "y": .5, "w": 1, "h": .5}]
    fixed = agent.put(f"comics/{good}/panels/0", json={"version": found["version"], "mode": "panels", "panels": half}).json()
    assert fixed["corrected"] and [p["y"] for p in fixed["panels"]] == [0, .5]
    refused(agent.put(f"comics/{good}/panels/0", json={"version": "old", "mode": "full"}), 409)
    refused(agent.put(f"comics/{good}/panels/9", json={"version": found["version"], "mode": "full"}), 404)
    assert agent.delete(f"comics/{good}/panels/0", params={"version": found["version"]}).json() == found["items"][0]
    assert agent.put(f"comics/{good}/direction", json={"direction": "rtl"}).status_code == 204 and agent.get(f"comics/{good}/panels").json()["direction"] == "rtl"
    assert agent.post(f"comics/{good}/panels/find").status_code == 202 and store.asked(good)


def test_the_check_up(agent, store, library, good):
    path = library / store.comic(good)["path"]
    make_comic(library / "Broken.cbz")
    (library / "Broken.epub").write_bytes(b"no book")
    copy = library / "Copy" / "Good, Vol. 1 (99).cbz"
    copy.parent.mkdir()
    copy.write_bytes(path.read_bytes())
    path.unlink()
    scan(store, library.parent)
    found = agent.get("checkup").json()
    assert "Broken.epub" in [f["path"] for f in found["unreadable"]]
    assert [f["path"] for f in agent.get("unreadable", params={"library": "main"}).json()["items"]] == ["Broken.epub"]
    for one in found["missing"]:
        assert agent.post("missing/clear", json={"comics": [one["id"]]}).json() == {"cleared": 1}
    assert agent.get("checkup").json()["missing"] == []
    assert agent.post("missing/clear", json={"comics": [r["id"] for r in rows(store).values()]}).json() == {"cleared": 0}       # never one that is there
    some = agent.get("incomplete", params={"lacks": "description", "limit": 1})
    assert some.json()["total"] >= 1 and all("description" in one["lacks"] for one in some.json()["items"])
    refused(agent.get("checkup", params={"library": "none"}), 404)
    assert agent.post("checkup/keep", json={"comics": [r["id"] for r in rows(store).values()]}).status_code == 204


def test_the_trash_needs_a_look_first(agent, store, library, good):
    path = library / store.comic(good)["path"]
    refused(agent.post("trash", json={"comics": [good]}), 422)
    refused(agent.post("trash/preview", json={}), 422)
    refused(agent.post("trash/preview", content=b'{"comics": ["\\ud800"]}', headers={"Content-Type": "application/json"}), 422)
    refused(agent.post("trash", json={"comics": [good], "confirm": "x"}), 409)
    look = agent.post("trash/preview", json={"comics": [good]}).json()
    assert look["total"] == 1 and look["items"][0]["files"] and path.exists()
    other = rows(store)["Other Vol. 3"]["id"]
    refused(agent.post("trash", json={"comics": [good, other], "confirm": look["confirm"]}), 409)       # more than what was shown
    (path.parent / f"{path.stem}.pdf").write_bytes(b"new since")
    refused(agent.post("trash", json={"comics": [good], "confirm": look["confirm"]}), 409)
    look = agent.post("trash/preview", json={"comics": [good]}).json()
    done = agent.post("trash", json={"comics": [good], "confirm": look["confirm"]}).json()
    assert len(done["moved"]) == 1 and not done["refused"] and not path.exists()
    [kept] = agent.get("trash").json()["items"]
    assert kept["key"] == done["moved"][0]["key"] and kept["days_left"] == 30
    assert agent.post("trash/restore", json={"keys": [kept["key"]]}).json() == {"restored": 1, "refused": []} and path.exists()
    assert not {r.path for r in agent.app.routes if "empty" in r.path and r.path.startswith("/api/v1")}


def test_large_pieces_are_only_for_an_admin_key(agent, client, store):
    data = b"x" * 200_000
    key = agent.post("uploads", json={"library": "main", "name": "Large.cbz", "size": len(data)}).json()["id"]
    refused(with_key(client, store, admin=False).put(f"uploads/{key}", params={"at": 0}, content=data), 403)
    nobody = TestClient(client.app, base_url="http://testserver/api/v1/")
    refused(nobody.put(f"uploads/{key}", params={"at": 0}, content=data), 401)
    refused(nobody.post("trash/preview", json={"comics": ["x" * 90_000]}), 401)
    assert agent.put(f"uploads/{key}", params={"at": 0}, content=data).json() == {"received": len(data)}


def test_a_long_name_in_the_file(agent, store, library):
    with_info(library / "Long.cbz", f"<ComicInfo><Title>Long</Title><Writer>{'n' * 250}</Writer></ComicInfo>")
    scan(store, library.parent)
    assert len(agent.get(f"comics/{rows(store)['Long']['id']}/details").json()["roles"][0]["name"]) == 250


def test_uploads(agent, library):
    data = comic()
    start = agent.post("uploads", json={"library": "main", "name": "New one.cbz", "size": len(data)})
    assert start.status_code == 201
    key, half = start.json()["id"], len(data) // 2
    refused(agent.post(f"uploads/{key}/finish"), 409)
    assert agent.put(f"uploads/{key}", params={"at": 0}, content=data[:half]).json() == {"received": half}
    assert agent.put(f"uploads/{key}", params={"at": half}, content=data[half:]).json() == {"received": len(data)}
    done = agent.post(f"uploads/{key}/finish").json()
    assert done["known"] is False and (library / done["name"]).read_bytes() == data and agent.get(f"comics/{done['id']}").status_code == 200
    refused(agent.put(f"uploads/{key}", params={"at": 0}, content=b"x"), 404)
    other = agent.post("uploads", json={"library": "main", "name": "No.cbz", "size": 3}).json()["id"]
    assert agent.delete(f"uploads/{other}").status_code == 204
    refused(agent.post("uploads", json={"library": "main", "name": "../No.exe", "size": 3}), 422)


def test_users(agent, client, store, kid):
    tag = agent.post("access-tags", json={"name": "Young"}).json()["id"]
    made = agent.post("users", json={"name": "Ann", "password": "a first one", "download": True, "all_libraries": False, "libraries": ["main"], "access_tags": [tag], "age_limit": 13, "fix_panels": True})
    assert made.status_code == 201, made.text
    ann = made.json()
    assert (ann["admin"], ann["download"], ann["fix_panels"], ann["upload"], ann["libraries"], ann["access_tags"], ann["age_limit"], ann["comics"]) == (False, True, True, False, ["main"], [tag], 13, 0)
    c = TestClient(client.app)
    assert sign_in(c, "a first one", "Ann") == 200 and c.get("/api/me").json()["must_change"] and c.get("/api/comics").status_code == 403
    refused(agent.post("users", json={"name": "ann", "password": "a first one"}), 409)
    changed = agent.patch(f"users/{ann['id']}", json={"tag_access": "all", "age_limit": None}).json()
    assert (changed["tag_access"], changed["age_limit"], changed["download"], changed["comics"]) == ("all", None, True, 2)
    for wrong in ({"password": NEW}, {"admin": True}, {"name": "Bob"}, {"libraries": ["none"]}, {"access_tags": ["none"]}):
        refused(agent.patch(f"users/{ann['id']}", json=wrong), 422)
    refused(agent.post("users", json={"name": "Bob", "password": "a first one", "admin": True}), 422)
    store.save_user(kid.id, admin=True)
    refused(agent.patch(f"users/{kid.id}", json={"disabled": True}), 403)
    refused(agent.patch("users/admin", json={"disabled": True}), 403)
    refused(agent.delete(f"users/{ann['id']}"), 405)
    assert "password" not in agent.get("users").text and agent.get("users").json()["total"] == 3


def test_a_comic_or_a_book(agent, client, store, library, good):
    epubs.book(library / "Novel.epub", metadata="<dc:title>Novel</dc:title>")
    scan(store, library.parent)
    novel = rows(store)["Novel"]["id"]
    assert agent.get(f"comics/{novel}").json()["kind"] == "book"
    for kind, panels in (("comic", "waiting"), ("book", None)):
        assert agent.put(f"comics/{novel}/kind", json={"kind": kind}).status_code == 204
        assert agent.get(f"comics/{novel}").json()["kind"] == kind and agent.get(f"comics/{novel}/details").json()["panels"] == panels
        scan(store, library.parent)
        assert rows(store)["Novel"]["kind"] == kind and rows(store)["Novel"]["id"] == novel
    entry = client.get("/api/activity").json()["entries"][0]
    assert (entry["action"], entry["about"]) == ("details", "Novel")
    refused(agent.put(f"comics/{good}/kind", json={"kind": "book"}), 409)
    refused(agent.put(f"comics/{novel}/kind", json={"kind": "poem"}), 422)
    refused(agent.put("comics/none/kind", json={"kind": "book"}), 404)


def test_a_magazine(agent, store):
    key = agent.get("comics", params={"q": "good"}).json()["items"][0]["id"]
    assert agent.put(f"comics/{key}/kind", json={"kind": "magazine"}).status_code == 204

    def listed(**query):
        return [(c["id"], c["kind"]) for c in agent.get("comics", params=query).json()["items"]]
    assert listed(magazine=True) == [(key, "comic")] and (key, "comic") not in listed(magazine=False) and len(listed(kind="comic")) == len(listed())
    one = agent.get(f"comics/{key}").json()
    assert one["magazine"] and not one["panels"] and agent.get(f"comics/{key}/details").json()["panels"] is None
    assert agent.post(f"comics/{key}/panels/find").status_code == agent.get(f"comics/{key}/panels").status_code == 422
    assert agent.put(f"comics/{key}/kind", json={"kind": "book"}).status_code == 409
    assert agent.put(f"comics/{key}/kind", json={"kind": "comic"}).status_code == 204 and listed(magazine=True) == []
