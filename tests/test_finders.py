"""The choice between PanelGlide's own model and the two that people download."""
import os
import subprocess
import sys
import threading
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from helpers import Detector, rows, sign_in, work

from panelglide import worker
from panelglide.detect import Detection
from panelglide.finders import FILES, OWN, PAIR, Finders
from panelglide.model import Mirrored, decide
from panelglide.order import Box
from panelglide.scan import scan
from panelglide.store import Store
from panelglide.web import Scanner, create_app

WIDE, NARROW = (.05, .05, .6, .95), (.65, .05, .95, .95)
PAGE = np.zeros((90, 60, 3), np.uint8)


def turned(box):
    return 1 - box[2], box[1], 1 - box[0], box[3]


class Model:
    """Finds these on the page, and those in its mirror image."""
    device = "cpu"

    def __init__(self, page, mirror):
        self.answers, self.seen = [page, mirror], []

    def detect(self, rgb):
        self.seen.append(rgb)
        boxes = self.answers[len(self.seen) - 1]
        return decide([b for _, b in boxes], [s for s, _ in boxes])


def look(page, mirror):
    model = Model(page, mirror)
    return Mirrored(model).detect(PAGE), model


def test_panels_that_the_mirrored_page_has_too():
    found, model = look([(.95, WIDE), (.92, NARROW)], [(.9, turned(NARROW)), (.9, turned(WIDE))])
    assert (found.mode, len(found.boxes), found.confidence) == ("panels", 2, pytest.approx(.92))
    assert len(model.seen) == 2 and model.seen[1].flags["C_CONTIGUOUS"]


def test_it_is_asked_about_the_page_the_other_way_round():
    page = PAGE.copy()
    page[:, 0] = 255
    model = Model([(.95, WIDE), (.95, NARROW)], [])
    Mirrored(model).detect(page)
    assert model.seen[0][0, 0, 0] == model.seen[1][0, -1, 0] == 255 and model.seen[1][0, 0, 0] == 0


def test_less_sure_panels_are_left_to_the_library():
    found, _ = look([(.95, WIDE), (.62, NARROW)], [(.9, turned(WIDE)), (.9, turned(NARROW))])
    assert (found.mode, len(found.boxes), found.sure) == ("full", 2, pytest.approx(.62))
    found, _ = look([(.95, WIDE), (.95, NARROW), (.45, (.1, .1, .3, .3))], [(.9, turned(WIDE)), (.9, turned(NARROW))])
    assert found.sure == pytest.approx(.55)         # another one it half believes in


@pytest.mark.parametrize("mirror", [[], [(.9, turned(WIDE))], [(.9, WIDE), (.9, NARROW)]])
def test_other_panels_in_the_mirrored_page_never_split_it(mirror):
    found, _ = look([(.99, WIDE), (.99, NARROW)], mirror)
    assert (found.mode, len(found.boxes), found.sure) == ("full", 2, 0)       # kept for Fix panels


@pytest.mark.parametrize("page", [[], [(.99, WIDE)]])
def test_a_page_without_panels_is_looked_at_once(page):
    found, model = look(page, [])
    assert found.mode == "full" and not found.sure and len(model.seen) == 1


def put(folder, *names):
    folder.mkdir(exist_ok=True)
    for name in names:
        (folder / name).touch()


@pytest.fixture
def finders(tmp_path):
    return Finders(tmp_path / "models", tmp_path / "app" / "panelglide.onnx")


@pytest.fixture
def fresh(tmp_path):
    return Store(tmp_path / "fresh")


def test_the_own_model_comes_from_the_folder_or_the_app(finders):
    assert finders.missing(OWN) == ["panelglide.onnx"] and finders.missing(PAIR) == ["inkwell.onnx", "koharu.onnx"]
    put(finders.built_in.parent, "panelglide.onnx")
    assert not finders.missing(OWN) and finders.comes_with_the_app(OWN)
    put(finders.folder, "panelglide.onnx", "koharu.onnx")
    assert finders.files(OWN) == [finders.folder / "panelglide.onnx"] and not finders.comes_with_the_app(OWN)
    assert finders.missing(PAIR) == ["inkwell.onnx"]


