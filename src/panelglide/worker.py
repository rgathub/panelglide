"""Background process that finds panels, one comic and one page at a time, and after all comics the columns in magazines.

While the models look at a page, the next ones are made ready on threads, as most of the time goes into unpacking them."""
import logging
import math
import multiprocessing
import os
import signal
import sys
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from typing import NamedTuple

import numpy as np

from .archive import LARGE, ArchiveError, decode, list_pages, read_page, shape, why
from .columns import page_of
from .combine import combine
from .detect import Detection
from .finders import DONE_BY, OWN, PAIR
from .layout import DONE_BY as GUIDED_BY, Layout
from .leftover import complete
from .libraries import Folders
from .log import start
from .model import Mirrored, SecondOpinion, load
from .order import order

log = logging.getLogger(__name__)

UNREADABLE = "unreadable page"
IN_VAIN, READING = 600, 24 * 3600     # seconds that one comic gets for pages that cannot be read, and for reading all of them
IDLE_SECONDS = 60  # keep the models loaded this long when the queue is empty
LOOK = 1        # seconds between two looks for a comic, while a magazine is done
TELL = 1        # seconds between two times that how far it is is saved
AHEAD = 4       # pages that are made ready while the models look at one. More did not make it faster
EARLY_PAGE = 25_000_000     # the most pixels of one that is decoded early. Larger ones are decoded in their turn, or several would take too much memory
EARLY_FORMATS = ["JPEG", "PNG", "WEBP"]     # whose memory goes by those pixels. The parts of a TIFF can be far larger than itself
IN_VAIN_EARLY = 3       # pages that could not be read early, after which the rest of the title is read in turn
KINDS = {OWN: ("own",), PAIR: ("yolo", "rfdetr")}


def any_text():
    """Lets the log take a name in any script. Where the terminal cannot show it, its codes are written instead of stopping."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")


def models(finders, finder, device, threads, warn):
    if missing := finders.missing(finder):
        raise FileNotFoundError(f"Model files missing from {finders.folder}: {', '.join(missing)}")
    return [load(file, kind, device, threads, warn) for kind, file in zip(KINDS[finder], finders.files(finder))]


class Own:
    """PanelGlide's own model."""
    name = DONE_BY[OWN]

    def __init__(self, finders, device="auto", threads=4):
        self.warnings = []
        self.model = Mirrored(*models(finders, OWN, device, threads, self.warnings.append))
        self.device = self.model.device

    def detect(self, rgb):
        return self.model.detect(rgb)


class Pair:
    """The two models that people download."""
    name = DONE_BY[PAIR]

    def __init__(self, finders, device="auto", threads=4):
        self.warnings = []
        self.model = SecondOpinion(*models(finders, PAIR, device, threads, self.warnings.append))
        self.device = self.model.device

    def detect(self, rgb):
        found = self.model.detect(rgb)
        both = combine(rgb, *found.seen) if len(found.seen) == 2 else None      # only where neither was sure
        return both or complete(rgb, found)


class Guide:
    """What magazines need: the optional layout model, and PanelGlide's own for comic pages, if it is there. `own` is that one, if it is loaded already."""

    def __init__(self, finders, layout, device="auto", threads=4, own=None):
        self.warnings = []
        self.looker = load(layout.file(), "layout", device, threads, self.warnings.append)
        self.device = self.looker.device
        self.panels = own or (None if finders.missing(OWN) else Own(finders, device, threads))


class Early(NamedTuple):
    """What was done for a page before its turn: all, only its file, or nothing. The rest is done in its turn, when it has the memory for itself."""
    data: bytes | None = None
    rgb: np.ndarray | None = None


def _early(path, name, most):
    """Errors are not kept: they would hold on to the page. It fails again in its turn, or does not when it is alone."""
    data = None
    try:
        data = read_page(path, name, most, True)
        width, height = shape(data, EARLY_FORMATS)
        if width * height <= EARLY_PAGE:
            return Early(rgb=decode(data, most))
    except (ArchiveError, OSError, MemoryError):
        pass
    return Early(data)


