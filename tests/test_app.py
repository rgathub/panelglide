import io
import json
import multiprocessing
import os
import shutil
import threading
import time
import weakref
import zipfile

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from panelglide import worker
from panelglide.archive import ArchiveError, list_pages, why
from panelglide.detect import Detection
from panelglide.libraries import Folders
from panelglide.order import Box
from panelglide.pages import PageCache
from panelglide.scan import LibraryUnavailable, from_names, scan
from panelglide.store import MAX_ATTEMPTS, Store
from panelglide.web import Scanner, create_app

OPF = """<package xmlns="http://www.idpf.org/2007/opf"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:title>Good, Vol. 1</dc:title><dc:creator>An Author</dc:creator><dc:subject>Manga</dc:subject>
<meta name="calibre:series" content="Good"/><meta name="calibre:series_index" content="1"/></metadata></package>"""


def make_comic(path, pages=2, colour=0, bad=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        for i in range(pages):
            out = io.BytesIO()
            Image.new("RGB", (900, 1200), (colour, i, 0)).save(out, "PNG")
            z.writestr(f"{i}.png", b"broken" if i == bad else out.getvalue())


class Detector:
    device = "cpu"

    def __init__(self, hook=lambda: None):
        self.hook = hook

    def detect(self, rgb):
        self.hook()
        return Detection([Box(0, 0, .5, 1), Box(.5, 0, .5, 1)], .9, "panels")


@pytest.fixture
def library(tmp_path):
    root = tmp_path / "comics"
    make_comic(root / "A" / "Good (1)" / "good.cbz")
    (root / "A" / "Good (1)" / "metadata.opf").write_text(OPF, "utf-8")
    make_comic(root / "B" / "Other Vol. 3 (2)" / "other - B.cbz", colour=9)
    return root


def mount(store, folder="comics"):
    """Make the library from before version 9 the one in this folder of the mount, as tests have it."""
    with store.db() as db:
        db.execute("UPDATE libraries SET folder=?, removed=0 WHERE id='main'", (folder,))
    return store


@pytest.fixture
def store(tmp_path):
    return mount(Store(tmp_path / "data"))


def rows(store):
    with store.db() as db:
        return {r["title"]: dict(r) for r in db.execute("SELECT * FROM comics")}


def work(store, library, detector=None):
    store.set_finding(True)
    comic = store.claim()
    worker.process(store, library.parent, comic, detector or Detector())
    return store.comic(comic["id"])


# --- scanning ---

def test_scan_reads_metadata_or_names(store, library):
    assert scan(store, library.parent)["added"] == 2
    good, other = rows(store)["Good, Vol. 1"], rows(store)["Other Vol. 3"]
    assert (good["series"], good["series_index"], good["authors"], good["direction"]) == ("Good", 1, "An Author", "rtl")
    assert (other["series"], other["series_index"], other["authors"], other["direction"]) == ("Other", 3, "B", "ltr")
    assert not any(scan(store, library.parent).values())


def test_names_without_calibre_folders():
    assert from_names("Saga v03.cbz")["series_index"] == 3
    assert from_names("Saga.cbz") == {"title": "Saga", "authors": "", "series": "", "series_index": None,
                                      "direction": "ltr"}


def test_moved_comic_keeps_its_id_and_panels(store, library):
    scan(store, library.parent)
    before = work(store, library)
    (library / "New").mkdir()
    shutil.move(library / before["path"], library / "New" / "renamed.cbz")
    counts = scan(store, library.parent)
    after = store.comic(before["id"])
    assert counts["moved"] == 1 and counts["added"] == counts["missing"] == 0
    assert after["path"] == "New/renamed.cbz" and after["state"] == "done" and after["direction"] == "rtl"


def test_copies_are_separate_comics(store, library):
    shutil.copy(library / "A/Good (1)/good.cbz", library / "copy.cbz")
    assert scan(store, library.parent)["added"] == 3


def test_changed_contents_are_queued_again(store, library):
    scan(store, library.parent)
    done = work(store, library)
    path = library / done["path"]
    os.utime(path, (1, 1))
    assert scan(store, library.parent)["changed"] == 0 and store.comic(done["id"])["state"] == "done"
    make_comic(path, pages=3)
    assert scan(store, library.parent)["changed"] == 1 and store.comic(done["id"])["state"] == "queued"


def test_removed_comic_is_missing_and_comes_back(store, library):
    scan(store, library.parent)
    path = library / "A/Good (1)/good.cbz"
    data = path.read_bytes()
    path.unlink()
    assert scan(store, library.parent)["missing"] == 1 and rows(store)["Good, Vol. 1"]["missing"]
    path.write_bytes(data)
    scan(store, library.parent)
    assert not rows(store)["Good, Vol. 1"]["missing"]


def test_unmounted_library_changes_nothing(store, library, tmp_path):
    scan(store, library.parent)
    (tmp_path / "empty").mkdir()
    for folder in ("empty", "nowhere"):
        with pytest.raises(LibraryUnavailable):
            scan(store, tmp_path / folder)
    assert not any(r["missing"] for r in rows(store).values())


# --- worker ---

def test_worker_saves_panels_in_reading_order_and_leaves_the_library_alone(store, library):
    def contents():
        return {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in library.rglob("*") if p.is_file()}

    before = contents()
    scan(store, library.parent)
    comic = work(store, library)
    saved = json.loads((store.panels / f"{comic['id']}.json").read_text("utf-8"))
    assert comic["state"] == "done" and saved["direction"] == "rtl" and saved["detector"] == "pair-1"
    assert saved["pages"][0] == {
        "name": "0.png", "width": 900, "height": 1200, "mode": "panels", "reason": "", "confidence": .9,
        "panels": [{"x": .5, "y": 0, "w": .5, "h": 1}, {"x": 0, "y": 0, "w": .5, "h": 1}]}
    assert contents() == before and not list(store.panels.glob("*.tmp"))


def test_damaged_page_is_shown_whole(store, tmp_path):
    make_comic(tmp_path / "c" / "x.cbz", pages=3, bad=1)
    scan(mount(store, "c"), tmp_path)
    comic = work(store, tmp_path / "c")
    assert comic["state"] == "done" and comic["unsure_pages"] == 1
    assert [p["mode"] for p in store.read_panels(comic["id"])["pages"]] == ["panels", "full", "panels"]


def test_comic_with_mostly_unreadable_pages_is_not_marked_done(store, library, monkeypatch):
    def broken(path, name):
        raise ArchiveError("7-Zip failed")
    monkeypatch.setattr(worker, "read_page", broken)
    scan(store, library.parent)
    comic = work(store, library)
    assert comic["state"] == "failed" and "2 of 2 pages" in comic["error"]


def test_unreadable_comic_fails_with_a_reason_and_can_be_retried(store, tmp_path):
    (tmp_path / "c").mkdir()
    (tmp_path / "c" / "x.cbz").write_bytes(b"junk")
    scan(mount(store, "c"), tmp_path)
    comic = work(store, tmp_path / "c")
    assert comic["state"] == "failed" and "not a ZIP" in comic["error"]
    store.retry(comic["id"])
    assert store.comic(comic["id"])["state"] == "queued"


def test_pause_stops_after_the_current_page(store, library):
    scan(store, library.parent)
    comic = work(store, library, Detector(lambda: store.set_finding(False)))
    assert (comic["state"], comic["pages_done"], comic["attempts"]) == ("queued", 0, 0)
    assert store.read_panels(comic["id"]) is None


def test_file_replaced_during_processing_is_not_saved_as_done(store, library):
    scan(store, library.parent)
    path = library / "A/Good (1)/good.cbz"
    comic = work(store, library, Detector(lambda: os.utime(path, (5, 5))))
    assert comic["state"] == "failed" and "changed" in comic["error"]


def test_comic_that_keeps_crashing_the_worker_is_given_up(store, library):
    scan(store, library.parent)
    store.set_finding(True)
    first = store.claim()
    for _ in range(MAX_ATTEMPTS - 1):
        store.recover()
        assert store.claim()["id"] == first["id"]
    store.recover()
    assert store.comic(first["id"])["state"] == "failed" and store.claim()["id"] != first["id"]


# --- web ---

@pytest.fixture
def client(store, library):
    scan(store, library.parent)
    with TestClient(create_app(store, library.parent, "secret")) as c:
        yield c


def sign_in(client, password="secret", name="admin"):
    return client.post("/api/login", json={"name": name, "password": password}).status_code


def test_login_limit(client):
    assert [sign_in(client, "wrong") for _ in range(6)] == [401] * 5 + [429]
    assert sign_in(client) == 429


def test_logout_ends_the_session(client, store, library):
    assert sign_in(client) == 200
    cookie = {"panelglide": client.cookies["panelglide"]}
    again = TestClient(create_app(store, library.parent), cookies=cookie)
    assert again.get("/api/status").status_code == 200
    client.post("/api/logout")
    assert again.get("/api/status").status_code == 401


def test_reading(client, store, library):
    sign_in(client)
    comics = client.get("/api/comics").json()
    assert [c["title"] for c in comics] == ["Good, Vol. 1", "Other Vol. 3"] and "path" not in comics[0]
    other = comics[1]["id"]
    assert client.get(f"/api/comics/{other}").json()["pages"] == [{"name": "0.png"}, {"name": "1.png"}]
    store.set_finding(True)
    assert store.claim()["id"] == other  # opening it moved it to the front
    store.release(other)
    page = client.get(f"/api/comics/{other}/pages/1?width=500")
    assert page.headers["content-type"] == "image/jpeg"
    assert Image.open(io.BytesIO(page.content)).size == (800, 1067)
    assert client.get(f"/api/comics/{other}/pages/1?width=500").content == page.content
    assert client.get(f"/api/comics/{other}/pages/2").status_code == 404
    assert client.get("/api/comics/nope").status_code == 404
    assert client.put(f"/api/comics/{other}/place", json={"page": 1}).status_code == 204
    work(store, library)
    opened = client.get(f"/api/comics/{other}").json()
    assert opened["place"] == {"page": 1, "panel": 0} and len(opened["pages"][0]["panels"]) == 2


def test_worker_switch_is_remembered_and_starts_paused(client, store):
    sign_in(client)
    assert client.get("/api/status").json()["libraries"][0]["running"] is False
    client.put("/api/libraries/main/finding", json={"running": True})
    assert client.get("/api/status").json()["libraries"][0]["running"] is Store(store.data).finding("main") is True


def test_changing_direction_reorders_the_saved_panels(client, store, library):
    sign_in(client)
    comic = work(store, library)["id"]
    before = store.read_panels(comic)
    url = f"/api/comics/{comic}/direction"
    assert client.put(url, json={"direction": "ltr"}).status_code == 204
    after = store.read_panels(comic)
    assert store.comic(comic)["direction"] == after["direction"] == "ltr" and store.comic(comic)["state"] == "done"
    assert after["pages"][0]["panels"] == before["pages"][0]["panels"][::-1]
    client.put(url, json={"direction": "rtl"})
    assert store.read_panels(comic) == before
    assert client.put(url, json={"direction": "up"}).status_code == 422


class Unsure(Detector):
    def __init__(self, *boxes):
        super().__init__()
        self.boxes = list(boxes)

    def detect(self, rgb):
        return Detection(self.boxes, .55, "full", "models unsure")


def test_an_unsure_page_is_whole_but_keeps_the_boxes_found(client, store, library):
    sign_in(client)
    left, right = {"x": 0, "y": 0, "w": .5, "h": 1}, {"x": .5, "y": 0, "w": .5, "h": 1}
    comic = work(store, library, Unsure(Box(0, 0, .5, 1), Box(.5, 0, .5, 1)))["id"]
    page = client.get(f"/api/comics/{comic}").json()["pages"][0]
    assert (page["mode"], page["panels"], page["maybe"]) == ("full", [], [right, left])      # in reading order
    assert store.comic(comic)["unsure_pages"] == store.comic(comic)["page_count"]
    client.put(f"/api/comics/{comic}/direction", json={"direction": "ltr"})
    assert store.read_panels(comic)["pages"][0]["maybe"] == [left, right]


class HalfSure(Unsure):
    def detect(self, rgb):
        return Detection(self.boxes, .55, "full", "models unsure", .8)


def test_how_sure_the_finder_must_be_in_a_library(client, store, library):
    sign_in(client)
    comic = work(store, library, HalfSure(Box(0, 0, .5, 1), Box(.5, 0, .5, 1)))["id"]
    url, count = "/api/libraries/main/splitting", store.comic(comic)["page_count"]

    def page(number=0):
        return client.get(f"/api/comics/{comic}").json()["pages"][number]

    def unsure():
        return client.get(f"/api/comics/{comic}").json()["unsure_pages"]

    def asked():
        return client.get("/api/status").json()["libraries"][0]["sure"]
    assert asked() == 85 and page()["mode"] == "full" and unsure() == count
    for sure, mode in ((80, "panels"), (90, "full"), (70, "panels")):
        assert client.put(url, json={"sure": sure}).status_code == 204
        assert (page()["mode"], unsure(), asked()) == (mode, 0 if mode == "panels" else count, sure)
        assert page()["panels"] == (page()["maybe"] if mode == "panels" else [])
    version = client.get(f"/api/comics/{comic}").json()["version"]
    assert client.put(f"/api/comics/{comic}/pages/0/panels", params={"version": version}, json={"mode": "full"}).status_code == 204     # what a person said stays
    assert page()["mode"] == "full" and page(1)["mode"] == "panels" and unsure() == 0
    for wrong in ({"sure": 69}, {"sure": 91}, {}):
        assert client.put(url, json=wrong).status_code == 422
    assert client.put("/api/libraries/none/splitting", json={"sure": 80}).status_code == 404


def test_without_a_setting_85_percent_is_enough(client, store, library):
    sign_in(client)

    class Sure(Unsure):
        def detect(self, rgb):
            return Detection(self.boxes, .55, "full", "models unsure", .86)
    comic = work(store, library, Sure(Box(0, 0, .5, 1), Box(.5, 0, .5, 1)))["id"]
    found = client.get(f"/api/comics/{comic}").json()
    assert found["pages"][0]["mode"] == "panels" and found["unsure_pages"] == 0
    store.set("splitting:main", {"on": False, "sure": 90})       # as version 1.4 kept it
    found = client.get(f"/api/comics/{comic}").json()
    assert found["pages"][0]["mode"] == "full" and found["unsure_pages"] == len(found["pages"])


@pytest.fixture
def rescanning(store, library):
    """Signed in, with scans that are done when the answer comes, and all comics done."""
    scanner = Scanner(store, library.parent)
    scanner.start = scanner.run
    scanner.run()
    c = TestClient(create_app(store, library.parent, "secret", scanner=scanner))
    sign_in(c)
    for _ in rows(store):
        work(store, library)
    return c


def older(client):
    return client.get("/api/status").json()["libraries"][0]["older"]


def from_before(store):
    """As version 1.3 left the comics."""
    with store.db() as db:
        return db.execute("UPDATE comics SET splits=NULL").rowcount


def rescan(client):
    assert client.post("/api/libraries/main/scan").status_code == 202


def states(store):
    return {title: (r["state"], r["priority"]) for title, r in rows(store).items()}


def test_a_rescan_finds_the_panels_of_older_comics_again(rescanning, store):
    client = rescanning
    done = states(store)
    assert older(client) == 0 and {state for state, _ in done.values()} == {"done"}
    rescan(client)
    assert states(store) == done
    count = from_before(store)
    store.set_finding(False)
    rescan(client)
    assert older(client) == count == len(done) and states(store) == done           # none while the finder is off
    store.set_finding(True)
    client.post("/api/scan")
    assert states(store) == done          # nor by the scans of every day
    rescan(client)
    assert older(client) == 0 and set(states(store).values()) == {("queued", -1)}
    for comic in rows(store).values():
        assert store.asked(comic["id"])
        assert client.get(f"/api/comics/{comic['id']}").json()["pages"][0]["mode"] == "panels"      # those from before serve meanwhile
    store.set_finding(False)
    assert {state for state, _ in states(store).values()} == {"done"} and older(client) == count


def test_an_older_comic_that_fails_is_not_tried_at_every_rescan(rescanning, store):
    client = rescanning
    count = from_before(store)
    rescan(client)
    for _ in range(count):
        store.fail(store.claim()["id"], "2 of 2 pages could not be read")
    assert {(r["state"], r["splits"], bool(r["error"])) for r in rows(store).values()} == {("done", None, True)}
    assert older(client) == 0
    rescan(client)
    assert {state for state, _ in states(store).values()} == {"done"}
    one = rows(store)["Other Vol. 3"]["id"]
    client.post(f"/api/comics/{one}/process")           # on its page it can still be tried
    assert store.comic(one)["state"] == "queued"


def test_a_new_file_does_not_wait_behind_all_others(rescanning, store, library):
    client = rescanning
    from_before(store)
    make_comic(library / "B" / "Other Vol. 3 (2)" / "other - B.cbz", pages=3, colour=77)
    rescan(client)
    assert states(store) == {"Good, Vol. 1": ("queued", -1), "Other Vol. 3": ("queued", 0)}
    make_comic(library / "A" / "Good (1)" / "good.cbz", pages=3, colour=78)      # also while it waits to be found again
    rescan(client)
    assert states(store)["Good, Vol. 1"] == ("queued", 0)


def test_panels_of_one_comic_while_its_library_is_off(client, store, library):
    sign_in(client)
    scan(store, library.parent)
    one, other = (rows(store)[t]["id"] for t in ("Good, Vol. 1", "Other Vol. 3"))
    url = f"/api/comics/{one}"
    assert not store.wanted() and store.claim() is None and client.get(url).json()["finding"] is False
    assert client.post(f"{url}/process").status_code == 204
    assert store.wanted() and client.get(url).json()["finding"] is True and client.get(f"/api/comics/{other}").json()["finding"] is False
    comic = store.claim()
    assert comic["id"] == one and store.claim() is None
    worker.process(store, library.parent, comic, Detector())
    assert store.comic(one)["state"] == "done" and not store.asked(one) and not store.wanted()
    client.post(f"{url}/process")           # again, for a comic that is done
    assert store.claim()["id"] == one


def test_an_error_does_not_name_folders_of_the_server(client, store, library, monkeypatch):
    sign_in(client)
    scan(store, library.parent)
    store.set_finding(True)
    comic = store.claim()
    closed = PermissionError(13, "Permission denied", str(library / comic["path"]))
    def refuse(*_):
        raise closed
    monkeypatch.setattr(worker, "list_pages", refuse)
    worker.process(store, library.parent, comic, Detector())
    assert store.comic(comic["id"])["error"] == "Permission denied"
    path = library / "Broken.cbz"
    path.write_bytes(b"not an archive")
    with pytest.raises(ArchiveError) as e:
        list_pages(path)
    assert why(e.value, path) == "not a ZIP or RAR archive: Broken.cbz"
    monkeypatch.setattr("panelglide.web.page_names", refuse)
    other = store.claim()["id"]
    answer = client.get(f"/api/comics/{other}")
    assert (answer.status_code, answer.json()["detail"]) == (422, "Cannot read this comic: Permission denied")


def test_switching_the_finder_off_also_drops_the_comics_asked_for(client, store, library):
    sign_in(client)
    scan(store, library.parent)
    comic = rows(store)["Good, Vol. 1"]["id"]
    client.post(f"/api/comics/{comic}/process")
    worker.process(store, library.parent, store.claim(), Detector(lambda: store.set_finding(False, "main")))
    assert store.comic(comic)["state"] == "queued" and not store.wanted()


@pytest.mark.parametrize("claimed", [False, True])
def test_a_request_that_is_dropped_leaves_a_done_comic_done(client, store, library, claimed):
    sign_in(client)
    comic = work(store, library)["id"]
    store.set_finding(False)
    client.post(f"/api/comics/{comic}/process")
    if claimed:
        worker.process(store, library.parent, store.claim(), Detector(lambda: store.set_finding(False)))
    else:
        store.set_finding(False)
    now = store.comic(comic)
    assert now["state"] == "done" and now["pages_done"] == now["page_count"] > 0 and not store.wanted()


def test_removing_a_library_drops_the_comics_asked_for(client, store, library):
    sign_in(client)
    scan(store, library.parent)
    comic = rows(store)["Good, Vol. 1"]["id"]
    client.post(f"/api/comics/{comic}/process")
    store.remove_library("main")
    assert not store.asked(comic)


def test_a_comic_asked_for_that_fails_is_not_tried_for_ever(client, store, library):
    sign_in(client)
    scan(store, library.parent)
    comic = rows(store)["Good, Vol. 1"]["id"]
    client.post(f"/api/comics/{comic}/process")
    store.claim()
    store.fail(comic, "broken")
    assert not store.asked(comic)


def test_the_page_says_why_the_finder_did_not_start(client, store, library, monkeypatch):
    class Stop(threading.Event):
        def wait(self, timeout=None):
            self.set()

    sign_in(client)
    scan(store, library.parent)
    url = f"/api/comics/{rows(store)['Good, Vol. 1']['id']}"
    client.post(f"{url}/process")
    monkeypatch.setattr(worker, "Pair", Failing)
    monkeypatch.setattr(worker.threading, "Event", Stop)
    monkeypatch.setattr(worker.signal, "signal", lambda *_: None)
    worker.run(store, library.parent, None)
    found = client.get(url).json()
    assert (found["finding"], found["finder_problem"]) == (False, "no models")


class Failing:
    def __init__(self, *_):
        raise RuntimeError("no models")


def test_the_panels_from_before_are_used_while_they_are_found_again(client, store, library):
    """Also by a device that keeps the comic, which takes over what it gets here."""
    sign_in(client)
    comic = work(store, library)["id"]
    url = f"/api/comics/{comic}"
    before = client.get(url).json()["pages"]
    assert before[0]["panels"]
    client.post(f"{url}/process")
    assert client.get(url).json()["pages"] == before
    store.claim()
    assert store.comic(comic)["state"] == "processing" and client.get(url).json()["pages"] == before
    store.release(comic)            # the models cannot be loaded, for example
    assert client.get(url).json()["pages"] == before
    with store.db() as db:          # another file now, so they are not its panels
        db.execute("UPDATE comics SET size=size+1 WHERE id=?", (comic,))
    assert client.get(url).json()["pages"] == [{"name": p["name"]} for p in before]


@pytest.mark.parametrize("version", ["1.3", "1.4"])
def test_the_panels_from_before_stay_when_only_the_date_of_the_file_changed(client, store, library, monkeypatch, version):
    sign_in(client)
    comic = work(store, library)
    if version == "1.3":        # which saved no fingerprint
        saved = store.read_panels(comic["id"])
        del saved["comic"]["fingerprint"]
        store.write_json(store.panels / f"{comic['id']}.json", saved)
    os.utime(library / comic["path"], (1, 1))
    scan(store, library.parent)
    url = f"/api/comics/{comic['id']}"
    before = client.get(url).json()["pages"]
    client.post(f"{url}/process")
    assert before[0]["panels"] and client.get(url).json()["pages"] == before
    os.utime(library / comic["path"], (2, 2))
    scan(store, library.parent)             # and once more while it waits
    assert client.get(url).json()["pages"] == before
    store.set_finding(False)
    assert store.comic(comic["id"])["state"] == "done"
    client.post(f"{url}/process")
    monkeypatch.setattr(worker, "read_page", unreadable)
    worker.process(store, library.parent, store.claim(), Detector())
    assert store.comic(comic["id"])["state"] == "done" and client.get(url).json()["pages"] == before


@pytest.mark.parametrize("crash", [False, True])
def test_the_panels_from_before_stay_when_finding_them_again_fails(client, store, library, monkeypatch, crash):
    sign_in(client)
    comic = work(store, library)["id"]
    url = f"/api/comics/{comic}"
    before = client.get(url).json()["pages"]
    client.post(f"{url}/process")
    if crash:
        for _ in range(MAX_ATTEMPTS):
            assert store.claim()["id"] == comic
            store.recover()
    else:
        monkeypatch.setattr(worker, "read_page", unreadable)
        worker.process(store, library.parent, store.claim(), Detector())
    now = store.comic(comic)
    assert now["state"] == "done" and now["error"] and not store.asked(comic)
    assert before[0]["panels"] and client.get(url).json()["pages"] == before
    monkeypatch.undo()
    client.post(f"{url}/process")
    worker.process(store, library.parent, store.claim(), Detector())
    assert store.comic(comic)["state"] == "done" and not store.comic(comic)["error"]


def test_a_page_that_cannot_be_read_this_time_keeps_its_panels(client, store, library, monkeypatch):
    sign_in(client)
    comic = work(store, library)["id"]
    url = f"/api/comics/{comic}"
    before, read = client.get(url).json()["pages"], worker.read_page
    assert len(before) > 1
    client.post(f"{url}/process")
    monkeypatch.setattr(worker, "read_page", lambda path, name: unreadable() if name == before[0]["name"] else read(path, name))
    worker.process(store, library.parent, store.claim(), Detector())
    assert not store.comic(comic)["error"]      # it did not fail as a whole
    assert client.get(url).json()["pages"] == before


def unreadable(*_):
    raise ArchiveError("not now")


@pytest.mark.parametrize("detector", [Detector(), Unsure(Box(0, 0, 1, 1)), Unsure()])
def test_only_a_page_with_unsure_panels_keeps_boxes(store, library, detector):
    scan(store, library.parent)
    comic = work(store, library, detector)["id"]
    assert not any("maybe" in p for p in store.read_panels(comic)["pages"])


def test_changing_direction_while_processing_starts_the_comic_again(store, library):
    scan(store, library.parent)
    comic = work(store, library, Detector(lambda: store.set_direction(rows(store)["Good, Vol. 1"]["id"], "ltr")))
    assert comic["state"] == "queued" and comic["direction"] == "ltr" and not store.read_panels(comic["id"])


def test_models_are_loaded_only_while_there_is_work(store, library, monkeypatch):
    loaded = []

    class Pair(Detector):
        warnings = []

        def __init__(self, *_):
            super().__init__()
            loaded.append(weakref.ref(self))

    class Stop(threading.Event):
        def wait(self, timeout=None):
            waits.append(bool(loaded and loaded[-1]()))
            if store.finding():
                store.set_finding(False)
            else:
                self.set()

    waits = []
    monkeypatch.setattr(worker, "Pair", Pair)
    monkeypatch.setattr(worker.threading, "Event", Stop)
    monkeypatch.setattr(worker.signal, "signal", lambda *_: None)
    store.set_finding(True)
    scan(store, library.parent)
    worker.run(store, library.parent, None)
    assert {r["state"] for r in rows(store).values()} == {"done"}
    assert len(loaded) == 1 and waits == [True, False]  # kept while the queue is briefly empty, freed when paused


def test_cache_stays_under_its_limit(store, library):
    scan(store, library.parent)
    comic = rows(store)["Good, Vol. 1"]
    cache = PageCache(store.data / "cache", 9000)
    for width in (400, 800, 1200):
        cache.get(library / comic["path"], comic, 0, width)
        assert sum(f.stat().st_size for f in cache.folder.iterdir()) <= 9000


def test_the_worker_process_can_be_started(store, library):
    """What it is given goes to a new process, so all of it must be possible to copy."""
    store.set("worker", None)
    started = multiprocessing.get_context("spawn").Process(target=worker.run, args=(store, Folders(library.parent), library, "cpu", 1))
    started.start()
    try:
        end = time.time() + 30
        while store.get("worker") is None:
            assert started.is_alive() and time.time() < end
            time.sleep(.05)
    finally:
        started.kill()
        started.join()


def half_sure(store, library):
    return work(store, library, HalfSure(Box(0, 0, .5, 1), Box(.5, 0, .5, 1)))["id"]


def shown_whole(client, comic):
    return client.get(f"/api/comics/{comic}").json()["unsure_pages"], sum(p["mode"] == "full" for p in client.get(f"/api/comics/{comic}").json()["pages"])


def test_the_count_of_whole_pages_is_right_while_a_comic_waits(client, store, library):
    sign_in(client)
    comic = half_sure(store, library)
    count = store.comic(comic)["page_count"]
    store.set_sureness("main", 70)
    client.post(f"/api/comics/{comic}/process")
    store.set_sureness("main", 85)
    assert shown_whole(client, comic) == (count, count)
    store.set_finding(False)
    assert store.comic(comic)["state"] == "done" and shown_whole(client, comic) == (count, count)


def test_the_count_of_whole_pages_follows_a_comic_to_another_library(client, store, library):
    sign_in(client)
    comic = half_sure(store, library)
    count = store.comic(comic)["page_count"]
    store.set_sureness("main", 70)
    assert shown_whole(client, comic) == (0, 0)
    with store.db() as db:
        db.execute("INSERT INTO libraries (id, name, folder) VALUES ('second', 'Second', 'Second')")
        db.execute("UPDATE comics SET library='second' WHERE id=?", (comic,))
    assert shown_whole(client, comic) == (count, count)


def test_comics_that_are_found_again_wait_behind_new_ones(client, store, library):
    sign_in(client)
    old = work(store, library)["id"]
    store.bump(old)
    with store.db() as db:
        db.execute("UPDATE comics SET splits=NULL, priority=9e9 WHERE id=?", (old,))
    assert store.find_again("main") == 1 and store.asked(old)
    order = []
    while comic := store.claim():
        order.append(comic["id"])
    assert len(order) > 1 and order[-1] == old


@pytest.mark.parametrize("earlier", [True, False])
def test_older_panels_serve_until_found_again_though_the_date_changed(client, store, library, earlier):
    comic = work(store, library)["id"]
    saved = store.read_panels(comic)
    del saved["comic"]["fingerprint"]
    store.write_json(store.panels / f"{comic}.json", saved)
    with store.db() as db:
        db.execute("UPDATE comics SET splits=NULL, mtime=mtime+? WHERE id=?", (5 if earlier else 0, comic))
    assert store.find_again("main") == 1
    with store.db() as db:
        db.execute("UPDATE comics SET mtime=mtime+5 WHERE id=?", (comic,))
    assert store.ready_pages(comic)
    store.set_finding(False)
    assert store.comic(comic)["state"] == "done"


def test_a_name_that_no_text_can_hold_does_not_stop_the_scan(store, library, capsys):
    """Such as one from an old disk, in another encoding."""
    make_comic(library / "A" / "b\udce9.cbz", colour=3)
    make_comic(library / "A\udce9" / "in.cbz", colour=4)
    make_comic(library / "Z" / "last.cbz", colour=5)
    counts = scan(store, library.parent)
    assert counts["added"] == 3 and {"Good, Vol. 1", "last"} <= set(rows(store))
    assert "b\\udce9.cbz" in capsys.readouterr().out
