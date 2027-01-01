"""The optional model that finds the columns in magazines. It is in no image: the admin has it downloaded, or puts it in the models folder."""
import hashlib
import logging
import os
import shutil
import threading
import time
from pathlib import Path
from typing import NamedTuple

from . import fetch
from .finders import COPYING

log = logging.getLogger(__name__)

NAME = "magazine-layout.onnx"
DONE_BY = "layout-1"        # saved with the columns
SPARE = 100 * 1000 ** 2     # bytes that stay free on the disk


class Source(NamedTuple):
    url: str
    size: int
    sha256: str


# PP-DocLayoutV4 by PaddlePaddle, Apache 2.0. Always this version, as `LayoutModel` and `columns` depend on what it answers
SOURCE = Source("https://huggingface.co/PaddlePaddle/PP-DocLayoutV4_onnx/resolve/beb3488e0d7f3a3610d5dc9c2277de8fbdf40d1c/inference.onnx",
                136_832_715, "47e158c877ba082674a00463e01a52aa84917f3ba5a2c77731688c85eb4b6e75")


class Cannot(Exception):
    """Says why not, fit to show."""


class Layout:
    """The file in the models folder, and its download, of which there is one at a time."""

    def __init__(self, folder, source=None, download=None):
        self.folder, self.source, self.download = Path(folder), source or SOURCE, download or fetch.download
        self._lock, self._stop, self._thread = threading.Lock(), threading.Event(), None
        self._done, self._problem, self._checked = 0, "", None

    def file(self):
        return self.folder / NAME

    def _right(self, stat):
        """Whether it is the version that the code knows. Read once, until it changes."""
        mark = stat.st_size, stat.st_mtime_ns
        if self._checked is None or self._checked[0] != mark:
            right = stat.st_size == self.source.size
            if right:
                with open(self.file(), "rb") as f:
                    right = hashlib.file_digest(f, "sha256").hexdigest() == self.source.sha256
            self._checked = mark, right
        return self._checked[1]

    def _writable(self):
        there = next(p for p in (self.folder, *self.folder.parents) if p.exists())
        return os.access(there, os.W_OK)

    def state(self):
        running = self._thread is not None and self._thread.is_alive()
        found = {"state": "downloading" if running else "missing", "done": self._done if running else 0, "size": self.source.size,
                 "writable": self._writable(), "problem": "" if running else self._problem}
        if running:
            return found
        try:
            stat = self.file().stat()
            if self._right(stat):
                return {**found, "state": "ready", "problem": ""}
        except FileNotFoundError:
            return found
        except OSError as e:
            return {**found, "state": "wrong", "problem": f"{NAME} cannot be read: {e.strerror or e}"}
        if self.arriving():
            return {**found, "state": "wrong", "problem": f"{NAME} is not complete, or is still being copied"}
        return {**found, "state": "wrong", "problem": f"{NAME} in the models folder is not the version that PanelGlide needs"}

    def arriving(self):
        """Whether the file changed a moment ago, so that it may not be complete yet."""
        try:
            return abs(time.time() - self.file().stat().st_mtime) < COPYING
        except OSError:
            return False

    def ready(self):
        return self.state()["state"] == "ready"

    def start(self):
        """Begins to download it. `state` tells how it goes."""
        with self._lock:
            state = self.state()
            if state["state"] == "downloading":
                raise Cannot("The model is being downloaded already")
            if state["state"] == "ready":
                raise Cannot("The model is already there")
            self._check()
            if shutil.disk_usage(self.folder).free < self.source.size + SPARE:
                raise Cannot("There is not enough space for the model on the disk")
            self._done, self._problem = 0, ""
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()

    def _check(self):
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise Cannot("The models folder cannot be written to") from e
        if not self._writable():
            raise Cannot("The models folder cannot be written to")

    def _run(self):
        def told(done):
            self._done = done
        try:
            self.download(self.source.url, self.file(), size=self.source.size, sha256=self.source.sha256, told=told, stopping=self._stop.is_set)
            log.info("the model for magazines was downloaded")
        except fetch.Stopped:
            pass
        except fetch.FetchError as e:
            self._problem = str(e)
            log.warning("the model for magazines was not downloaded: %s", e)
        except Exception:
            self._problem = "The download failed. The log says why"
            log.exception("the model for magazines was not downloaded")

    def stop(self):
        self._stop.set()

    def remove(self):
        """Deletes it. Columns that were found with it stay."""
        with self._lock:
            self._check()
            self._problem = ""
            try:
                self.file().unlink(missing_ok=True)
            except OSError as e:
                raise Cannot(f"The model could not be deleted: {e.strerror or e}") from e
