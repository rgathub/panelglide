"""Panels to take along to another PanelGlide, and those that come from one. PANELS.md describes the files.

A comic is known by the checksums of its pages, which its archive has already: they stay the same when a file is renamed, packed again or gets
details written into it. What another instance sends is never trusted: everything has a limit, and nothing is saved before an admin saw what it is for."""
import hashlib
import io
import json
import logging
import lzma
import re
import secrets
import time
import zipfile
import zlib
from array import array
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from typing import Annotated, Literal

from pydantic import BaseModel, Field, ValidationError, model_validator

from .access import rule
from .answers import UNSAFE
from .archive import ArchiveError, _member, _zip, checksums, read_page, shape, there
from .checkup import bare
from .finders import DONE_BY
from .order import order
from .scan import described
from .uploads import Problem

log = logging.getLogger(__name__)

FORMAT, VERSION = "panelglide-panels", 1
MB = 1024 ** 2
MAX_UPLOAD = 100 * MB
MAX_FILE = 16 * MB          # of one comic, unpacked
MAX_ALL = 1024 * MB         # of all in a ZIP, unpacked
MAX_FILES = 20_000
MAX_DIRECTORY = 16 * MB     # of the list of them
MAX_PAGES = 10_000
MAX_BOXES = 250_000         # of one comic
MAX_PARTS = 10 * MAX_BOXES      # objects, lists and values in it
LONG = 60                   # seconds for the pages of one comic that cannot be read. After that it is left out
KEPT = 24 * 3600            # seconds that a file waits for its import
SAMPLES = 5                 # pages whose shape is compared before a comic with other pages is suggested
TRIES = 3
REMEMBERED = 20             # comics whose pages were looked at
READERS = 8                 # archives read at once
KEY = re.compile("[0-9a-f]{32}")
NOT_ONE = "This is not a file with panels from PanelGlide"
NEWER = "This file is from a newer PanelGlide. Update this one first"
TOO_LARGE = "This file is too large"
WHOLE = ("no panels", "single image")       # reasons why a page is whole without a doubt, as in the store


class Box(BaseModel):
    x: float = Field(ge=0, le=1, allow_inf_nan=False)
    y: float = Field(ge=0, le=1, allow_inf_nan=False)
    w: float = Field(gt=0, le=1, allow_inf_nan=False)
    h: float = Field(gt=0, le=1, allow_inf_nan=False)

    @model_validator(mode="after")
    def inside(self):
        if max(self.x + self.w, self.y + self.h) > 1.001:
            raise ValueError("the panel goes off the page")
        return self


class SharedPage(BaseModel):
    checksum: str | None = Field(None, pattern=r"^[0-9a-f]{8}-[0-9]{1,12}$")
    width: int = Field(ge=0, le=100_000_000)
    height: int = Field(ge=0, le=100_000_000)
    mode: Literal["panels", "full"]
    panels: list[Box] = Field([], max_length=500, fail_fast=True)
    corrected: bool = False
    maybe: list[Box] = Field([], max_length=500, fail_fast=True)
    sure: float | None = Field(None, ge=0, le=1, allow_inf_nan=False)
    unsure: bool = False

    @model_validator(mode="after")
    def fits(self):
        if (self.mode == "panels") != bool(self.panels):
            raise ValueError("a page in panels needs at least one, and a whole page none")
        return self


class About(BaseModel):
    title: str = Field("", max_length=1000)
    authors: list[Annotated[str, Field(max_length=1000)]] = Field([], max_length=1000, fail_fast=True)
    series: str = Field("", max_length=1000)
    number: float | None = Field(None, allow_inf_nan=False)
    language: str | None = Field(None, max_length=100)


class Hashes(BaseModel):
    file: str | None = Field(None, max_length=200)
    pages: str | None = Field(None, max_length=200)


