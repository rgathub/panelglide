"""What someone read and when: of one title, and day by day."""
import time
from datetime import date, timedelta

from test_access import give, kid  # noqa: F401
from test_app import client, library, make_comic, rows, sign_in, store, work  # noqa: F401 (fixtures)

GOOD, OTHER = "Good, Vol. 1", "Other Vol. 3"


def ago(days):
    return (date.today() - timedelta(days=days)).isoformat()


def noon(days):
    return time.mktime((date.today() - timedelta(days=days)).timetuple()) + 12 * 3600


def finish(store, user, comic, *days):
    with store.db() as db:
        db.executemany("INSERT INTO finishes VALUES (?,?,?)", [(user, comic, noon(d)) for d in days])
        db.execute("INSERT INTO progress (user_id, comic_id, page, updated, started, finished) VALUES (?,?,0,?,?,?)", (user, comic, noon(min(days)), noon(min(days)), noon(min(days))))


def ids(store):
    return [rows(store)[t]["id"] for t in (GOOD, OTHER)]


def test_the_history_of_one_title(client, store):
    sign_in(client)
    good, _ = ids(store)
    assert client.get(f"/api/comics/{good}/history").json() == {"started": None, "finishes": [], "days": []}
    store.add_reading("admin", good, 90, 4, ago(9))
    store.add_reading("admin", good, 60, 2, ago(2))
    finish(store, "admin", good, 9, 2)
    assert client.get(f"/api/comics/{good}/history").json() == {
        "started": ago(9), "finishes": [{"at": noon(2), "marked": False}, {"at": noon(9), "marked": False}],
        "days": [{"day": ago(2), "seconds": 60, "pages": 2}, {"day": ago(9), "seconds": 90, "pages": 4}]}


def test_a_title_that_is_only_begun_and_one_that_was_marked(client, store):
    sign_in(client)
    good, other = ids(store)
    store.save_place("admin", good, 1, 0)
    assert client.get(f"/api/comics/{good}/history").json() == {"started": ago(0), "finishes": [], "days": []}
    with store.db() as db:      # as the import of a column of Calibre does it
        db.execute("INSERT INTO progress (user_id, comic_id, page, updated, started, finished) VALUES ('admin',?,0,?,?,?)", (other, noon(1), noon(1), noon(1)))
    assert client.get(f"/api/comics/{other}/history").json() == {"started": None, "finishes": [{"at": noon(1), "marked": True}], "days": []}
    assert client.get("/api/history").json()["days"] == [{"day": ago(1), "titles": [
        {"id": other, "title": OTHER, "cover_version": client.get(f"/api/comics/{other}").json()["cover_version"], "deleted": False, "seconds": 0, "pages": 0, "finished": True}]}]


def test_day_by_day(client, store):
    sign_in(client)
    good, other = ids(store)
    store.add_reading("admin", good, 60, 2, ago(3))
    store.add_reading("admin", other, 600, 20, ago(3))
    store.add_reading("admin", good, 30, 1, ago(1))
    finish(store, "admin", other, 3)
    found = client.get("/api/history").json()
    assert found["next"] is None
    assert [(d["day"], [(t["title"], t["seconds"], t["pages"], t["finished"]) for t in d["titles"]]) for d in found["days"]] == [
        (ago(1), [(GOOD, 30, 1, False)]), (ago(3), [(OTHER, 600, 20, True), (GOOD, 60, 2, False)])]


def test_older_days_come_in_parts(client, store):
    sign_in(client)
    good, _ = ids(store)
    for n in range(70):
        store.add_reading("admin", good, 60, 1, ago(n))
    seen, before = [], None
    for _ in range(3):
        part = client.get("/api/history", params={"before": before} if before else {}).json()
        seen += [d["day"] for d in part["days"]]
        before = part["next"]
    assert before is None and seen == [ago(n) for n in range(70)]
    assert client.get("/api/history?before=yesterday").status_code == 422


def test_a_deleted_title_stays_in_the_history(client, store):
    sign_in(client)
    good, _ = ids(store)
    store.add_reading("admin", good, 60, 1, ago(0))
    with store.db() as db:
        db.execute("UPDATE comics SET missing=2 WHERE id=?", (good,))
    (day,) = client.get("/api/history").json()["days"]
    assert day["titles"][0]["title"] == GOOD and day["titles"][0]["deleted"]


def test_each_sees_only_their_own_and_what_they_may_see(client, store, kid):
    good, other = ids(store)
    for comic in (good, other):
        store.add_reading(kid.id, comic, 60, 1, ago(0))
    store.add_reading("admin", good, 999, 9, ago(5))
    finish(store, "admin", good, 5)
    give(client, kid, good)
    (day,) = kid.get("/api/history").json()["days"]
    assert day["day"] == ago(0) and [(t["title"], t["seconds"]) for t in day["titles"]] == [(GOOD, 60)]
    assert kid.get(f"/api/comics/{good}/history").json()["finishes"] == []
    assert kid.get(f"/api/comics/{other}/history").status_code == 404


def test_marking_as_unread_keeps_the_days(client, store):
    sign_in(client)
    good, _ = ids(store)
    store.add_reading("admin", good, 60, 1, ago(4))
    store.set_finished("admin", good, True)
    store.set_finished("admin", good, False)
    assert client.get(f"/api/comics/{good}/history").json() == {"started": ago(4), "finishes": [], "days": [{"day": ago(4), "seconds": 60, "pages": 1}]}
