"""The addresses for columns in magazines: the model, the switches, and what a magazine opens with."""
import hashlib
import time

import pytest
from helpers import Looker, by_title, make_comic, model_files, rows

from panelglide import layout as layouts
from panelglide.finders import OWN
from panelglide.layout import Source
from panelglide.scan import scan
from panelglide.worker import read_magazine

MODEL = b"a model " * 100


@pytest.fixture(autouse=True)
def small(monkeypatch):
    """A model of a few bytes, that comes at once."""
    monkeypatch.setattr(layouts, "SOURCE", Source("https://example.com/model", len(MODEL), hashlib.sha256(MODEL).hexdigest()))
    monkeypatch.setattr(layouts.fetch, "download", lambda url, to, **_: to.write_bytes(MODEL))


@pytest.fixture
def magazine(kid, client, store, library):
    """One that the kid may not see."""
    make_comic(library / "M" / "Monthly.cbz", pages=3, colour=50)
    scan(store, library.parent)
    key = rows(store)["Monthly"]["id"]
    store.say_magazine([key], True)
    return key


def model(client):
    """Downloaded."""
    assert client.post("/api/columns/model").status_code == 204
    limit = time.monotonic() + 5
    while (state := client.get("/api/columns/model").json())["state"] == "downloading":
        assert time.monotonic() < limit
        time.sleep(.01)
    return state


def turn(client, on):
    return client.put("/api/libraries/main/guided", json={"running": on})


def find(store, library):
    comic = store.claim_magazine()
    read_magazine(store, library.parent, comic, Looker(), None)


def library_of(client):
    return next(one for one in client.get("/api/status").json()["libraries"] if one["id"] == "main")


def logged(client):
    return [(e["action"], e["about"]) for e in client.get("/api/activity").json()["entries"]]


def test_the_model_is_downloaded_and_removed(client, store, magazine):
    assert client.get("/api/columns/model").json()["state"] == "missing"
    assert model(client)["state"] == "ready" and logged(client)[0][0] == "settings"
    again = client.post("/api/columns/model")
    assert again.status_code == 409 and "already" in again.json()["detail"]
    assert turn(client, True).status_code == 204
    assert client.delete("/api/columns/model").status_code == 204
    assert client.get("/api/columns/model").json()["state"] == "missing" and not store.guiding()


def test_the_switch_needs_the_model(client, store, magazine):
    refused = turn(client, True)
    assert refused.status_code == 409 and "model" in refused.json()["detail"] and not store.guiding()
    assert turn(client, False).status_code == 204
    model(client)
    assert turn(client, True).status_code == 204 and store.guiding()
    assert logged(client)[0] == ("library-change", "Comics")
    assert client.put("/api/libraries/none/guided", json={"running": True}).status_code == 404


def test_one_magazine_by_hand(client, store, library, magazine):
    assert client.post(f"/api/comics/{magazine}/guided").status_code == 409
    model(client)
    assert client.post(f"/api/comics/{magazine}/guided").status_code == 204 and store.guiding()
    assert logged(client)[0] == ("find-columns", "Monthly")
    comic = by_title(client)["Good, Vol. 1"]["id"]
    assert client.post(f"/api/comics/{comic}/guided").status_code == 409
    opened = client.get(f"/api/comics/{magazine}").json()
    assert opened["guided"]["state"] == "waiting" and "flow" not in opened["pages"][0]
    find(store, library)
    opened = client.get(f"/api/comics/{magazine}").json()
    assert opened["guided"]["state"] == "done" and [p["flow"] for p in opened["pages"]] == ["columns"] * 3
    assert len(opened["pages"][0]["boxes"]) == 2 and opened["pages"][0]["panels"] == []
    assert client.get(f"/api/comics/{comic}").json()["guided"] is None


def test_opening_one_puts_it_first(client, store, library, magazine):
    make_comic(library / "M" / "Another.cbz", pages=3, colour=60)
    scan(store, library.parent)
    store.say_magazine([rows(store)["Another"]["id"]], True)
    model(client)
    turn(client, True)
    client.get(f"/api/comics/{magazine}")
    assert store.claim_magazine()["id"] == magazine


def test_others_cannot_change_it_nor_see_what_they_may_not(client, kid, store, library, magazine):
    model(client)
    for ask in (kid.get, kid.post, kid.delete):
        assert ask("/api/columns/model").status_code == 403
    assert turn(kid, True).status_code == 403 and kid.post(f"/api/comics/{magazine}/guided").status_code == 403
    client.put(f"/api/users/{kid.id}", json={"name": "Kid", "fix": True, "watch": True, "tags": [kid.tag]})
    assert kid.post(f"/api/comics/{magazine}/guided").status_code == 404
    turn(client, True)
    find(store, library)
    assert library_of(client)["guided"] == {"running": True, "done": 1, "count": 1, "sure": store.sureness("main", OWN)}
    assert [one["guided"]["count"] for one in kid.get("/api/status").json()["libraries"]] in ([], [0])


def test_what_went_wrong_is_for_admins(client, kid, store, magazine):
    store.set("guide", {"device": None, "warning": "a folder"})
    client.put(f"/api/users/{kid.id}", json={"name": "Kid", "watch": True, "tags": [kid.tag]})
    assert client.get("/api/status").json()["guide"]["warning"] == "a folder"
    assert "a folder" not in kid.get("/api/status").text


def test_the_slider_for_comic_pages_is_of_the_own_finder(client, store, magazine):
    model_files(store)
    chosen = store.sureness("main", "pair")
    assert client.put("/api/libraries/main/splitting", json={"sure": 55, "finder": "own"}).status_code == 204
    assert (store.sureness("main", OWN), store.sureness("main", "pair")) == (55, chosen)
    assert library_of(client)["guided"]["sure"] == 55
    assert client.put("/api/libraries/main/splitting", json={"sure": 0, "finder": "own"}).status_code == 422