class Shared(BaseModel):
    format: Literal["panelglide-panels"]
    version: int
    comic: About = About()
    hashes: Hashes = Hashes()
    direction: Literal["ltr", "rtl"] = "ltr"
    finder: str = Field("", max_length=100)
    pages: list[SharedPage] = Field(min_length=1, max_length=MAX_PAGES, fail_fast=True)


class Version(BaseModel):
    format: Literal["panelglide-panels"]
    version: int


# --- export ---

def people(text):
    return [name for name in text.split(", ") if name]


def shared(store, folders, comic):
    """The panels of a comic as others can take them over, or None while it has none."""
    if not (kept := store.kept_panels(comic)):
        return None
    result, fixes = kept
    try:
        sums = dict(checksums(folders.path(comic)))
    except (ArchiveError, OSError) as e:        # its file is gone: the panels are still worth having
        log.warning("cannot read the checksums of %s: %s", comic["path"], e)
        sums = {}
    pages = []
    for found in result["pages"]:
        page = {"checksum": sums.get(found["name"]), "width": found["width"], "height": found["height"]}
        if fix := fixes.get(found["name"]):
            page.update(mode=fix["mode"], panels=fix["panels"], corrected=True)
        else:
            page.update(mode=found["mode"], panels=found["panels"])
            if found["mode"] == "full" and found["reason"] not in WHOLE:
                page["unsure"] = True
            page.update({k: found[k] for k in ("maybe", "sure") if found.get(k)})
        pages.append(page)
    every = [p["checksum"] for p in pages]
    return {
        "format": FORMAT, "version": VERSION,
        "comic": {"title": comic["title"], "authors": people(comic["authors"]), "series": comic["series"], "number": comic["series_index"], "language": comic["language"] or None},
        "hashes": {"file": comic["fingerprint"], "pages": hashlib.sha256("\n".join(every).encode()).hexdigest() if all(every) else None},
        "direction": result["direction"], "finder": result.get("detector") or "", "pages": pages}


def text(one):
    return json.dumps(one, ensure_ascii=False, separators=(",", ":"))


class _Out(io.RawIOBase):
    """Takes what a ZIP writes, to send it on at once."""

    def __init__(self):
        self.parts = []

    def writable(self):
        return True

    def write(self, data):
        self.parts.append(bytes(data))
        return len(data)

    def taken(self):
        now, self.parts = b"".join(self.parts), []
        return now


def library(store, folders, comics):
    """A ZIP with a file for each of these comics that has panels, in pieces."""
    out, names = _Out(), set()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for comic in comics:
            if not (one := shared(store, folders, comic)):
                continue
            name = plain = re.sub(UNSAFE, "-", comic["title"])[:100].strip(" .") or "Comic"
            count = 1
            while name.casefold() in names:
                count += 1
                name = f"{plain} ({count})"
            names.add(name.casefold())
            z.writestr(f"{name}.json", text(one))
            yield out.taken()
    yield out.taken()


def comics_of(store, user, library=None, only=None):
    """The comics this user may see whose files are there. Not magazines, which have no panels to give or take."""
    allowed, values = rule(user, library)
    if only is not None:
        allowed, values = f"c.id=? AND {allowed}", [only, *values]
    with store.db() as db:
        return db.execute("SELECT c.*, l.folder FROM comics c JOIN libraries l ON l.id=c.library "
                          f"WHERE c.kind='comic' AND c.magazine=0 AND c.missing=0 AND {allowed} ORDER BY c.path", values).fetchall()


# --- import ---

def _number(checksum):
    """A checksum in 8 bytes, as there can be millions. 0 for none."""
    if not checksum:
        return 0
    crc, size = checksum.split("-")
    return int(crc, 16) << 32 | int(size) & 0xFFFF_FFFF


def _read(data):
    if data.count(b'"x"') > MAX_BOXES or sum(map(data.count, (b"{", b"[", b","))) > MAX_PARTS:       # each takes far more memory than it is long
        raise Problem(422, NOT_ONE)
    try:
        if Version.model_validate_json(data).version > VERSION:
            raise Problem(422, NEWER)
        return Shared.model_validate_json(data)
    except ValidationError as e:
        raise Problem(422, NOT_ONE) from e


