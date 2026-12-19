from datetime import date, timedelta

from test_app import client, library, make_comic, rows, sign_in, store, work  # noqa: F401 (fixtures)

from panelglide.scan import scan
from panelglide.stats import runs

TODAY = date(2026, 12, 19)


def days(*ago):
    return [(TODAY - timedelta(days=n)).isoformat() for n in ago]


def test_days_in_a_row():
    assert runs([], TODAY) == (0, 0)
    assert runs(days(0), TODAY) == (1, 1)
    assert runs(days(2, 1, 0), TODAY) == (3, 3)
    assert runs(days(2, 1), TODAY) == (2, 2)         # today is not over yet
    assert runs(days(3, 2), TODAY) == (0, 2)
    assert runs(days(9, 8, 7, 6, 1, 0), TODAY) == (2, 4)


def test_stats(client, store, library):
    sign_in(client)
    done = work(store, library)
    other = next(r["id"] for r in rows(store).values() if r["id"] != done["id"])
    today, old = date.today(), date.today() - timedelta(days=400)
    with store.db() as db:
        db.execute("DELETE FROM comic_tags")
        db.execute("DELETE FROM comic_authors")
        db.execute("INSERT INTO comic_tags VALUES (?,0,'Fantasy'),(?,1,'Horror'),('gone',0,'Fantasy')", (done["id"],) * 2)
        db.execute("INSERT INTO comic_authors VALUES (?,0,'Ann'),('gone',0,'Bo')", (done["id"],))
        db.executemany("INSERT INTO reading VALUES ('admin',?,?,?,?)", [
            (done["id"], today.isoformat(), 90, 4), (other, today.isoformat(), 30, 1),
            (done["id"], (today - timedelta(days=1)).isoformat(), 59, 1), (done["id"], old.isoformat(), 500, 9)])
        db.execute("UPDATE comics SET missing=1 WHERE id<>?", (done["id"],))
    store.set_finished("admin", done["id"], True)
    s = client.get("/api/stats").json()
    assert (s["comics"], s["pages"], s["bytes"], s["authors"]) == (1, done["page_count"], done["size"], 1)
    assert s["top_genres"] == [["Fantasy", 1], ["Horror", 1]] and s["top_authors"] == [["Ann", 1]]
    assert s["finished"] == {"all": 1, "year": 1}
    assert s["days"] == [{"day": (today - timedelta(days=1)).isoformat(), "seconds": 59, "pages": 1},
                         {"day": today.isoformat(), "seconds": 120, "pages": 5}]
    assert s["run"] == {"now": 1, "longest": 1} and s["today"] == today.isoformat()


def test_reading_again_keeps_the_finished_counts(client, store, library):
    sign_in(client)
    comic = work(store, library)["id"]
    finished = lambda: client.get("/api/stats").json()["finished"]
    store.set_finished("admin", comic, True)
    store.save_place("admin", comic, 1, 0)
    assert finished() == {"all": 1, "year": 1}
    store.set_finished("admin", comic, True)
    assert finished() == {"all": 1, "year": 1}          # a comic counts once
    with store.db() as db:
        db.execute("UPDATE finishes SET finished=finished-2*366*86400")
    assert finished() == {"all": 1, "year": 0}
    store.set_finished("admin", comic, True)
    assert finished() == {"all": 1, "year": 1}
    store.set_finished("admin", comic, False)                    # marked as unread
    assert finished() == {"all": 0, "year": 0}