def _ahead(path, names, most, ahead):
    """An `Early` for each page, in order, with so many more on their way. To be closed, which waits for those."""
    pool, waiting, left, failed = ThreadPoolExecutor(ahead, "ahead"), deque(), deque(names), 0
    try:
        while left or waiting:
            while left and len(waiting) <= ahead and failed < IN_VAIN_EARLY:
                waiting.append(pool.submit(_early, path, left.popleft(), most))
            if not waiting:
                left.popleft()
                yield Early()
                continue
            early = waiting.popleft().result()
            failed += early.data is None and early.rgb is None
            yield early
            del early       # or it stays while the next one is waited for
    finally:
        pool.shutdown(cancel_futures=True)


def pages_ahead(threads):
    """Who allows few threads wants the computer for other things. With 0, all its cores are used."""
    return min(AHEAD, threads or AHEAD)


def _picture(path, name, spent, most, ahead):
    """The page as a picture, with its width and height, or None, 0 and 0 if it cannot be read. `ahead` has it next.

    The seconds that this was waited for are added to `spent`. The picture of a very large page is a smaller one: the finders need no more, and OpenCV has limits of its own."""
    began = time.monotonic()
    try:
        early = next(ahead)
        rgb = early.rgb if early.rgb is not None else decode(early.data or read_page(path, name, most), most)
        height, width = rgb.shape[:2]
        if (step := math.ceil(math.sqrt(height * width / LARGE))) > 1:
            rgb = np.ascontiguousarray(rgb[::step, ::step])
        return rgb, width, height
    except ArchiveError as e:
        log.warning("%s %s: %s", path, name, e)
        spent["in vain"] += time.monotonic() - began
        return None, 0, 0
    finally:
        spent["all"] += time.monotonic() - began


class Told:
    """When how far it is was saved: for the first page, and then once a second, as that takes as long as a third of a page."""

    def __init__(self):
        self.at = None

    def due(self):
        now = time.monotonic()
        if self.at is not None and now - self.at < TELL:
            return False
        self.at = now
        return True


def _too_long(spent):
    return spent["in vain"] > IN_VAIN or spent["all"] > READING       # those after it wait


def find_page(path, name, direction, detector, spent, most, ahead):
    """A damaged page is shown whole; it never stops the comic."""
    rgb, width, height = _picture(path, name, spent, most, ahead)
    found = Detection(reason=UNREADABLE) if rgb is None else detector.detect(rgb)
    boxes = [dict(zip("xywh", (round(float(v), 4) for v in b))) for b in order(found.boxes, direction, width > height)]
    page = {"name": name, "width": width, "height": height, "mode": found.mode, "reason": found.reason,
            "confidence": round(float(found.confidence), 3), "panels": boxes if found.mode == "panels" else []}
    # Fix panels starts from these. They are shown while reading only if the finder is as sure of them as the library asks. One box alone is a picture, not panels
    if found.mode == "panels" or len(boxes) < 2:
        return page
    return {**page, "maybe": boxes, **({"sure": round(float(found.sure), 3)} if found.sure else {})}


def _still_there(path, comic):
    """A file replaced meanwhile is left for the next scan to requeue."""
    stat = path.stat()
    if (stat.st_size, int(stat.st_mtime)) != (comic["size"], comic["mtime"]):
        raise ArchiveError("the file changed while it was being read; scan the library again")


