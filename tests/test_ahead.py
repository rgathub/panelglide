"""The worker makes the next pages ready while the model looks at one."""
import gc
import io
import threading
import time
import zipfile

import pytest
from helpers import Detector, Looker, make_comic, rows, stored_rar
from PIL import Image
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


def early():
    return threading.current_thread() is not threading.main_thread()


@pytest.fixture
def reads(monkeypatch):
    """The pages that were read, each with whether that was early."""
    seen, real = [], worker.read_page

    def read(path, name, *more):
        seen.append((name, early()))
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
    monkeypatch.setattr(worker, "decode", lambda *more: where.append(not early()) or real(*more))
    assert len(do(6)) == 6 and where == [True] * 6 and len(reads) == 6


def test_a_large_file_is_read_in_its_turn(do, reads, monkeypatch):
    monkeypatch.setattr(archive, "LIGHT_FILE", 10)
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


@pytest.mark.parametrize("error", [archive.ArchiveError("7-Zip failed"), OSError("away"), MemoryError()], ids=lambda e: type(e).__name__)
def test_a_page_that_fails_early_is_done_again_in_its_turn(do, reads, monkeypatch, error):
    """Several at once have less time and memory each."""
    read = worker.read_page

    def tight(path, name, *more):
        if early() and name == "1.png":
            read(path, name, *more)
            raise error
        return read(path, name, *more)
    monkeypatch.setattr(worker, "read_page", tight)
    assert [width for _, width, _ in do(4)] == [900] * 4
    assert [name for name, was_early in reads if not was_early] == ["1.png"]


def test_it_stops_reading_ahead_when_that_keeps_failing(do, reads, monkeypatch):
    """A file that is slow to unpack would be unpacked several times at once, and each time in vain."""
    read = worker.read_page

    def tight(*more):
        got = read(*more)
        if early():
            raise archive.ArchiveError("took too long")
        return got
    monkeypatch.setattr(worker, "read_page", tight)
    assert [width for _, width, _ in do(20)] == [900] * 20
    assert sum(was_early for _, was_early in reads) <= 8 and sum(not was_early for _, was_early in reads) == 20


def test_a_page_that_cannot_be_shown_leaves_no_memory_taken(do, monkeypatch):
    kept, most, real = set(), [], worker.read_page

    class Data(bytes):
        def __del__(self):
            kept.discard(id(self))

    def read(path, name, *more):
        data = Data(real(path, name, *more)[:2000])      # cut off
        kept.add(id(data))
        most.append(len(kept))
        return data
    monkeypatch.setattr(worker, "read_page", read)
    monkeypatch.setattr(worker.log, "disabled", True)       # pytest keeps what is logged, with the error and all it holds
    gc.disable()        # which would free them at some time
    try:
        do(30)
    finally:
        gc.enable()
    assert len(most) == 30 and max(most) <= 7


def test_only_pictures_that_take_what_their_size_says_are_decoded_early(do, store, library, monkeypatch):
    """A TIFF has parts that can be far larger than itself."""
    out, where, decode, read = io.BytesIO(), [], worker.decode, worker.read_page
    Image.new("RGB", (900, 1200), (77, 1, 99)).save(out, "TIFF")
    monkeypatch.setattr(worker, "read_page", lambda path, name, *more: out.getvalue() if name == "1.png" else read(path, name, *more))
    monkeypatch.setattr(worker, "decode", lambda *more: where.append(early()) or decode(*more))
    assert [width for _, width, _ in do(3)] == [900] * 3 and sorted(where) == [False, True, True]


def test_pages_that_came_from_elsewhere_are_not_read(store, library, reads, monkeypatch):
    make_comic(library / "A" / "Long.cbz", pages=8)
    scan(store, library.parent)
    key = rows(store)["Long"]["id"]
    store.ask(key)
    given = {f"{n}.png": {"name": f"{n}.png", "width": 1, "height": 1, "mode": "full", "reason": "", "confidence": 0, "panels": []} for n in (0, 3, 4, 7)}
    monkeypatch.setattr(store, "given_pages", lambda *_: given)
    worker.process(store, library.parent, store.claim(), Detector())
    assert [(p["name"], p["width"]) for p in store.read_panels(key)["pages"]] == [(f"{n}.png", 1 if n in (0, 3, 4, 7) else 900) for n in range(8)]
    assert sorted(name for name, _ in reads) == ["1.png", "2.png", "5.png", "6.png"]


@pytest.mark.parametrize("threads, ahead", [(0, 4), (1, 1), (3, 3), (16, 4)])       # with 0, all cores are used
def test_how_many_pages_ahead(threads, ahead):
    assert worker.pages_ahead(threads) == ahead


def test_light_reading(tmp_path, monkeypatch):
    """It takes little memory and time, or leaves the page for its turn."""
    monkeypatch.setattr(archive, "LIGHT_FILE", 4000)
    stored_rar(tmp_path / "a.cbr", {"1.png": b"x" * 5000, "2.png": b"x" * 4000})
    with zipfile.ZipFile(tmp_path / "a.cbz", "w") as z:
        z.writestr("1.png", b"x" * 5000)
        z.writestr("2.png", b"x" * 4000)
        z.writestr("3.png", b"x" * 3000, zipfile.ZIP_BZIP2)
        z.writestr("4.png", b"x" * 3000, zipfile.ZIP_LZMA)
    for name, pages in (("a.cbr", ["1.png"]), ("a.cbz", ["1.png", "3.png", "4.png"])):
        for page in pages:
            with pytest.raises(archive.ArchiveError):
                archive.read_page(tmp_path / name, page, archive.LARGE, True)
            assert archive.read_page(tmp_path / name, page)
        assert len(archive.read_page(tmp_path / name, "2.png", archive.LARGE, True)) == 4000
    started, real = [], archive.subprocess.Popen
    monkeypatch.setattr(archive.subprocess, "Popen", lambda args, **more: started.append(args) or real(args, **more))
    for light in (False, True):
        archive.read_page(tmp_path / "a.cbr", "2.png", archive.LARGE, light)
    if archive.os.name == "posix":
        assert int(started[1][3]) * 4 == int(started[0][3])
