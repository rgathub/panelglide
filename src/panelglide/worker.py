"""Background process that finds panels, one comic and one page at a time."""
import logging
import math
import multiprocessing
import os
import signal
import sys
import threading
import time

import numpy as np

from .archive import LARGE, ArchiveError, decode, list_pages, read_page, why
from .combine import combine
from .detect import Detection
from .finders import DONE_BY, OWN, PAIR
from .leftover import complete
from .libraries import Folders
from .log import start
from .model import Mirrored, SecondOpinion, load
from .order import order

log = logging.getLogger(__name__)

UNREADABLE = "unreadable page"
IN_VAIN, READING = 600, 24 * 3600     # seconds that one comic gets for pages that cannot be read, and for reading all of them
IDLE_SECONDS = 60  # keep the models loaded this long when the queue is empty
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


def find_page(path, name, direction, detector, spent=None, most=LARGE):
    """A damaged page is shown whole; it never stops the comic. The seconds that reading took are added to `spent`."""
    width = height = 0
    try:
        began = time.monotonic()
        try:
            rgb = decode(read_page(path, name, most), most)
        finally:
            if spent is not None:
                spent["all"] += (took := time.monotonic() - began)
        height, width = rgb.shape[:2]
        if (step := math.ceil(math.sqrt(height * width / LARGE))) > 1:       # the finder needs only a small one, and OpenCV has limits of its own
            rgb = np.ascontiguousarray(rgb[::step, ::step])
        found = detector.detect(rgb)
    except ArchiveError as e:
        log.warning("%s %s: %s", path, name, e)
        if spent is not None:
            spent["in vain"] += took
        found = Detection(reason=UNREADABLE)
    boxes = [dict(zip("xywh", (round(float(v), 4) for v in b))) for b in order(found.boxes, direction, width > height)]
    page = {"name": name, "width": width, "height": height, "mode": found.mode, "reason": found.reason,
            "confidence": round(float(found.confidence), 3), "panels": boxes if found.mode == "panels" else []}
    # Fix panels starts from these. They are shown while reading only if the finder is as sure of them as the library asks. One box alone is a picture, not panels
    if found.mode == "panels" or len(boxes) < 2:
        return page
    return {**page, "maybe": boxes, **({"sure": round(float(found.sure), 3)} if found.sure else {})}


def process(store, library, comic, detector, stopping=lambda: False):
    """Returns the number of pages finished."""
    path, pages = Folders.of(library).path(comic), []
    try:
        names = list_pages(path)
        if not names:
            raise ArchiveError("no pages found")
        given, spent, most = store.given_pages(comic, detector.name), {"all": 0, "in vain": 0}, store.largest_page()
        for name in names:
            if stopping() or not store.finds(comic):
                store.release(comic["id"])
                return len(pages)
            pages.append(given.get(name) or find_page(path, name, comic["direction"], detector, spent, most))
            if spent["in vain"] > IN_VAIN or spent["all"] > READING:       # the comics after it wait
                raise ArchiveError("its pages take too long to be read")
            if not store.page_done(comic["id"], len(pages), len(names)):
                return len(pages)
        unreadable = sum(p["reason"] == UNREADABLE for p in pages)
        if unreadable * 2 > len(pages):
            raise ArchiveError(f"{unreadable} of {len(pages)} pages could not be read")
        if unreadable:      # a page that could be read the last time keeps what was found then
            before = store.found_before(comic, detector.name)
            pages = [before.get(p["name"], p) if p["reason"] == UNREADABLE else p for p in pages]
        # A file replaced meanwhile is left for the next scan to requeue
        stat = path.stat()
        if (stat.st_size, int(stat.st_mtime)) != (comic["size"], comic["mtime"]):
            raise ArchiveError("the file changed while it was being read; scan the library again")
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


def take(store, library):
    """The next comic whose library is there now, or None."""
    folders = Folders.of(library)
    return store.claim([one["id"] for one in store.libraries() if not folders.there(one["folder"])])


def run(store, library, finders, device="auto", threads=4, level=None):
    any_text()
    if level:
        start(level)
    try:
        _run(store, library, finders, device, threads)
    except Exception:       # the app starts another one
        log.exception("the worker failed")
        sys.exit(1)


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
    detector, idle_since = None, time.monotonic()
    while not stopping():
        if not store.wanted():
            detector = None  # gives the GPU memory back
            stop.wait(1)
            continue
        comic = take(store, library)
        if comic is None:
            if time.monotonic() - idle_since > IDLE_SECONDS:
                detector = None
            stop.wait(2)
            continue
        finder = finders.chosen(store)      # can change between two comics
        if detector is not None and detector.name != DONE_BY[finder]:
            detector = None
        if detector is None:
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
        done = process(store, library, comic, detector, stopping)
        seconds = time.perf_counter() - started
        idle_since = time.monotonic()
        if done:
            store.set("speed", round(60 * done / seconds, 1))
        state = store.comic(comic["id"])["state"]
        log.log(logging.WARNING if state == "failed" else logging.INFO, "%s: %s (%s pages in %.1f s)", state, comic["path"], done, seconds)