@pytest.mark.parametrize("app, folder, done, chosen, kept", [
    (True, FILES[PAIR], False, OWN, True),
    (True, FILES[PAIR], True, PAIR, True),              # an update changes nothing by itself
    (True, FILES[PAIR][:1], True, OWN, True),
    (False, FILES[PAIR], False, PAIR, True),
    (False, (), False, OWN, False),
])
def test_what_is_chosen_at_first(finders, fresh, monkeypatch, app, folder, done, chosen, kept):
    put(finders.folder, *folder)
    if app:
        put(finders.built_in.parent, "panelglide.onnx")
    monkeypatch.setattr(Store, "any_done", lambda self: done)
    assert finders.chosen(fresh) == chosen and fresh.get("finder") == (chosen if kept else None)
    put(finders.folder, *FILES[PAIR], *FILES[OWN])
    monkeypatch.setattr(Store, "any_done", lambda self: not done)
    if kept:
        assert finders.chosen(fresh) == chosen


class OwnDetector(Detector):
    name = "own-1"

    def detect(self, rgb):
        return Detection([Box(0, 0, .5, 1), Box(.5, 0, .5, 1)], .7, "full", "models unsure", .7)


@pytest.fixture
def ready(store, library):
    """Signed in, with one comic done by each finder, all model files, and scans that are done when the answer comes."""
    put(store.data / "models", *FILES[OWN], *FILES[PAIR])
    scanner = Scanner(store, library.parent)
    scanner.start = scanner.run
    scanner.run()
    client = TestClient(create_app(store, library.parent, "secret", scanner=scanner))
    sign_in(client)
    store.old = work(store, library)["id"]
    store.new = work(store, library, OwnDetector())["id"]
    return client


def status(client):
    return client.get("/api/status").json()


def mode(client, comic):
    return client.get(f"/api/comics/{comic}").json()["pages"][0]["mode"]


def test_each_finder_has_its_own_number(ready, store):
    url = "/api/libraries/main/splitting"
    assert (status(ready)["libraries"][0]["sure"], status(ready)["least"], status(ready)["most"]) == (85, 70, 90)
    assert mode(ready, store.new) == "panels"           # 70, and 60 is enough for the own model
    assert ready.put(url, json={"sure": 90}).status_code == 204
    assert ready.put(url, json={"sure": 60}).status_code == 422
    assert mode(ready, store.new) == "panels"
    assert ready.put("/api/finder", json={"finder": "own"}).status_code == 204
    assert (status(ready)["libraries"][0]["sure"], status(ready)["least"]) == (60, 50)
    unsure = {c["id"]: c["unsure_pages"] for c in ready.get("/api/comics").json()}
    assert unsure[store.new] == 0
    assert ready.put(url, json={"sure": 75}).status_code == 204
    assert mode(ready, store.new) == "full" and {c["id"]: c["unsure_pages"] for c in ready.get("/api/comics").json()}[store.new] == 2
    ready.put("/api/finder", json={"finder": "pair"})
    assert status(ready)["libraries"][0]["sure"] == 90


def test_a_rescan_does_again_what_another_finder_did(ready, store):
    def waiting():
        return {key for key in (store.old, store.new) if store.comic(key)["state"] == "queued"}
    assert status(ready)["libraries"][0]["older"] == 1
    ready.put("/api/finder", json={"finder": "own"})
    assert status(ready)["libraries"][0]["older"] == 1 and not waiting()
    ready.post("/api/scan")
    assert not waiting()                # not by itself
    ready.post("/api/libraries/main/scan")
    assert waiting() == {store.old} and mode(ready, store.old) == "panels"          # what was there serves meanwhile
    assert status(ready)["libraries"][0]["older"] == 0


def test_a_finder_without_its_files_cannot_be_chosen(ready, store):
    (store.data / "models" / "panelglide.onnx").unlink()
    own, pair = status(ready)["finders"]
    if not own["with_app"]:             # unless this copy of the code has the model
        assert own == {"id": "own", "chosen": False, "missing": ["panelglide.onnx"], "with_app": False}
        assert ready.put("/api/finder", json={"finder": "own"}).status_code == 409
    assert pair == {"id": "pair", "chosen": True, "missing": [], "with_app": False}
    assert ready.put("/api/finder", json={"finder": "other"}).status_code == 422 and store.get("finder") == "pair"


def test_another_choice_takes_away_the_warning_about_the_first(ready, store):
    store.set("worker", {"device": "cpu", "warning": "Model files missing"})
    ready.put("/api/finder", json={"finder": "own"})
    assert store.get("worker") == {"device": "cpu", "warning": None}