def _alike(a, b):
    """Whether two pages have the same shape, at whatever size."""
    return min(*a, *b) > 0 and abs(a[0] * b[1] - a[1] * b[0]) <= 0.01 * a[1] * b[0]


def _called(title, authors, series, number):
    return bare(title), frozenset(map(bare, authors)), bare(series), number


class Damaged(Exception):
    """The pages of a comic that cannot be read take too long. Only for the log."""


class Exchange:
    """Files with panels that were sent here, and what they are for."""

    def __init__(self, store, folders):
        self.store, self.folders, self.folder = store, folders, store.data / "imports"
        self.tidy()
        self.sums = {}      # by fingerprint, as an archive that did not change says the same again
        self.sizes = {}     # of pages that were looked at, for the last few comics, by fingerprint and the largest page allowed

    # The files

    async def receive(self, stream):
        """Keep what is sent until it is imported. Returns its key."""
        self.folder.mkdir(exist_ok=True)
        self.tidy()
        key, size = secrets.token_hex(16), 0
        place = self.folder / key
        try:
            with open(place, "wb") as f:
                async for part in stream:
                    size += len(part)
                    if size > MAX_UPLOAD:
                        raise Problem(413, TOO_LARGE)
                    f.write(part)
        except BaseException:
            place.unlink(missing_ok=True)
            raise
        return key

    def tidy(self):
        for old in self.folder.glob("*"):
            try:
                if time.time() - old.stat().st_mtime > KEPT:
                    old.unlink()
            except OSError:
                pass

    def place(self, key):
        if not KEY.fullmatch(key) or not (place := self.folder / key).is_file():
            raise Problem(404, "This file is not here any more. Choose it again")
        return place

    def forget(self, key):
        self.place(key).unlink(missing_ok=True)

    def read(self, key):
        """(number, name, what it has) for each file in it. None for one that cannot be used."""
        place = self.place(key)
        with open(place, "rb") as f:
            head = f.read(4)
        if not head.startswith(b"PK"):
            if place.stat().st_size > MAX_FILE:
                raise Problem(413, TOO_LARGE)
            yield 0, "", _read(place.read_bytes())
            return
        try:
            with _zip(place, MAX_DIRECTORY) as z:
                files = [i for i in z.infolist() if not i.is_dir() and i.filename.lower().endswith(".json")]
                if not files:
                    raise Problem(422, NOT_ONE)
                if len(files) > MAX_FILES:
                    raise Problem(413, TOO_LARGE)
                left = MAX_ALL
                for number, info in enumerate(files):
                    one = None
                    left -= min(info.file_size, MAX_FILE + 1)       # also if it turns out to be damaged
                    if left < 0:
                        raise Problem(413, TOO_LARGE)
                    try:
                        data = _member(z, info, MAX_FILE + 1)
                        if len(data) <= MAX_FILE:
                            one = _read(data)
                    except (ArchiveError, zipfile.BadZipFile, RuntimeError, ValueError, EOFError, zlib.error, lzma.LZMAError) as e:
                        log.info("cannot read %s in a file with panels: %s", info.filename, e)
                    except Problem as e:
                        if str(e) == NEWER:
                            raise
                    yield number, info.filename.rsplit("/", 1)[-1][:-5], one
        except ArchiveError as e:
            raise Problem(422, NOT_ONE) from e

    # What they are for

    def pages(self, comic):
        """The names of its pages, and their checksums. Neither if it cannot be read."""
        try:
            found = checksums(self.folders.path(comic))
        except (ArchiveError, OSError) as e:
            log.info("cannot read the checksums of %s: %s", comic["path"], e)
            return [], array("Q")
        return [name for name, _ in found], array("Q", [_number(s) for _, s in found])

    def known(self, comics):
        """The checksums of all these comics, by id."""
        known, now = self.sums, {c["fingerprint"] for c in comics}
        if len(known) > 2 * len(now) + 1000:
            known = self.sums = {k: v for k, v in known.items() if k in now}
        new = [c for c in comics if c["fingerprint"] not in known]
        with ThreadPoolExecutor(READERS) as pool:
            for comic, (_, sums) in zip(new, pool.map(self.pages, new)):
                if len(sums):
                    known[comic["fingerprint"]] = sums
        return {c["id"]: known[c["fingerprint"]] for c in comics if c["fingerprint"] in known}

    def match(self, user, key, only=None):
        """What each file in it is for: (number, name, what it has, how it is known, the comics). `how` is "pages", "name", "broken", "missing",
        or "double" if another file in it is used for all of its comics.

        With `only`, the one comic that it is for. What that is called does not matter then, as the admin chose it."""
        comics = comics_of(self.store, user, only=only)
        by_id, sums = {c["id"]: c for c in comics}, self.known(comics)
        where, called = {}, {}
        for c in comics:
            for one in set(sums.get(c["id"], ())) - {0}:
                where.setdefault(one, []).append(c["id"])
            called.setdefault(_called(c["title"], people(c["authors"]), c["series"], c["series_index"]), []).append(c["id"])
        best, found = {}, []
        for number, name, one in self.read(key):
            if one is None:
                found.append((number, name, "broken", []))
                continue
            theirs = {_number(p.checksum) for p in one.pages} - {0}
            shares = Counter(i for s in theirs for i in where.get(s, ()))
            # A page that says who scanned it can be in many comics, so half of them must be the same
            same = {i: share for i in shares if (share := sum(s in theirs for s in sums[i]) / len(sums[i])) >= .5}
            worth = sum(p.corrected for p in one.pages)
            for i, share in same.items():
                if (share, worth) > best.get(i, ((0, 0),))[0]:
                    best[i] = (share, worth), number
            if same:
                found.append((number, name, "pages", list(same)))
                continue
            likely = [only] if only else called.get(_called(one.comic.title, one.comic.authors, one.comic.series, one.comic.number), []) if bare(one.comic.title) else []
            fits = [i for i in likely if i in by_id and self.fits(by_id[i], one.pages)]
            found.append((number, name, "name" if fits else "missing", fits))
        # A comic takes the panels of the file that has the most of its pages, and a guess never comes before those
        for number, name, how, ids in found:
            if how in ("pages", "name"):
                ids = [i for i in ids if (best[i][1] == number if how == "pages" else i not in best)]
                how = how if ids else "double"
            yield number, name, how, [by_id[i] for i in ids]

    def fits(self, comic, pages):
        """Whether these could be the pages of this comic, from another scan: as many, and some of them of the same shape."""
        names, _ = self.pages(comic)
        if len(names) != len(pages):
            return False
        at = sorted({round(i * (len(pages) - 1) / (SAMPLES - 1)) for i in range(SAMPLES)})
        try:
            shapes = self.shapes(comic, [names[i] for i in at])
        except Damaged:
            return False
        return all(_alike(shapes[names[i]], (pages[i].width, pages[i].height)) for i in at)

    def shapes(self, comic, names, read=True):
        """Width and height of these pages, from when the panels were found, or from the pages themselves. Without `read`, only those that are known.

        Raises Damaged if pages that cannot be read take too long."""
        kept = self.store.kept_panels(comic)
        known = {p["name"]: (p["width"], p["height"]) for p in kept[0]["pages"]} if kept else {}
        most = self.store.largest_page()
        mark = comic["fingerprint"], most       # with another limit, more pages can be read
        looked = self.sizes.pop(mark, {})
        self.sizes[mark] = looked
        for old in list(self.sizes)[:-REMEMBERED]:
            self.sizes.pop(old, None)
        failed = 0

        def size(name):
            nonlocal failed
            if name in known:
                return known[name]
            if name in looked:
                return looked[name]
            if failed > LONG:
                raise Damaged("too many pages cannot be read")
            now, path = time.monotonic(), self.folders.path(comic)
            try:
                looked[name] = shape(read_page(path, name, most))
                return looked[name]
            except (ArchiveError, OSError) as e:
                failed += time.monotonic() - now
                if isinstance(e, ArchiveError) and there(path):      # else a share that is away, which can come back
                    looked[name] = 0, 0
                return 0, 0
        return {name: size(name) for name in names if read or name in known}

    def plan(self, comic, one, how, look=False, was=None):
        """What would change in this comic. Nothing is saved. With `look`, pages whose shape is not known yet count as fitting, as reading them all takes long.

        `pages` are those found, by name, `fixes` the corrections, `whole` whether nothing is left to find, `kept` how many corrections of this instance stay.
        `was` is the direction that the comic had until now: corrections that an import sorted for it are sorted again."""
        names, sums = self.pages(comic)
        if how == "pages":
            theirs = {}
            for page in one.pages:
                theirs.setdefault(_number(page.checksum), page)
            lined = len(names) == len(one.pages)       # the same picture can be there twice, with other panels
            got = {n: one.pages[i] if lined and _number(one.pages[i].checksum) == s else theirs.get(s) for i, (n, s) in enumerate(zip(names, sums)) if s}
            got = {n: p for n, p in got.items() if p}
        else:
            got = dict(zip(names, one.pages)) if len(names) == len(one.pages) else {}
        kept, own = self.store.kept_panels(comic), self.store.corrections_of(comic["id"])
        # What a file says of the size of a page is not believed where it matters: for other pages, and where there is a correction that must stay
        shapes = self.shapes(comic, list(got) if how == "name" else [n for n in got if n in own or kept], read=not look)
        got = {n: (p, shapes.get(n) or (p.width, p.height)) for n, p in got.items() if p.width and p.height}
        got = {n: (p, size) for n, (p, size) in got.items() if _alike(size, (p.width, p.height))}
        before = {p["name"]: p for p in kept[0]["pages"]} if kept else {}
        done = kept and comic["state"] == "done"
        finder = one.finder if one.finder in DONE_BY.values() else "other"
        whole = bool(names) and len(got) == len(names)
        now = finder if whole else kept[0].get("detector") if done else None
        pages, fixes, again, held = {}, {}, {}, 0

        def sorted_as_here(boxes, wide, direction=comic["direction"]):
            boxes = [tuple(round(v, 4) for v in (b.x, b.y, b.w, b.h)) for b in boxes]
            if one.direction != direction and boxes:
                boxes = order(boxes, direction, wide)
            return [dict(zip("xywh", b)) for b in boxes]

        for name, (page, (width, height)) in got.items():
            put = partial(sorted_as_here, wide=width > height)
            mine, theirs = own.get(name), {"width": width, "height": height, "mode": page.mode, "panels": put(page.panels)} if page.corrected else None
            if mine and mine == theirs:       # from this file, by an earlier import
                pass
            elif mine and theirs and was and mine == self.store.turned({**theirs, "panels": put(page.panels, direction=was)}, was, comic["direction"]):
                again[name], fixes[name] = mine, theirs
            elif mine and (mine["width"], mine["height"]) == (width, height):
                held += 1
            elif theirs:
                fixes[name] = theirs
            if page.corrected and name in before:       # what was found is not in the file
                pages[name] = before[name]
                continue
            found = {"name": name, "width": width, "height": height, "mode": page.mode, "reason": "unsure" if page.unsure else "no panels" if page.mode == "full" else "",
                     "confidence": 0.0, "panels": put(page.panels)}
            if page.maybe and page.mode == "full":
                found["maybe"] = put(page.maybe)
                if page.sure and finder == one.finder and now in (None, finder):     # how sure another finder was means nothing for this one
                    found["sure"] = round(page.sure, 3)
            pages[name] = found

        def seen(page):
            return page and {k: page.get(k) for k in ("mode", "panels", "maybe")}
        matched, rest = len(got), [n for n in names if n not in got]
        if got and rest and not done and not look and not self.store.finds(comic):      # nothing looks for the others, so they are shown whole
            for name, (width, height) in self.shapes(comic, rest).items():
                pages[name] = {"name": name, "width": width, "height": height, "mode": "full", "reason": "not looked for", "confidence": 0.0, "panels": []}
            whole = True
        changed = [n for n in pages if n in got and seen(pages[n]) != seen(before.get(n))] if done else list(got)
        return {"names": names, "pages": pages, "fixes": fixes, "whole": whole, "done": bool(done), "finder": now or finder, "kept": held, "again": again,
                "matched": matched, "of": len(names), "changes": len({*changed, *fixes})}

    def chosen(self, comic):
        """Whether the direction of this comic is not the one that its files say, so somebody may have chosen it. Also if they cannot be read now."""
        try:
            found = described(self.store, self.folders.path(comic), comic["path"], comic["fingerprint"])
            return bool(found.get("unread")) or found["direction"] != comic["direction"]
        except (ArchiveError, OSError):
            return True

    def look(self, user, key, only=None):
        """What an import would do, for the admin to see first."""
        matched, rows = {n: (how, comics) for n, _, how, comics in self.match(user, key, only)}, []
        for number, name, one in self.read(key):
            how, comics = matched[number]
            if one is None:
                rows.append({"entry": number, "title": name, "series": "", "number": None, "state": "broken", "comics": []})
                continue
            plans = []
            for comic in comics:
                plan = self.plan(comic, one, how, look=True)
                if plan["matched"]:
                    other = one.direction != comic["direction"]
                    plans.append({"id": comic["id"], "title": comic["title"], "pages": plan["matched"], "of": plan["of"], "changes": plan["changes"],
                                  "corrected": len(plan["fixes"]), "kept": plan["kept"], "direction": one.direction if other else None, "chosen": other and self.chosen(comic)})
            new = any(p["changes"] or how == "name" and p["direction"] for p in plans)      # a guess is always confirmed first, also for the direction alone
            state = "double" if how == "double" else "missing" if not plans else "same" if not new else "unsure" if how == "name" else "ready"
            rows.append({"entry": number, "title": one.comic.title or name, "series": one.comic.series, "number": one.comic.number, "state": state, "comics": plans})
        return {"id": key, "entries": rows}

    def save(self, user, key, confirmed=(), only=None, directions=()):
        """Import it: all that has the same pages, and of the others what the admin confirmed, as (number, comic). Returns the comics that changed.

        Those in `directions` are read in the direction of the file from now on."""
        matched, confirmed, directions, changed = {n: (how, comics) for n, _, how, comics in self.match(user, key, only)}, set(confirmed), set(directions), {}
        for number, _, one in self.read(key):
            how, comics = matched[number]
            for comic in comics if one else ():
                if comic["id"] in changed or how == "name" and (number, comic["id"]) not in confirmed:
                    continue
                try:
                    self._save(comic, one, how, comic["id"] in directions, changed)
                except Damaged as e:
                    log.warning("cannot import the panels of %s: %s", comic["path"], e)
        self.forget(key)
        return list(changed.values())

    def _save(self, comic, one, how, turn, changed):
        """Import the panels of this one, and note it in `changed`."""
        was = None
        for _ in range(TRIES):      # the worker can finish it at this moment, or a scan find another file
            now = self.store.comic(comic["id"])
            if not now or now["missing"] or now["magazine"] or now["fingerprint"] != comic["fingerprint"]:
                break
            plan = self.plan(now, one, how, was=was)
            if turn and one.direction != now["direction"] and plan["matched"]:
                self.store.set_direction(comic["id"], one.direction)
                changed[comic["id"]], was = now, now["direction"]
                now = self.store.comic(comic["id"])
                plan = self.plan(now, one, how, was=was)
            if not plan["changes"]:
                break
            if self.store.take_panels(now, plan):
                changed[comic["id"]] = now
                break
        else:
            log.warning("cannot import the panels of %s, as it keeps changing", comic["path"])