def process(store, library, comic, detector, stopping=lambda: False, ahead=AHEAD):
    """Returns the number of pages finished."""
    path, pages = Folders.of(library).path(comic), []
    try:
        names = list_pages(path)
        if not names:
            raise ArchiveError("no pages found")
        given, spent, most, told = store.given_pages(comic, detector.name), {"all": 0, "in vain": 0}, store.largest_page(), Told()
        with closing(_ahead(path, [name for name in names if not given.get(name)], most, ahead)) as early:
            for name in names:
                if stopping() or not store.finds(comic):
                    store.release(comic["id"])
                    return len(pages)
                pages.append(given.get(name) or find_page(path, name, comic["direction"], detector, spent, most, early))
                if _too_long(spent):
                    raise ArchiveError("its pages take too long to be read")
                if told.due() and not store.page_done(comic["id"], len(pages), len(names)):
                    return len(pages)
        unreadable = sum(p["reason"] == UNREADABLE for p in pages)
        if unreadable * 2 > len(pages):
            raise ArchiveError(f"{unreadable} of {len(pages)} pages could not be read")
        if unreadable:      # a page that could be read the last time keeps what was found then
            before = store.found_before(comic, detector.name)
            pages = [before.get(p["name"], p) if p["reason"] == UNREADABLE else p for p in pages]
        _still_there(path, comic)
    except (ArchiveError, OSError) as e:
        if not Folders.of(library).there(comic["folder"]):      # not the comic's fault
            store.release(comic["id"])
            return len(pages)
        store.fail(comic["id"], why(e, path))
        return len(pages)
    store.finish(comic, {
        "schema": 1, "comic": {"path": comic["path"], "size": comic["size"], "mtime": comic["mtime"], "fingerprint": comic["fingerprint"]},
        "detector": detector.name, "direction": comic["direction"], "pages": pages})
    return len(pages)


class Begun:
    """The pages of the last few magazines that were left for a comic, so that they go on from there. They are gone when the worker ends."""
    MOST = 5

    def __init__(self):
        self.left = {}

    def keep(self, mark, *done):
        self.left[mark] = done
        if len(self.left) > self.MOST:
            del self.left[next(iter(self.left))]

    def take(self, mark):
        return self.left.pop(mark, None) or ([], {"all": 0, "in vain": 0})


def read_magazine(store, library, comic, looker, panels, stopping=lambda: False, others=lambda: False, begun=None, ahead=AHEAD):
    """Finds how each page of a magazine is read. `panels` finds those of comic pages, or is None. Returns the number of pages finished.

    When `others` says that a comic waits, it is left, and goes on from what is in `begun` the next time."""
    path, most, begun = Folders.of(library).path(comic), store.largest_page(), begun or Begun()
    mark = comic["fingerprint"], most, panels is None
    pages, spent = begun.take(mark)
    try:
        names = list_pages(path)
        if not names:
            raise ArchiveError("no pages found")
        left, told = names[len(pages):], Told()
        with closing(_ahead(path, left, most, ahead)) as early:
            for name in left:
                if stopping() or not store.guides(comic):
                    store.release_columns(comic)
                    return len(pages)
                if others():
                    begun.keep(mark, pages, spent)
                    store.release_columns(comic, left=True)
                    return len(pages)
                rgb, width, height = _picture(path, name, spent, most, early)
                if rgb is None:
                    page = {"mode": "full", "reason": UNREADABLE}
                else:
                    page = page_of(*looker.detect(rgb), width, height, panels and (lambda rgb=rgb: panels.detect(rgb)))
                pages.append({"name": name, "width": width, "height": height, **page})
                if _too_long(spent):
                    raise ArchiveError("its pages take too long to be read")
                if told.due():
                    store.columns_page_done(comic, len(pages), len(names))
        _still_there(path, comic)
    except (ArchiveError, OSError) as e:
        if not Folders.of(library).there(comic["folder"]):      # not its fault
            store.release_columns(comic)
        else:
            store.fail_columns(comic, why(e, path))
        return len(pages)
    store.finish_columns(comic, {"schema": 1, "finder": GUIDED_BY, "pages": pages})
    return len(pages)


def _away(store, library):
    """The libraries whose folder is not there now."""
    folders = Folders.of(library)
    return [one["id"] for one in store.libraries() if not folders.there(one["folder"])]


def take(store, library):
    """The next comic whose library is there now, or None."""
    return store.claim(_away(store, library))


def run(store, library, finders, device="auto", threads=4, level=None):
    any_text()
    if level:
        start(level)
    try:
        _run(store, library, finders, device, threads)
    except Exception:       # the app starts another one
        log.exception("the worker failed")
        sys.exit(1)