def test_the_worker_changes_between_two_comics(store, library, finders, monkeypatch):
    made = []

    def make(kind, name):
        class One(kind):
            warnings = ()

            def __init__(self, *_):
                super().__init__(lambda: store.set("finder", "own"))
                made.append(name)
        return One

    class Stop(threading.Event):
        def wait(self, timeout=None):
            self.set()
    monkeypatch.setattr(worker, "Pair", make(Detector, "pair"))
    monkeypatch.setattr(worker, "Own", make(OwnDetector, "own"))
    monkeypatch.setattr(worker.threading, "Event", Stop)
    monkeypatch.setattr(worker.signal, "signal", lambda *_: None)
    store.set_finding(True)
    scan(store, library.parent)
    worker.run(store, library.parent, finders)
    assert made == ["pair", "own"] and {r["finder"] for r in rows(store).values()} == {"pair-1", "own-1"}


@pytest.mark.parametrize("copying", [True, False])
def test_finding_stays_on_while_a_model_is_still_copied(store, library, monkeypatch, copying):
    tries = []

    class Stop(threading.Event):
        def wait(self, timeout=None):
            for name in FILES[PAIR]:        # the copy is complete, or was broken all along
                os.utime(store.data / "models" / name, (0, 0))
            if not store.wanted():
                self.set()

    def load(*_):
        tries.append(1)
        if copying and len(tries) > 1:
            detector = Detector()
            detector.warnings = ()
            return detector
        raise RuntimeError("half a file")
    if copying:
        (store.data / "models" / "koharu.onnx").touch()
        os.utime(store.data / "models" / "koharu.onnx")
    monkeypatch.setattr(worker, "Pair", load)
    monkeypatch.setattr(worker.threading, "Event", Stop)
    monkeypatch.setattr(worker.signal, "signal", lambda *_: None)
    store.set_finding(True)
    scan(store, library.parent)
    seen = []

    def process(*_):
        seen.append(store.finding())
        store.set_finding(False)
        return 0
    monkeypatch.setattr(worker, "process", process)
    worker.run(store, library.parent, Finders(store.data / "models"))
    assert (len(tries), seen) == ((2, [True]) if copying else (1, []))
    assert bool(store.get("worker")["warning"]) is not copying


def test_the_timing_tool_starts(tmp_path):
    """It is run by hand, so nothing else tells when what it uses has changed."""
    if Finders(tmp_path).comes_with_the_app(OWN):
        pytest.skip("this copy of the code has the model, which takes long")
    tool = Path(__file__).parents[1] / "tools" / "speed.py"
    said = subprocess.run([sys.executable, tool, tmp_path, "cpu"], env={**os.environ, "PYTHONPATH": str(tool.parents[1] / "src")}, capture_output=True, text=True, timeout=60)
    assert not said.returncode and [line.split()[0] for line in said.stdout.splitlines()] == ["panelglide.onnx", "inkwell.onnx", "koharu.onnx"], said.stderr


def test_missing_files_are_named(finders):
    for make, name in ((worker.Own, "panelglide.onnx"), (worker.Pair, "inkwell.onnx, koharu.onnx")):
        with pytest.raises(FileNotFoundError, match=name):
            make(finders)


def test_a_page_kept_from_another_finder_is_not_split_by_this_ones_rule(ready, store, library, monkeypatch):
    """One that could not be read this time. The two models were 70% sure of it, too little for them and enough for our own."""
    class Unsure(OwnDetector):
        name = "pair-1"
    store.retry(store.old)
    work(store, library, Unsure())
    assert mode(ready, store.old) == "full"
    read, first = worker.read_page, store.read_panels(store.old)["pages"][0]["name"]

    def broken(path, name, *_):
        if name == first:
            raise worker.ArchiveError("damaged")
        return read(path, name)
    monkeypatch.setattr(worker, "read_page", broken)
    store.retry(store.old)
    work(store, library, OwnDetector())
    pages = ready.get(f"/api/comics/{store.old}").json()["pages"]
    assert [p["mode"] for p in pages] == ["full"] + ["panels"] * (len(pages) - 1) and len(pages[0]["maybe"]) == 2


def test_a_rescan_without_the_model_files_leaves_what_is_done(ready, store):
    for name in (*FILES[OWN], *FILES[PAIR]):
        (store.data / "models" / name).unlink()
    store.set("finder", "pair")
    assert status(ready)["libraries"][0]["older"] == 0
    ready.post("/api/libraries/main/scan")
    assert store.comic(store.new)["state"] == "done"


def test_comics_that_wait_to_be_done_again_count_for_the_first_choice(ready, store):
    assert store.any_done()
    with store.db() as db:
        db.execute("UPDATE comics SET state='queued'")
    assert store.any_done()
