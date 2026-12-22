from datetime import date

import pytest
from test_app import client, library, make_comic, rows, sign_in, store, work  # noqa: F401 (fixtures)

from panelglide.scan import scan


@pytest.fixture
def comic(client, store):
    sign_in(client)
    return "/api/comics/" + rows(store)["Good, Vol. 1"]["id"]


def progress(store):
    with store.db() as db:
        row = db.execute("SELECT * FROM progress").fetchone()
    return row and dict(row)


def put(client, url, **body):
    return client.put(url, json=body).status_code


def test_place_keeps_the_panel_and_the_first_start(client, store, comic):
    assert put(client, comic + "/place", page=1, panel=3) == 204
    first = progress(store)
    assert (first["page"], first["panel"], first["finished"]) == (1, 3, None) and first["started"]
    assert put(client, comic + "/place", page=0) == 204
    second = progress(store)
    assert (second["page"], second["panel"]) == (0, 0) and second["started"] == first["started"]
    assert second["updated"] > first["updated"]


def test_rereading_a_finished_comic(client, store, comic):
    put(client, comic + "/place", page=1, panel=1)
    assert put(client, comic + "/finished", finished=True) == 204
    done = progress(store)
    assert done["finished"] and done["page"] == 1
    put(client, comic + "/place", page=0, panel=1)
    assert progress(store) == done
    put(client, comic + "/place", page=1)
    again = progress(store)
    assert again["finished"] is None and again["started"] > done["started"]


def test_finished_without_reading_and_back_to_unread(client, store, comic):
    put(client, comic + "/finished", finished=True)
    assert progress(store)["finished"] and progress(store)["started"]
    put(client, comic + "/finished", finished=False)
    assert progress(store) is None


def test_reading_time_adds_up_for_the_day(client, store, comic):
    for seconds, pages in ((60, 4), (30.5, 1)):
        assert client.post(comic + "/reading", json={"seconds": seconds, "pages": pages}).status_code == 204
    with store.db() as db:
        row = db.execute("SELECT * FROM reading").fetchone()
    assert (row["day"], row["seconds"], row["pages"]) == (date.today().isoformat(), 90.5, 5)


def test_what_was_read_before_it_was_marked_unread_does_not_bring_it_back(client, store, comic):
    put(client, comic + "/place", page=1)
    put(client, comic + "/finished", finished=False)
    # Another device was without a connection, and sends what it has only now
    assert put(client, comic + "/place", page=1, panel=2, age=60) == 204
    assert put(client, comic + "/finished", finished=True, age=60) == 204
    assert progress(store) is None
    with store.db() as db:
        assert db.execute("SELECT count(*) FROM finishes").fetchone()[0] == 0
    put(client, comic + "/place", page=1, panel=1)      # read again since
    assert progress(store)["panel"] == 1
    put(client, comic + "/finished", finished=True)
    assert progress(store)["finished"]


def test_reading_is_saved_after_the_clock_was_set_back(client, store, comic):
    put(client, comic + "/finished", finished=False)
    with store.db() as db:
        db.execute("UPDATE unread SET at=at+3600")
    put(client, comic + "/place", page=1)
    assert progress(store)["page"] == 1


def test_the_same_reading_time_counts_once(client, store, comic):
    body = {"seconds": 60, "pages": 4, "id": "0" * 32}
    for _ in range(2):      # the answer to the first was lost
        assert client.post(comic + "/reading", json=body).status_code == 204
    client.post(comic + "/reading", json=body | {"id": "1" * 32, "seconds": 5})
    with store.db() as db:
        assert tuple(db.execute("SELECT seconds, pages FROM reading").fetchone()) == (65, 8)
        db.execute("UPDATE counted SET at=at-401*86400")
    client.post(comic + "/reading", json=body | {"id": "2" * 32})
    with store.db() as db:
        assert [r[0] for r in db.execute("SELECT id FROM counted")] == ["2" * 32]        # not kept forever
    assert client.post(comic + "/reading", json=body | {"id": "x"}).status_code == 422


def test_values_out_of_range(client, comic):
    assert put(client, comic + "/place", page=-1) == put(client, comic + "/place", page=0, panel=-1) == 422
    for body in ({"seconds": 601, "pages": 0}, {"seconds": -1, "pages": 0}, {"seconds": 1, "pages": 1001}):
        assert client.post(comic + "/reading", json=body).status_code == 422


