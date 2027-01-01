"""The worker makes the next pages ready while the model looks at one."""
import threading
import time

import pytest
from helpers import Detector, Looker, make_comic, rows
from test_column_worker import magazine

from panelglide import archive, worker
from panelglide.scan import scan


def ahead():
    return [t for t in threading.enumerate() if t.name.startswith("ahead")]


@pytest.fixture(params=["comic", "magazine"])
def do(request, store, library):
    """Does a comic or a magazine of so many pages, with this called when the model looks at a page. Returns what was found, by page."""
    def run(pages, hook=lambda: None, **more):
        if request.param == "magazine":
            key = magazine(store, library, "Long", pages=pages)
            store.ask_columns(key)
            worker.read_magazine(store, library.parent, store.claim_magazine(), Looker(hook=hook), None, **more)
            return [(p["name"], p["width"], len(p["boxes"])) for p in store.guided_pages(store.comic(key)) or []]

        class Hooked(Detector):
            def detect(self, rgb):
                hook()
                return super().detect(rgb)
        make_comic(library / "A" / "Long.cbz", pages=pages)
        scan(store, library.parent)
        key = rows(store)["Long"]["id"]
        store.ask(key)
        worker.process(store, library.parent, store.claim(), Hooked(), **more)
        return [(p["name"], p["width"], len(p["panels"])) for p in (store.read_panels(key) or {}).get("pages", [])]
    return run


@pytest.fixture
def reads(monkeypatch):
    """The pages that were read, each with whether that was early."""
    seen, real = [], worker.read_page

    def read(path, name, *more):
        seen.append((name, threading.current_thread() is not threading.main_thread()))
        return real(path, name, *more)
    monkeypatch.setattr(worker, "read_page", read)
    return seen


def soon(check):
    end = time.monotonic() + 5
    while not check() and time.monotonic() < end:
        time.sleep(.01)
    return check()


@pytest.mark.parametrize("more, most", [({}, 4), ({"ahead": 1}, 1)])
def test_the_next_pages_are_read_while_the_model_looks_at_one(do, reads, more, most):
    at_first = []

    def look():
        if not at_first:
            soon(lambda: len(reads) > most)
            time.sleep(.1)
            at_first.append(len(reads))
    found = do(9, look, **more)
    assert at_first == [1 + most]
    assert [name for name, *_ in found] == [f"{n}.png" for n in range(9)] and len({tuple(rest) for _, *rest in found}) == 1
    assert sorted(reads) == [(f"{n}.png", True) for n in range(9)] and not ahead()


def test_pages_are_read_at_the_same_time(do, monkeypatch):
    together, real = threading.Barrier(4), worker.read_page

    def read(*more):
        together.wait(5)
        return real(*more)
    monkeypatch.setattr(worker, "read_page", read)
    assert len(do(8)) == 8


def test_a_large_page_is_unpacked_in_its_turn(do, reads, monkeypatch):
    """Several of them at once would take too much memory."""
    where, real = [], worker.decode
    monkeypatch.setattr(worker, "EARLY_PAGE", 1000)
    monkeypatch.setattr(worker, "decode", lambda *more: where.append(threading.current_thread() is threading.main_thread()) or real(*more))
    assert len(do(6)) == 6 and where == [True] * 6 and len(reads) == 6


def test_a_large_file_is_read_in_its_turn(do, reads, monkeypatch):
    monkeypatch.setattr(worker, "EARLY_FILE", 10)
    found = do(3)
    assert [width for _, width, _ in found] == [900] * 3
    assert [name for name, early in reads if not early] == [f"{n}.png" for n in range(3)]


def test_nothing_goes_on_when_it_is_let_go(do, reads):
    looked = []
    do(30, lambda: looked.append(1), stopping=lambda: bool(looked))
    once = len(reads)
    assert once <= 6 and not ahead()
    time.sleep(.1)
    assert len(reads) == once


def test_how_far_it_is_is_saved_once_a_second(do, store, monkeypatch):
    saved, now = [], [1000.0]
    monkeypatch.setattr(worker.time, "monotonic", lambda: now[0])
    for name in ("page_done", "columns_page_done"):
        monkeypatch.setattr(store, name, lambda comic, done, count, real=getattr(store, name): saved.append(done) or real(comic, done, count))

    def look():
        now[0] += .4
    do(9, look)
    assert saved == [1, 4, 7]


def test_a_rar_too(tmp_path):
    from helpers import stored_rar
    stored_rar(tmp_path / "a.cbr", {"1.png": b"x" * 5000})
    with pytest.raises(archive.TooLarge):
        archive.read_page(tmp_path / "a.cbr", "1.png", archive.LARGE, 1000)
    assert len(archive.read_page(tmp_path / "a.cbr", "1.png", archive.LARGE, 5000)) == 5000
