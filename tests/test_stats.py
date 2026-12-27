import time
from datetime import date, timedelta

from helpers import give, rows, sign_in, work

from panelglide.shelves import as_one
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
        db.execute("DELETE FROM comic_labels")
        db.execute("INSERT INTO comic_labels VALUES (?,0,'Night'),('gone',0,'Night')", (done["id"],))
        db.executemany("INSERT INTO reading VALUES ('admin',?,?,?,?)", [
            (done["id"], today.isoformat(), 90, 4), (other, today.isoformat(), 30, 1),
            (done["id"], (today - timedelta(days=1)).isoformat(), 59, 1), (done["id"], old.isoformat(), 500, 9)])
        db.execute("UPDATE comics SET missing=1 WHERE id<>?", (done["id"],))
    store.set_finished("admin", done["id"], True)
    s = client.get("/api/stats").json()
    assert (s["comics"], s["pages"], s["counted"], s["bytes"], s["authors"]) == (1, done["page_count"], 1, done["size"], 1)
    assert s["top_genres"] == [["Fantasy", 1], ["Horror", 1]] and s["top_tags"] == [["Night", 1]] and s["top_authors"] == [["Ann", 1]]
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


def test_a_year(client, store, library):
    sign_in(client)
    done = work(store, library)
    other = next(r["id"] for r in rows(store).values() if r["id"] != done["id"])
    stamp = lambda y, m, d: time.mktime((y, m, d, 12, 0, 0, 0, 0, -1))
    with store.db() as db:
        db.execute("DELETE FROM comic_tags")
        db.execute("DELETE FROM comic_authors")
        db.execute("INSERT INTO comic_tags VALUES (?,0,'Fantasy'),(?,0,'Horror')", (done["id"], other))
        db.execute("INSERT INTO comic_authors VALUES (?,0,'Ann')", (done["id"],))
        db.execute("UPDATE comics SET series='Good' WHERE id=?", (done["id"],))
        db.execute("UPDATE comics SET series='' WHERE id=?", (other,))
        db.executemany("INSERT INTO reading VALUES ('admin',?,?,?,?)", [
            (done["id"], "2024-03-01", 600, 10), (other, "2024-03-02", 60, 2), (done["id"], "2024-07-09", 90, 1), (done["id"], "2023-12-31", 50, 5)])
        db.executemany("INSERT INTO finishes VALUES ('admin',?,?)", [
            (done["id"], stamp(2024, 3, 1)), (done["id"], stamp(2024, 7, 9)), (other, stamp(2022, 1, 1))])
    y = client.get("/api/stats/year", params={"year": 2024}).json()
    assert y["years"] == [date.today().year, 2024, 2023, 2022]
    assert (y["year"], y["seconds"], y["pages"], y["days"], y["run"], y["finished"]) == (2024, 750, 13, 3, 2, 1)
    assert y["months"] == [0, 0, 660, 0, 0, 0, 90, 0, 0, 0, 0, 0]
    assert y["top_series"] == [["Good", 690]] and y["top_authors"] == [["Ann", 690]]
    assert y["top_genres"] == [["Fantasy", 690], ["Horror", 60]] and y["top_tags"] == [["Manga", 690]]
    assert [c["id"] for c in y["covers"]] == [done["id"]] and y["covers"][0]["cover_version"]
    empty = client.get("/api/stats/year", params={"year": 2010}).json()
    assert empty["seconds"] == 0 and empty["covers"] == [] and len(empty["months"]) == 12
    assert client.get("/api/stats/year").json()["year"] == date.today().year
    assert client.get("/api/stats/year", params={"year": 99999}).status_code == 422


def test_a_year_leaves_out_what_is_hidden(client, store, library, kid):
    comic = work(store, library)["id"]
    give(client, kid, comic)
    day = date.today().isoformat()
    with store.db() as db:
        db.execute("INSERT INTO reading VALUES (?,?,?,60,1)", (kid.id, comic, day))
        db.execute("INSERT INTO reading VALUES ('admin',?,?,500,1)", (comic, day))
    store.set_finished(kid.id, comic, True)
    y = kid.get("/api/stats/year").json()
    assert y["seconds"] == 60 and len(y["covers"]) == 1
    give(client, kid, comic, tagged=False)
    y = kid.get("/api/stats/year").json()
    assert y["seconds"] == 0 and y["covers"] == [] and y["finished"] == 0 and y["top_series"] == []


def test_reading_without_a_connection_is_told_later(client, store, library):
    sign_in(client)
    comic = work(store, library)["id"]
    today = date.today()
    say = lambda day: client.post(f"/api/comics/{comic}/reading", json={"seconds": 100, "pages": 1, "day": day}).status_code
    assert say((today - timedelta(days=3)).isoformat()) == 204
    assert say((today + timedelta(days=1)).isoformat()) == 204         # their day can be ahead of the server's
    assert say((today + timedelta(days=5)).isoformat()) == say("2001-01-01") == say("soon") == 422
    assert [d["day"] for d in client.get("/api/stats").json()["days"]][0] == (today - timedelta(days=3)).isoformat()


def test_a_comic_finished_without_a_connection_keeps_its_time(client, store, library):
    sign_in(client)
    comic = work(store, library)["id"]
    finish = lambda age: client.put(f"/api/comics/{comic}/finished", json={"finished": True, "age": age}).status_code
    client.put(f"/api/comics/{comic}/place", json={"page": 1})
    assert finish(3600) == 204
    now = client.get(f"/api/comics/{comic}").json()
    assert now["finished"] is None and now["place"]["page"] == 1          # read on since, on another device
    with store.db() as db:
        assert abs(db.execute("SELECT finished FROM finishes").fetchone()[0] - (time.time() - 3600)) < 60
    assert finish(0) == 204 and client.get(f"/api/comics/{comic}").json()["finished"]


def test_names_that_differ_in_capitals_are_one():
    rows = [("Manga", "a", 5), ("manga", "a", 5), ("manga", "b", 2), ("manga", "c", 1), ("War", "a", 5), ("Art", "d", 5)]
    assert as_one(rows) == [("manga", 8), ("Art", 5), ("War", 5)]       # a title with both counts once
    assert as_one([]) == []
