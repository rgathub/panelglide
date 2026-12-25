"""Downloads, the devices one is signed in on, and finishing near the end."""
import sqlite3
import time

import pytest
from fastapi.testclient import TestClient

from panelglide.devices import device
from panelglide.store import Store
from test_access import NEW, give, kid  # noqa: F401 (fixture)
from test_upgrade import TWENTYONE
from test_app import client, library, rows, sign_in, store, work  # noqa: F401 (fixtures)

CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36"
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 19_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/19.1 Mobile/15E148 Safari/604.1"


@pytest.mark.parametrize("agent, name", [
    (CHROME, "Chrome on Windows"), (CHROME + " Edg/143.0.0.0", "Edge on Windows"), (CHROME + " OPR/120.0", "Opera on Windows"), (IPHONE, "Safari on iPhone"),
    ("Mozilla/5.0 (iPhone; CPU iPhone OS 19_1 like Mac OS X) AppleWebKit/605.1.15 CriOS/143.0 Mobile/15E148 Safari/604.1", "Chrome on iPhone"),
    ("Mozilla/5.0 (Linux; Android 16; Pixel 9) AppleWebKit/537.36 Chrome/143.0 Mobile Safari/537.36", "Chrome on Android"),
    ("Mozilla/5.0 (Linux; Android 16; SM-S931B) AppleWebKit/537.36 SamsungBrowser/29.0 Chrome/136.0 Mobile Safari/537.36", "Samsung Internet on Android"),
    ("Mozilla/5.0 (X11; Linux x86_64; rv:146.0) Gecko/20100101 Firefox/146.0", "Firefox on Linux"),
    ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Version/19.1 Safari/605.1.15", "Safari on Mac"),
    ("Mozilla/5.0 (X11; CrOS x86_64 16000.0.0) AppleWebKit/537.36 Chrome/143.0 Safari/537.36", "Chrome on ChromeOS"),
    ("curl/8.0", ""), ("", ""), ("<script>" * 1000, ""), ("Firefox/1", "Firefox"), ("Windows NT", "Windows"),
])
def test_the_name_of_a_device(agent, name):
    assert device(agent) == name


def another(client, agent=IPHONE, password="secret", name="admin"):
    c = TestClient(client.app, headers={"User-Agent": agent})
    assert sign_in(c, password, name) == 200
    return c


def test_devices_are_listed_and_signed_out(client, store):
    sign_in(client)
    phone, tablet = another(client), another(client, "x")
    found = client.get("/api/me/sessions").json()
    assert [(s["device"], s["current"]) for s in found][0][1] is True and [s["current"] for s in found].count(True) == 1
    assert sorted(s["device"] for s in found if not s["current"]) == ["", "Safari on iPhone"]
    assert all(set(s) == {"id", "device", "used", "current"} and time.time() - s["used"] < 60 for s in found)
    with store.db() as db:
        tokens = [r[0] for r in db.execute("SELECT token FROM sessions")]
    assert not any(t in str(found) for t in tokens)
    lost = next(s for s in found if s["device"] == "Safari on iPhone")
    assert client.delete(f"/api/me/sessions/{lost['id']}").status_code == 204
    answer = phone.get("/api/me")
    assert answer.status_code == 401 and answer.json()["ended"] is True
    assert phone.get("/api/comics").json()["ended"] is True
    assert tablet.get("/api/me").status_code == 200
    assert client.delete(f"/api/me/sessions/{lost['id']}").status_code == 204      # it is gone already
    assert sign_in(phone) == 200 and phone.get("/api/me").status_code == 200
    assert client.delete("/api/me/sessions").status_code == 204
    assert phone.get("/api/me").status_code == tablet.get("/api/me").status_code == 401 and client.get("/api/me").status_code == 200
    mine = client.get("/api/me/sessions").json()
    assert len(mine) == 1 and client.delete(f"/api/me/sessions/{mine[0]['id']}").status_code == 409


def test_only_ones_own_devices(client, kid):
    mine = client.get("/api/me/sessions").json()[0]["id"]
    assert mine not in str(kid.get("/api/me/sessions").json())
    kid.delete(f"/api/me/sessions/{mine}")
    kid.delete("/api/me/sessions")
    assert client.get("/api/me").status_code == 200


def test_a_changed_password_a_disabled_and_a_deleted_user_end_the_others_too(client, store):
    sign_in(client)
    old = TestClient(client.app, cookies=dict(client.cookies))
    phone = another(client)
    assert client.put("/api/me/password", json={"old": "secret", "password": "something longer"}).status_code == 204
    assert client.get("/api/me").status_code == 200
    assert phone.get("/api/me").json()["ended"] is True
    assert "ended" not in old.get("/api/me").json()       # the same device, with a request that was on its way
    for change in (lambda key: store.save_user(key, disabled=True), store.delete_user):
        key = store.save_user(name="Someone", password="a longer one", tag_access="all")
        tablet = another(client, IPHONE, "a longer one", "Someone")
        assert tablet.get("/api/me").status_code == 200
        change(key)
        assert tablet.get("/api/me").json()["ended"] is True
        store.delete_user(key)


