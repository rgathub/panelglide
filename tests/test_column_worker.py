"""The worker finds columns in magazines, after all comics."""
import threading
import types
import zipfile

import pytest
from helpers import Detector, Looker, make_comic, rows
from PIL import Image

from panelglide import worker
from panelglide.columns import Block
from panelglide.finders import Finders
from panelglide.scan import scan
from panelglide.worker import read_magazine


def magazine(store, library, name="Monthly", **more):
    make_comic(library / "M" / f"{name}.cbz", **{"pages": 3, **more})
    scan(store, library.parent)
    key = rows(store)[name]["id"]
    store.say_magazine([key], True)
    return key


def done(store, library, key, looker=None, panels=None, stopping=lambda: False):
    """Asks for this one, and does it. Returns how many pages were done."""
    store.ask_columns(key)
    comic = store.claim_magazine()
    return read_magazine(store, library.parent, comic, looker or Looker(), panels, stopping)


def state(store, key):
    return store.columns_state(store.comic(key))


def flows(store, key):
    return [p["flow"] for p in store.guided_pages(store.comic(key))]


def test_it_finds_the_columns_of_every_page(store, library):
    key = magazine(store, library)
    assert done(store, library, key) == 3
    assert state(store, key) == {"state": "done", "done": 3, "count": 3, "error": ""}
    pages = store.guided_pages(store.comic(key))
    assert [(p["name"], p["width"], p["height"], len(p["boxes"])) for p in pages] == [(f"{n}.png", 900, 1200, 2) for n in range(3)]


def test_a_very_large_page_is_read_when_the_admin_allows_it(store, library):
    (library / "M").mkdir()
    with zipfile.ZipFile(library / "M" / "Large.cbz", "w") as z, z.open("0.png", "w") as f:
        Image.new("1", (10_100, 10_000)).save(f, "PNG")
    scan(store, library.parent)
    key = rows(store)["Large"]["id"]
    store.say_magazine([key], True)
    done(store, library, key)
    assert state(store, key)["state"] == "failed" or flows(store, key) == [""]
    store.set("largest_page", 125)
    done(store, library, key)
    assert [(p["width"], p["height"], p["flow"]) for p in store.guided_pages(store.comic(key))] == [(10_100, 10_000, "columns")]


def test_a_comic_page_gets_its_panels(store, library):
    key = magazine(store, library)
    done(store, library, key, Looker(lambda n: ([Block("text", .9, .1, .1, .2, .15)], 0.0) if n == 1 else None), Detector())
    assert flows(store, key) == ["columns", "panels", "columns"]


def test_without_the_own_panel_model_the_rest_works(store, library):
    key = magazine(store, library)
    done(store, library, key, Looker(lambda n: ([], 0.0) if n == 1 else None), None)
    assert flows(store, key) == ["columns", "", "columns"]


@pytest.mark.parametrize("pages, bad, found", [(3, 1, ["columns", "", "columns"]), (1, 0, [""])])
def test_a_page_that_cannot_be_read_never_stops_it(store, library, pages, bad, found):
    key = magazine(store, library, pages=pages, bad=bad)
    done(store, library, key)
    assert state(store, key)["state"] == "done" and flows(store, key) == found


def test_an_archive_that_does_not_open_fails_with_the_reason(store, library):
    key = magazine(store, library)
    store.ask_columns(key)
    comic = store.claim_magazine()
    (library / "M" / "Monthly.cbz").write_bytes(b"no archive")
    assert read_magazine(store, library.parent, comic, Looker(), None, lambda: False) == 0
    assert state(store, key)["state"] == "failed" and state(store, key)["error"]


def test_one_whose_library_is_gone_waits(store, library):
    key = magazine(store, library)
    store.ask_columns(key)
    comic = store.claim_magazine()
    library.rename(library.with_name("elsewhere"))
    read_magazine(store, library.parent, comic, Looker(), None, lambda: False)
    assert state(store, key)["state"] == "waiting"


def test_a_file_that_changed_meanwhile_is_not_saved(store, library):
    key = magazine(store, library)
    done(store, library, key, Looker(hook=lambda: make_comic(library / "M" / "Monthly.cbz", pages=4, colour=99)))
    assert state(store, key)["state"] == "failed" and store.guided_pages(store.comic(key)) is None


@pytest.mark.parametrize("change", [lambda store, key: store.say_magazine([key], False), lambda store, key: store.set_guided(False)])
def test_it_is_let_go_before_the_next_page(store, library, change):
    key = magazine(store, library)
    assert done(store, library, key, Looker(hook=lambda: change(store, key))) == 1
    assert store.guided_pages(store.comic(key)) is None and store.claim_magazine() is None


def test_it_is_let_go_when_the_app_stops(store, library):
    key = magazine(store, library)
    assert done(store, library, key, stopping=lambda: True) == 0 and state(store, key)["state"] == "waiting"


# --- the loop ---

class Stop(threading.Event):
    """Ends the worker when it has nothing to do."""
    def wait(self, timeout=None):
        self.set()