def _guide(store, finders, layout, device, threads, own, magazine):
    """What is needed for magazines, loaded. None if that cannot be: then the magazine waits again, and the settings page says why."""
    state, problem = layout.state(), ""
    if state["state"] != "ready":
        problem = state["problem"] or "The model for magazines is not there"
    else:
        try:
            guide = Guide(finders, layout, device, threads, own)
        except Exception as e:
            problem = str(e)
            log.exception("cannot load the model for magazines")
    if problem:
        log.warning("no columns are found: %s", problem)
        store.release_columns(magazine)
        store.set("guide", {"device": None, "warning": problem})
        return None
    store.set("guide", {"device": guide.device, "warning": "; ".join(dict.fromkeys(guide.warnings)) or None})
    log.info("finding columns on: %s", guide.device)
    return guide


def _run(store, library, finders, device, threads):
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    app = multiprocessing.parent_process()

    def stopping():
        """Also when the app was killed, and could not say so."""
        return stop.is_set() or app is not None and not app.is_alive()

    signal.signal(signal.SIGINT, signal.SIG_IGN)
    if hasattr(os, "nice"):
        os.nice(10)
    store.recover()
    store.set("worker", {"device": None, "warning": None})
    store.set("guide", {"device": None, "warning": None})
    layout = Layout(finders.folder)
    detector, guide, idle_since, begun, looked = None, None, time.monotonic(), Begun(), 0
    ahead = pages_ahead(threads)

    def others():
        """Whether a comic waits. Pages can be quick, so this does not look before each."""
        nonlocal looked
        if time.monotonic() - looked < LOOK:
            return False
        looked = time.monotonic()
        return store.wanted() and store.waits() and store.waits(_away(store, library))

    while not stopping():
        panels, columns = store.wanted(), store.guiding()
        if not panels and not columns:
            detector = guide = None  # gives the GPU memory back
            stop.wait(1)
            continue
        comic = take(store, library) if panels else None
        if comic is None:
            magazine = store.claim_magazine(_away(store, library)) if columns else None
            if magazine is None:
                if time.monotonic() - idle_since > IDLE_SECONDS:
                    detector = guide = None
                stop.wait(2)
                continue
            if guide is None:
                detector = detector if isinstance(detector, Own) else None
                guide = _guide(store, finders, layout, device, threads, detector, magazine)
                if guide is None:
                    if layout.arriving():       # tried again until the copy is complete, or stays broken
                        stop.wait(5)
                    else:
                        store.set_guided(False)
                    continue
            started = time.perf_counter()
            done = read_magazine(store, library, magazine, guide.looker, guide.panels, stopping, others, begun, ahead)
            idle_since = time.monotonic()
            state = (store.columns_state(store.comic(magazine["id"])) or {}).get("state", "let go")
            log.log(logging.WARNING if state == "failed" else logging.INFO, "columns %s: %s (%s pages in %.1f s)", state, magazine["path"], done, time.perf_counter() - started)
            continue
        finder = finders.chosen(store)      # can change between two comics
        if detector is not None and detector.name != DONE_BY[finder]:
            detector = None
        if detector is None:
            guide = None        # never both, unless the detector is a part of it
            try:
                detector = (Own if finder == OWN else Pair)(finders, device, threads)
            except Exception as e:
                store.release(comic["id"])
                store.set("worker", {"device": None, "warning": str(e)})
                if finders.arriving(finder):        # tried again until the copy is complete, or stays broken
                    log.warning("cannot load the models yet: %s", e)
                    stop.wait(5)
                else:
                    log.error("cannot load the models: %s", e, exc_info=not isinstance(e, FileNotFoundError))
                    store.set_finding(False)
                continue
            store.set("worker", {"device": detector.device, "warning": "; ".join(dict.fromkeys(detector.warnings)) or None})
            log.info("finding panels on: %s", detector.device)
            for warning in dict.fromkeys(detector.warnings):
                log.warning("%s", warning)
        started = time.perf_counter()
        done = process(store, library, comic, detector, stopping, ahead)
        seconds = time.perf_counter() - started
        idle_since = time.monotonic()
        if done:
            store.set("speed", round(60 * done / seconds, 1))
        state = store.comic(comic["id"])["state"]
        log.log(logging.WARNING if state == "failed" else logging.INFO, "%s: %s (%s pages in %.1f s)", state, comic["path"], done, seconds)