def test_place_is_saved_for_a_missing_file(client, store, library, comic):
    (library / "A/Good (1)/good.cbz").unlink()
    scan(store, library.parent)
    assert put(client, comic + "/place", page=1) == 204


def test_direction_for_a_series(client, store, library):
    make_comic(library / "Good v02.cbz", colour=5)
    make_comic(library / "GOOD v03.cbz", colour=6)
    scan(store, library.parent)
    sign_in(client)
    assert put(client, "/api/series/direction", library="main", key="good", direction="ltr") == 204
    assert {r["direction"] for r in rows(store).values()} == {"ltr"}
    assert put(client, "/api/series/direction", library="main", key="good", direction="rtl") == 204
    assert sorted(t for t, r in rows(store).items() if r["direction"] == "rtl") == ["GOOD v03", "Good v02", "Good, Vol. 1"]
    assert put(client, "/api/series/direction", library="main", key="none", direction="rtl") == 404
    assert put(client, "/api/series/direction", library="main", key="", direction="rtl") == 404


def test_new_calls_need_a_session(client, store):
    url = "/api/comics/" + rows(store)["Good, Vol. 1"]["id"]
    assert put(client, url + "/finished", finished=True) == 401
    assert client.post(url + "/reading", json={"seconds": 1, "pages": 1}).status_code == 401
    assert put(client, "/api/series/direction", library="main", key="good", direction="ltr") == 401
    assert client.get("/api/home").status_code == 401


# --- list and Home ---

def test_list_and_opened_comic(client, store, library):
    make_comic(library / "good v02.cbz", colour=5)
    scan(store, library.parent)
    sign_in(client)
    listed = {c["title"]: c for c in client.get("/api/comics").json()}
    good, second, other = listed["Good, Vol. 1"], listed["good v02"], listed["Other Vol. 3"]
    assert good["series"] == second["series"] and good["series_key"] == second["series_key"] == "good"
    assert (good["position"], second["position"], second["series_index"]) == (0, 1, 2)
    assert good["authors"] == ["An Author"] and good["genres"] == ["Manga"]
    assert good["place"] is None and good["finished"] is None and good["cover_version"]
    assert "description" not in good and "path" not in good and "fingerprint" not in good
    opened = client.get("/api/comics/" + good["id"]).json()
    assert opened["next"] == second["id"] and opened["description"] == "" and len(opened["pages"]) == 2
    assert client.get("/api/comics/" + second["id"]).json()["next"] is None
    assert client.get("/api/comics/" + other["id"]).json()["next"] is None


def test_home_shows_the_panel_where_reading_stopped(client, store, comic):
    def stop():
        shelves = {s["name"]: s["comics"] for s in client.get("/api/home").json()}
        return shelves["Continue reading"][0]["stop"]
    put(client, comic + "/place", page=1, panel=1)
    assert stop() == {"page": 1, "width": None, "height": None, "box": None}        # not processed yet
    work(store, client.app.state.library / "comics")
    assert stop() == {"page": 1, "width": 900, "height": 1200, "box": {"x": 0, "y": 0, "w": .5, "h": 1}}   # right to left
    put(client, comic + "/place", page=1, panel=9)
    assert stop()["box"] is None


def test_an_old_place_does_not_replace_a_newer_one(client, store, comic):
    put(client, comic + "/place", page=1, panel=2)
    assert put(client, comic + "/place", page=0, age=3600) == 204
    assert (progress(store)["page"], progress(store)["panel"]) == (1, 2)
    put(client, comic + "/place", page=0, age=2)    # a slow connection is not an old place
    assert progress(store)["page"] == 0
    put(client, comic + "/finished", finished=True)
    put(client, comic + "/place", page=1, age=3600)
    assert progress(store)["finished"]
    assert put(client, comic + "/place", page=1, age=-1) == 422


def test_another_direction_starts_the_page_again(client, store, library):
    sign_in(client)
    comic = "/api/comics/" + work(store, library)["id"]
    put(client, comic + "/place", page=1, panel=1)
    put(client, comic + "/direction", direction="rtl")      # what it is already
    assert progress(store)["panel"] == 1
    put(client, comic + "/direction", direction="ltr")
    assert (progress(store)["page"], progress(store)["panel"]) == (1, 0)