def test_other_ways_to_be_signed_out_do_not_say_ended(client, store):
    sign_in(client)
    other = another(client)
    with store.db() as db:
        db.execute("DELETE FROM sessions")
    assert "ended" not in other.get("/api/me").json()
    assert "ended" not in TestClient(client.app).get("/api/me").json()


def test_a_sign_in_from_before_is_unknown_until_it_is_used(client, store):
    sign_in(client)
    other = another(client)
    with store.db() as db:
        db.execute("UPDATE sessions SET device='', used=NULL")
    assert sorted((s["device"], s["used"] is None) for s in client.get("/api/me/sessions").json() if not s["current"]) == [("", True)]
    other.get("/api/me")
    assert [s["device"] for s in client.get("/api/me/sessions").json() if not s["current"]] == ["Safari on iPhone"]


def test_ended_sign_ins_are_forgotten_when_they_would_have_expired(client, store):
    sign_in(client)
    another(client)
    client.delete("/api/me/sessions")
    with store.db() as db:
        db.execute("UPDATE ended SET expires=1")
    another(client)
    with store.db() as db:
        assert not db.execute("SELECT 1 FROM ended").fetchone()


def test_download_is_the_file_itself(client, store, library, kid):
    work(store, library)
    comic = rows(store)["Good, Vol. 1"]
    address = f"/api/comics/{comic['id']}/file"
    answer = client.get(address)
    path = library / comic["path"] if (library / comic["path"]).is_file() else next(library.rglob(comic["path"].split("/")[-1]))
    assert answer.status_code == 200 and answer.content == path.read_bytes()
    assert answer.headers["content-disposition"].startswith("attachment") and answer.headers["cache-control"] == "private, no-store"
    assert kid.get("/api/me").json()["download"] is False and client.get("/api/me").json()["download"] is True
    give(client, kid, comic["id"])
    assert kid.get(address).status_code == 403
    client.put(f"/api/users/{kid.id}", json={"download": True})
    assert kid.get("/api/me").json()["download"] is True and kid.get(address).status_code == 200
    assert next(u for u in client.get("/api/users").json() if u["id"] == kid.id)["download"] is True
    give(client, kid, comic["id"], tagged=False)
    assert kid.get(address).status_code == 404
    with store.db() as db:
        db.execute("UPDATE comics SET path='gone.cbz' WHERE id=?", (comic["id"],))
    assert client.get(address).status_code == 404


def test_the_preference_to_finish_near_the_end(client):
    sign_in(client)
    assert client.get("/api/me").json()["near_end"] is True
    assert client.put("/api/me/preferences", json={"near_end": False}).status_code == 204
    client.put("/api/me/preferences", json={"whole_page": True})
    me = client.get("/api/me").json()
    assert (me["near_end"], me["whole_page"]) == (False, True)
    assert client.put("/api/me/preferences", json={"near_end": None}).status_code == 422


def test_keeping_the_place_takes_back_only_the_last_finish(client, store):
    sign_in(client)
    comic = next(iter(rows(store).values()))["id"]
    store.set_finished("admin", comic, True, age=5000)
    store.save_place("admin", comic, 4, 0, age=4000)
    store.set_finished("admin", comic, True)
    assert client.put(f"/api/comics/{comic}/place", json={"page": 18, "panel": 2, "undo": True}).status_code == 204
    with store.db() as db:
        place = db.execute("SELECT * FROM progress").fetchone()
        assert db.execute("SELECT count(*) FROM finishes").fetchone()[0] == 1
    assert (place["page"], place["panel"], place["finished"]) == (18, 2, None) and time.time() - place["started"] > 3000
    # The finish did not arrive, or it is undone already
    store.set_finished("admin", comic, False)
    client.put(f"/api/comics/{comic}/place", json={"page": 18, "undo": True})
    with store.db() as db:
        assert db.execute("SELECT page, finished FROM progress").fetchone()[:] == (18, None)
        assert not db.execute("SELECT 1 FROM finishes").fetchone()


def test_upgrade_from_19(tmp_path):
    user = Store(tmp_path).save_user(name="Kid", password="a longer one")
    with sqlite3.connect(tmp_path / "panelglide.db") as db:
        for change in ("ALTER TABLE users DROP COLUMN download", "ALTER TABLE users DROP COLUMN near_end", "DROP TABLE ended", "DROP TABLE sessions",
                       "CREATE TABLE sessions (token TEXT PRIMARY KEY, user_id TEXT NOT NULL, expires REAL NOT NULL)",
                       f"INSERT INTO sessions VALUES ('t', '{user}', 9e12), ('u', '{user}', 9e12)", *TWENTYONE, "PRAGMA user_version=19"):
            db.execute(change)
    db.close()
    store = Store(tmp_path)
    kid = store.user(user)
    assert (kid["download"], kid["near_end"]) == (0, 1) and (tmp_path / "panelglide-before-v28.db").is_file()
    with store.db() as db:
        found = db.execute("SELECT * FROM sessions").fetchall()
    assert len({s["id"] for s in found}) == 2 and all(s["id"] and s["device"] == "" and s["used"] is None for s in found)