@pytest.fixture
def running(store, library, monkeypatch):
    """Runs the worker until it has nothing to do, with stand-ins for the models. Returns what was done, in order."""
    def run(ready=True, guide=None, hook=lambda title: None):
        did = []

        def guided(finders, layout, device, threads, own):
            return types.SimpleNamespace(looker=Looker(), panels=own, device="cpu", warnings=[])

        def noted(real):
            def do(store, library, comic, *more):
                did.append(comic["title"])
                hook(comic["title"])
                return real(store, library, comic, *more)
            return do
        detector = Detector()
        detector.warnings = []
        monkeypatch.setattr(worker, "Pair", lambda *_: detector)
        monkeypatch.setattr(worker, "Guide", guide or guided)
        monkeypatch.setattr(worker, "Layout", lambda folder: types.SimpleNamespace(
            state=lambda: {"state": "ready" if ready else "wrong", "problem": "not the version"}, arriving=lambda: False, file=lambda: folder / "x"))
        monkeypatch.setattr(worker, "process", noted(real_process))
        monkeypatch.setattr(worker, "read_magazine", noted(read_magazine))
        monkeypatch.setattr(worker, "threading", types.SimpleNamespace(Event=Stop))      # not for its threads
        monkeypatch.setattr(worker.signal, "signal", lambda *_: None)
        worker.run(store, library.parent, Finders(store.data / "models"))
        return did
    real_process = worker.process
    return run


def test_comics_go_before_magazines(store, library, running):
    for name in ("One", "Two"):
        magazine(store, library, name, colour=len(name) + ord(name[0]))
    store.set_finding(True)
    store.set_guided(True)

    def add(title):
        if title == "One":
            make_comic(library / "Z" / "New.cbz", colour=200)
            scan(store, library.parent)
    assert running(hook=add)[2:] == ["One", "New", "One", "Two"]


def test_a_comic_does_not_wait_for_a_whole_magazine(store, library, running, monkeypatch):
    monkeypatch.setattr(worker, "LOOK", 0)
    one = magazine(store, library, "One", pages=5, colour=10)
    store.set_finding(True)
    store.ask_columns(one)
    looked = []

    def look():
        looked.append(1)
        if len(looked) == 2:
            make_comic(library / "Z" / "New.cbz", colour=200)
            scan(store, library.parent)
    guide = types.SimpleNamespace(looker=Looker(hook=look), panels=None, device="cpu", warnings=[])
    assert [t for t in running(guide=lambda *_: guide) if t in ("One", "New")] == ["One", "New", "One"]
    assert len(looked) == 5 and flows(store, one) == ["columns"] * 5        # no page twice
    assert state(store, one) == {"state": "done", "done": 5, "count": 5, "error": ""}


def test_one_that_was_left_goes_on_also_when_another_came_between(store, library):
    (one, two), begun, looked = (magazine(store, library, name, colour=n) for n, name in ((10, "One"), (60, "Two"))), worker.Begun(), []

    def go(key, others):
        store.ask_columns(key)
        comic = store.claim_magazine()
        assert comic["id"] == key
        read_magazine(store, library.parent, comic, Looker(hook=lambda: looked.append(key)), None, others=others, begun=begun)
    go(one, lambda: looked.count(one) == 2)
    go(two, lambda: looked.count(two) == 1)
    go(one, lambda: False)
    go(two, lambda: False)
    assert looked.count(one) == looked.count(two) == 3 and not begun.left


def test_leaving_it_for_a_comic_does_not_hide_that_the_worker_ended_on_it(store, library):
    key = magazine(store, library)
    store.ask_columns(key)
    for _ in range(2):      # it ended on it twice
        store.claim_magazine()
        store.recover()
    read_magazine(store, library.parent, store.claim_magazine(), Looker(), None, others=lambda: True)
    assert state(store, key)["state"] == "waiting"
    store.claim_magazine()
    store.recover()
    assert state(store, key)["state"] == "failed"


def test_pages_from_before_a_comic_came_are_not_used_with_another_limit(store, library):
    key, begun, looked = magazine(store, library), worker.Begun(), []
    store.ask_columns(key)

    def go(others):
        return read_magazine(store, library.parent, store.claim_magazine(), Looker(hook=lambda: looked.append(1)), None, others=others, begun=begun)
    assert go(lambda: len(looked) == 2) == 2 and state(store, key)["state"] == "waiting"
    store.set("largest_page", 50)
    assert go(lambda: False) == 3 and len(looked) == 5


def test_magazines_are_done_where_no_panels_are_looked_for(store, library, running):
    key = magazine(store, library)
    store.ask_columns(key)
    assert running() == ["Monthly"] and state(store, key)["state"] == "done"
    assert store.get("guide") == {"device": "cpu", "warning": None}


@pytest.mark.parametrize("broken", ["missing", "cannot be loaded"])
def test_without_a_model_it_is_switched_off_and_comics_go_on(store, library, running, broken):
    key = magazine(store, library)
    store.set_finding(True)
    store.set_guided(True)

    def fails(*_):
        raise RuntimeError("no protobuf")
    did = running(ready=broken != "missing", guide=fails)
    assert len(did) == 2 and "Monthly" not in did and not store.guiding() and store.finding()
    assert store.get("guide")["warning"] == ("not the version" if broken == "missing" else "no protobuf")
    assert not store.get("worker")["warning"] and state(store, key) is None
