"""Background process that finds panels, one comic and one page at a time."""
import multiprocessing
import os
import signal
import sys
import threading
import time
from pathlib import Path

from .archive import ArchiveError, decode, list_pages, read_page, why
from .combine import combine
from .detect import Detection
from .leftover import complete
from .libraries import Folders
from .model import SecondOpinion, load
from .order import order

DETECTOR = "pair-1"
UNREADABLE = "unreadable page"
IDLE_SECONDS = 60  # keep the models loaded this long when the queue is empty
MODELS = (("yolo", "inkwell.onnx"), ("rfdetr", "koharu.onnx"))


def any_text():
    """Lets the log take a name in any script. Where the terminal cannot show it, its codes are written instead of stopping."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")


class Pair:
    def __init__(self, folder, device="auto", threads=4):
        missing = [name for _, name in MODELS if not (Path(folder) / name).is_file()]
        if missing:
            raise FileNotFoundError(f"Model files missing from {folder}: {', '.join(missing)}")
        self.warnings = []
        self.model = SecondOpinion(*(load(Path(folder) / name, kind, device, threads, self.warnings.append)
                                     for kind, name in MODELS))
        self.device = self.model.device

    def detect(self, rgb):
        found = self.model.detect(rgb)
        both = combine(rgb, *found.seen) if len(found.seen) == 2 else None      # only where neither was sure
        return both or complete(rgb, found)


def find_page(path, name, direction, detector):
    """A damaged page is shown whole; it never stops the comic."""
    width = height = 0
    try:
        rgb = decode(read_page(path, name))
        height, width = rgb.shape[:2]
        found = detector.detect(rgb)
    except ArchiveError as e:
        print(f"{path} {name}: {e}", flush=True)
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
        for name in names:
            if stopping() or not (store.finding(comic["library"]) or store.asked(comic["id"])):
                store.release(comic["id"])
                return len(pages)
            pages.append(find_page(path, name, comic["direction"], detector))
            if not store.page_done(comic["id"], len(pages), len(names)):
                return len(pages)
        unreadable = sum(p["reason"] == UNREADABLE for p in pages)
        if unreadable * 2 > len(pages):
            raise ArchiveError(f"{unreadable} of {len(pages)} pages could not be read")
        if unreadable:      # a page that could be read the last time keeps what was found then
            before = store.found_before(comic)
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
        "detector": DETECTOR, "direction": comic["direction"], "pages": pages})
    return len(pages)


def take(store, library):
    """The next comic whose library is there now, or None."""
    folders = Folders.of(library)
    return store.claim([one["id"] for one in store.libraries() if not folders.there(one["folder"])])


def run(store, library, models, device="auto", threads=4):
    any_text()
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
        if detector is None:
            try:
                detector = Pair(models, device, threads)
            except Exception as e:
                store.release(comic["id"])
                store.set("worker", {"device": None, "warning": str(e)})
                store.set_finding(False)
                print(f"cannot load the models: {e}", flush=True)
                continue
            store.set("worker", {"device": detector.device, "warning": "; ".join(dict.fromkeys(detector.warnings)) or None})
            print(f"device: {detector.device}", *detector.warnings, flush=True)
        started = time.perf_counter()
        done = process(store, library, comic, detector, stopping)
        seconds = time.perf_counter() - started
        idle_since = time.monotonic()
        if done:
            store.set("speed", round(60 * done / seconds, 1))
        print(f"{store.comic(comic['id'])['state']}: {comic['path']} ({done} pages in {seconds:.1f} s)", flush=True)
