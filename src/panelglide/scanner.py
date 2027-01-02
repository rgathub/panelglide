"""When the libraries are looked through."""
import contextlib
import logging
import os
import threading
import time

from .catalog import count_pages
from .finders import Finders
from .libraries import Folders
from .scan import LibraryUnavailable, scan
from .uploads import Problem

log = logging.getLogger(__name__)

SCAN_HOURS = 24


class Scanner:
    def __init__(self, store, library, finders=None):
        self.finders = finders or Finders(store.data / "models")
        self.store, self.folders, self.lock, self.wanted = store, Folders.of(library), threading.Lock(), set()
        self.panels = {}        # of those wanted, by library, what is asked, see `run`
        self.asking, self.changed, self.doing = threading.Lock(), threading.Event(), set()     # `doing`: what is left of the scan that goes on
        self.now = None         # the library that is looked through
        self.counting, self.uncountable = threading.Lock(), set()
        self.knowing = threading.Lock()

    def _want(self, library, panels):
        with self.asking:       # of what is asked for one library, a Rescan with panels counts most
            self.panels[library] = max(self.panels.get(library), panels, key=(None, False, True).index)
            self.wanted.add(library)

    def run(self, library=None, panels=True):
        """Scans this library, or every one. If a scan is going on already, it is done afterwards.

        For one library `panels` is True for a Rescan, which also takes the comics that wait, False for one that leaves the panels of what it
        finds for later, and None for a scan that the app itself wants, which leaves alone those that wait."""
        self._want(library, panels)
        self._go()

    def _go(self):
        while self.wanted and self.lock.acquire(blocking=False):
            try:
                with self.asking:
                    wanted, self.wanted, panels, self.panels = self.wanted, set(), self.panels, {}
                    self.doing = wanted
                if wanted:
                    self._scan(wanted, panels)
            finally:
                self.doing, self.now = set(), None
                self.lock.release()
        self._count()
        self._know_damaged()

    def _know_damaged(self):
        if not self.knowing.acquire(blocking=False):
            return
        try:
            self.store.know_damaged()
        except Exception:      # the scans go on
            log.exception("the pages that could not be read were not looked up")
        finally:
            self.knowing.release()

    def _count(self):
        """Counts the pages of comics whose panels were not found, a few at a time. Else the first app that asks for many of them waits until all are opened."""
        if not self.counting.acquire(blocking=False):
            return
        try:
            tried, there = set(), lambda c: os.path.isfile(self.folders.path(c))      # False too for a share that hangs, where Path raises
            while new := [c for c in self.store.uncounted() if c["fingerprint"] not in self.uncountable | tried]:
                for i in range(0, len(new), 20):
                    some = [c for c in new[i:i + 20] if there(c)]     # not a share that is away, which the next scan tries again
                    found = count_pages(self.store, self.folders, some, together=2)
                    self.uncountable.update(c["fingerprint"] for c in some if not found[c["fingerprint"]] and there(c))     # until the app starts anew
                tried.update(c["fingerprint"] for c in new)
        except Exception:      # the scans go on
            log.exception("the pages of some comics were not counted")
        finally:
            self.counting.release()

    @contextlib.contextmanager
    def paused(self, wait=-1):
        """No scan goes on meanwhile. Those that are asked for are done after it. `wait` is how many seconds one that goes on may take."""
        if not self.lock.acquire(timeout=wait):
            raise Problem(409, "The libraries are being looked through at the moment. Try again when that is done")
        try:
            yield
        finally:
            self.lock.release()
            if self.wanted:
                threading.Thread(target=self._go, daemon=True).start()

    def waits(self, library):
        """Whether a scan of this library was asked for and is not done yet."""
        return bool((self.wanted | self.doing) & {library, None})

    def in_line(self, library):
        """Whether it waits because another library is looked through first."""
        return self.now not in (None, library) and self.waits(library)

    def _scan(self, wanted, panels):
        libraries = self.store.libraries()
        chosen = [one for one in libraries if None in wanted or one["id"] in wanted]
        # What was wrong in the others still is
        errors = {key: error for key, error in ((self.store.get("scan") or {}).get("errors") or {}).items()
                  if any(one["id"] == key for one in libraries if one not in chosen)}
        self.store.set("scan", {"active": True, "libraries": [one["id"] for one in chosen], "errors": errors})
        counts, self.doing = {}, {one["id"] for one in chosen}
        for one in chosen:
            self.now = one["id"]
            rescan = panels.get(one["id"])
            try:
                if rescan:
                    self.store.not_later(one["id"])     # also when the scan fails
                for what, n in scan(self.store, self.folders, one["id"], rescan is not False).items():
                    counts[what] = counts.get(what, 0) + n
                if rescan:         # a Rescan of this library, not one of all. After it, so that new files are not behind these
                    finder = self.finders.chosen(self.store)
                    if not self.finders.missing(finder):        # else it would only switch finding off
                        self.store.find_again(one["id"], finder)
            except Exception as e:
                errors[one["id"]] = str(e)
                log.error("scan of %s: %s", one["name"], e, exc_info=not isinstance(e, LibraryUnavailable))
            self.doing = self.doing - {one["id"]}
        error = "; ".join(f"{one['name']}: {errors[one['id']]}" if len(libraries) > 1 else errors[one["id"]]
                          for one in libraries if one["id"] in errors) or None
        self.store.set("scan", {"active": False, "finished": time.time(), "counts": counts, "error": error, "errors": errors})
        log.info("scan done: %s", ", ".join(f"{n} {what}" for what, n in counts.items()) or "nothing was read")

    def start(self, library=None, panels=True):
        self._want(library, panels)     # at once, so that it shows
        threading.Thread(target=self._go, daemon=True).start()

    def every(self, hours):
        """How often to scan every library. 0 is only when the app starts, or when asked."""
        self.store.set("scan_hours", hours)
        self.changed.set()

    def left(self, begun):
        """Seconds until the next one, after one that began then. None is never."""
        hours = self.store.get("scan_hours", SCAN_HOURS)
        return begun + hours * 3600 - time.monotonic() if hours else None

    def repeat(self):
        def loop():
            while True:
                begun = time.monotonic()
                self.run()
                while (left := self.left(begun)) is None or left > 0:
                    self.changed.wait(left)
                    self.changed.clear()
        threading.Thread(target=loop, daemon=True).start()
