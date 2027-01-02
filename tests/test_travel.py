"""Settings that go with the account, looks people make, and the view of a series."""
import sqlite3

import pytest
from helpers import give, rows, sign_in

from panelglide.store import Store

GOOD, OTHER = "Good, Vol. 1", "Other Vol. 3"
SETTINGS = {"shelves": "midnight", "follow": True, "day": "daylight", "night": "midnight", "view": "scroll", "magazines": "two", "columns": False, "strips": None,
            "book": {"font": "lora", "align": "start", "lines": "normal", "margins": "wide", "paper": "sepia", "flow": "pages"}}
LOOK = {"name": "Mine", "background": "#262b34", "text": "#eeebe3", "accent": "#8fd0ea", "shelf": "#3d4654"}


def of(c, *names):
    me = c.get("/api/me").json()
    return [me[n] for n in names] if len(names) > 1 else me[names[0]]


def test_settings_go_with_the_account(client, kid):
    assert of(client, "settings", "looks") == [None, []]
    assert client.put("/api/me/settings", json=SETTINGS).json() == of(client, "settings") == SETTINGS
    assert of(kid, "settings") is None


def test_whether_to_ask_about_starting_over_goes_with_the_account(client):
    sign_in(client)
    assert client.put("/api/me/settings", json={"ask": False}).json() == {"ask": False}
    assert client.put("/api/me/settings", json={"ask": "no way"}).status_code == 422


def test_only_what_was_sent_changes(client):
    sign_in(client)
    assert client.put("/api/me/settings", json={"view": "two"}).json() == {"view": "two"}
    client.put("/api/me/settings", json=SETTINGS)
    changed = client.put("/api/me/settings", json={"strips": "panels", "book": {"paper": "dark"}}).json()
    assert changed == of(client, "settings") == {**SETTINGS, "strips": "panels", "book": {**SETTINGS["book"], "paper": "dark"}}
    assert client.put("/api/me/settings", json={"shelves": None}).status_code == 422


@pytest.mark.parametrize("change", [{"view": "sideways"}, {"view": "width"}, {"magazines": "panels"}, {"columns": "sideways"}, {"shelves": "url(x)"}, {"shelves": "x" * 41}, {"strips": "two"}, {"book": {**SETTINGS["book"], "font": "comic sans"}}, {"css": "x"}])
def test_only_known_settings_are_kept(client, change):
    sign_in(client)
    assert client.put("/api/me/settings", json={**SETTINGS, **change}).status_code == 422
    assert of(client, "settings") is None


def test_looks_of_ones_own(client, kid):
    key = client.post("/api/me/looks", json=LOOK).json()["id"]
    assert of(client, "looks") == [{"id": key, **LOOK}] and of(kid, "looks") == []
    assert client.post("/api/me/looks", json={**LOOK, "name": "mine"}).status_code == 409
    assert client.put(f"/api/me/looks/{key}", json={**LOOK, "accent": "#FFFFFF"}).status_code == 204
    assert of(client, "looks")[0]["accent"] == "#ffffff"
    assert kid.put(f"/api/me/looks/{key}", json=LOOK).status_code == 404 and kid.delete(f"/api/me/looks/{key}").status_code == 404
    assert client.delete(f"/api/me/looks/{key}").status_code == 204 and of(client, "looks") == []


@pytest.mark.parametrize("change", [{"accent": "red"}, {"text": "#fff"}, {"shelf": "#3d4654;}"}, {"name": " "}, {"name": "x" * 61}])
def test_a_look_has_only_colors(client, change):
    sign_in(client)
    assert client.post("/api/me/looks", json={**LOOK, **change}).status_code == 422


def test_there_are_not_endless_looks(client):
    sign_in(client)
    for n in range(20):
        assert client.post("/api/me/looks", json={**LOOK, "name": f"Look {n}"}).status_code == 200
    assert client.post("/api/me/looks", json=LOOK).status_code == 409


def test_a_view_for_a_series(client, store, kid, library):
    with store.db() as db:
        db.execute("UPDATE comics SET series='Saga' WHERE title IN (?,?)", (GOOD, OTHER))
    good, other = (rows(store)[t]["id"] for t in (GOOD, OTHER))
    opens = lambda c, key: c.get(f"/api/comics/{key}").json().get("opens")
    assert opens(client, good) is None
    assert client.put(f"/api/comics/{good}/view", json={"view": "full"}).status_code == 204
    assert opens(client, good) == opens(client, other) == "full"
    assert {c.get("opens") for c in client.get("/api/comics").json() if c["series_key"]} == {"full"}
    give(client, kid, good)
    assert opens(kid, good) is None
    assert client.put(f"/api/comics/{other}/view", json={"view": None}).status_code == 204
    assert opens(client, good) is None
    assert client.put(f"/api/comics/{good}/view", json={"view": "upside"}).status_code == 422
    assert kid.put(f"/api/comics/{other}/view", json={"view": "full"}).status_code == 404


def test_a_view_for_a_title_without_a_series(client, store):
    sign_in(client)
    with store.db() as db:
        db.execute("UPDATE comics SET series=''")
    good, other = (rows(store)[t]["id"] for t in (GOOD, OTHER))
    client.put(f"/api/comics/{good}/view", json={"view": "two"})
    listed = {c["id"]: c.get("opens") for c in client.get("/api/comics").json()}
    assert listed[good] == "two" and listed[other] is None


def test_they_go_with_the_user(client, store, kid):
    kid.put("/api/me/settings", json=SETTINGS)
    kid.post("/api/me/looks", json=LOOK)
    good = rows(store)[GOOD]["id"]
    give(client, kid, good)
    kid.put(f"/api/comics/{good}/view", json={"view": "full"})
    assert client.delete(f"/api/users/{kid.id}").status_code == 204
    with store.db() as db:
        assert [db.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("own_settings", "looks", "views")] == [0, 0, 0]


def test_the_upgrade_from_27(store):
    with store.db() as db:
        for table in ("own_settings", "looks", "views"):
            db.execute(f"DROP TABLE {table}")
        db.execute("ALTER TABLE users DROP COLUMN share")
        db.execute("ALTER TABLE comics DROP COLUMN finder")
        db.execute("ALTER TABLE users DROP COLUMN watch")
        db.execute("ALTER TABLE users DROP COLUMN admin")
        db.execute("ALTER TABLE keys DROP COLUMN admin")
        db.execute("ALTER TABLE collections DROP COLUMN shared")
        db.execute("ALTER TABLE comics DROP COLUMN magazine")
        db.execute("ALTER TABLE libraries DROP COLUMN guided")
        db.execute("ALTER TABLE collections DROP COLUMN library")
        db.execute("PRAGMA user_version=27")
        before = db.execute("SELECT count(*) FROM comics").fetchone()[0]
    again = Store(store.data)
    with again.db() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 46 and db.execute("SELECT count(*) FROM comics").fetchone()[0] == before
    again.save_settings("admin", SETTINGS)
    assert again.own_settings("admin") == SETTINGS
    assert sqlite3.connect(store.data / "panelglide-before-v46.db").execute("PRAGMA user_version").fetchone()[0] == 27
