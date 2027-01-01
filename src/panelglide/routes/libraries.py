"""The libraries and their scans, how panel finding goes, and the check-up. For the admin, but for how it goes, which others may be allowed to see."""
import contextlib
from collections import Counter

from fastapi import Depends, HTTPException, Query, Request

from .. import audit
from ..access import rule
from ..accounts import runs
from ..answers import listing, saved
from ..archive import ArchiveError
from ..bodies import Apart, ChosenFinder, Column, Comics, Forget, Kind, LargestPage, Magazines, Named, NewLibrary, Often, Running, Seen, Splitting
from ..checkup import checkup, keep, keep_apart
from ..finders import DONE_BY, FILES, LEAST, MOST, OWN
from ..libraries import NameTooLong
from ..scan import ignored, reclassify
from ..scanner import SCAN_HOURS
from ..shelves import folded
from ..store import ASKED, LATER

SHOWN = 200         # of the EPUBs that were left out
PUBLIC = ("id", "title", "authors", "series", "series_index", "direction", "state", "missing", "error",
          "page_count", "pages_done", "unsure_pages")


def gone(folders):
    """What `store.clear` asks before it takes a title off the lists."""
    def check(comic):
        if not folders.there(comic["folder"]):
            raise HTTPException(409, "The folder of this library is empty or not there now, so nothing was cleared")
        path, root = folders.path(comic), folders.root(comic["folder"])
        # Scans follow no links, so what is behind one stays missing
        linked = any(p.is_symlink() for p in path.parents if p != root and p.is_relative_to(root))
        return not path.exists() or linked or ignored(root, path.parent)
    return check


def finder_that_sure(store, finders, sure, finder=None):
    """This finder, or the one that the admin chose, if it can be told to be only this sure of a page before it is split."""
    finder = finder or finders.chosen(store)
    if sure < LEAST[finder]:
        raise HTTPException(422, "This panel finder cannot be set that low")
    return finder


def turn_into(store, folders, comic, kind):
    """An EPUB is a comic or a book, and any other file a comic or a magazine."""
    if not comic["path"].lower().endswith(".epub"):
        if kind == "book":
            raise HTTPException(409, "Only an EPUB can be a book")
        store.say_magazine([comic["id"]], kind == "magazine")
        return
    if kind == "magazine":
        raise HTTPException(409, "Only a CBZ or CBR can be a magazine")
    try:
        reclassify(store, folders, comic, kind)
    except (ArchiveError, OSError) as e:
        raise HTTPException(409, f"Cannot read this file: {e}") from e


def new_library(store, folders, scanner, body):
    made = None
    if body.new:
        if not folders.writable():
            raise HTTPException(409, "The app may only read the comics folder, so it cannot make a folder in it")
        if not body.name.strip() or any(one["name"].casefold() == body.name.strip().casefold() for one in store.libraries()):
            raise HTTPException(409, "There is already a library with that name")
        try:
            made = folders.make(body.folder)
        except NameTooLong:
            raise HTTPException(409, "That folder name is too long") from None
        except ValueError:
            raise HTTPException(409, "A folder cannot have that name: no / \\ or :, and not starting with a dot") from None
        except FileExistsError:
            raise HTTPException(409, "There is already something with that name in the comics folder") from None
        except OSError as e:
            raise HTTPException(409, f"The folder could not be made: {e.strerror or e}") from e
    try:
        if body.folder not in folders.available([one["folder"] for one in store.libraries()]):
            raise HTTPException(409, "That folder cannot be added")
        key = saved(store.name_library(body.name, folder=body.folder), "library")
    except BaseException:
        if made:        # not left behind, so that it can be tried again
            (made / ".panelglide").unlink(missing_ok=True)
            with contextlib.suppress(OSError):
                made.rmdir()
        raise
    scanner.start()
    return key


def add(app, parts):
    store, folders, scanner, uploads, finder, watcher = parts.store, parts.folders, parts.scanner, parts.uploads, parts.finder, parts.watcher
    user, wanted, admins, finders = parts.user, parts.wanted, parts.admins, parts.scanner.finders

    @app.post("/api/comics/clear", dependencies=admins)
    def clear_missing(body: Comics, request: Request):
        """Take those of these comics off the lists whose files are gone. Never a file."""
        cleared = store.clear(set(body.comics), gone(folders))
        audit.several(request, cleared)
        return {"cleared": len(cleared)}

    def shelf(library_id: str):
        if not any(one["id"] == library_id for one in store.libraries()):
            raise HTTPException(404, "No such library")
        return library_id

    @app.get("/api/libraries", dependencies=admins)
    def libraries():
        added, left, columns = store.libraries(), store.count_left_out(), store.columns()
        scanned = store.get("scan") or {}
        errors = scanned.get("errors") or {}
        return {"libraries": [{"id": one["id"], "name": one["name"], "folder": one["folder"], "comics": one["comics"],
                               "upload": not uploads.problem(one),
                               "books": one["books"], "finding": bool(one["finding"]), "left_out": left.get(one["id"], 0),
                               "missing": one["missing"], "skipped": store.get(f"skipped:{one['id']}", 0),
                               "chapters": finder.state(one["id"]), "columns": columns.get(one["id"], []),
                               "scanning": scanner.waits(one["id"]), "in_line": scanner.in_line(one["id"]), "error": errors.get(one["id"])} for one in added],
                "available": folders.available([one["folder"] for one in added]),
                "writable": folders.writable(), "scan_hours": store.get("scan_hours", SCAN_HOURS),
                "largest_page": store.largest_page() // 1_000_000}

    def column(library, name, ticked=False):
        if not any(c["name"] == name and (c["yes"] is not None or not ticked) for c in store.columns().get(library, [])):
            raise HTTPException(404, "There is no such column in this library")

    @app.put("/api/libraries/{library_id}/columns", status_code=204, dependencies=admins)
    def show_column(body: Seen, key=Depends(shelf)):
        column(key, body.name)
        store.show_column(key, body.name, body.seen)

    @app.post("/api/libraries/{library_id}/read", dependencies=admins)
    def finish_marked(body: Column, key=Depends(shelf), me=Depends(user)):
        """The titles that are ticked in this column of Calibre become finished for who asks, once."""
        column(key, body.name, ticked=True)
        return {"marked": store.finish_marked(me["id"], key, body.name)}

    @app.post("/api/libraries", dependencies=admins)
    def add_library(body: NewLibrary):
        return {"id": new_library(store, folders, scanner, body)}

    @app.put("/api/libraries/{library_id}", status_code=204, dependencies=admins)
    def rename_library(body: Named, key=Depends(shelf)):
        saved(store.name_library(body.name, key), "library")

    @app.put("/api/libraries/{library_id}/finding", status_code=204, dependencies=admins)
    def find_panels(body: Running, key=Depends(shelf)):
        """Start or pause looking for panels in this library."""
        store.set_finding(body.running, key)

    @app.put("/api/libraries/{library_id}/splitting", status_code=204, dependencies=admins)
    def set_sureness(body: Splitting, key=Depends(shelf)):
        """How sure the finder must be of a page in this library to split it, in percent."""
        store.set_sureness(key, finder_that_sure(store, finders, body.sure, body.finder), body.sure)

    @app.put("/api/finder", status_code=204, dependencies=admins)
    def choose_finder(body: ChosenFinder):
        """For the comics from now on. Those that are done stay as they are until a Rescan."""
        if finders.missing(body.finder):
            raise HTTPException(409, "The model files of this panel finder are not there")
        store.set("finder", body.finder)
        store.set("worker", {**(store.get("worker") or {}), "warning": None})       # it was about the one before

    @app.get("/api/libraries/{library_id}/left-out", dependencies=admins)
    def left_out(q: str = Query("", max_length=500), key=Depends(shelf)):
        """The EPUBs that are not in this library, and why. There can be thousands, so only the first ones with these words."""
        words, every = folded(q).split(), store.left_out(key)
        found = [r for r in every if all(w in folded(r["path"]) for w in words)]
        return {"counts": dict(Counter(r["reason"] for r in every)), "found": len(found), "files": [{k: r[k] for k in ("path", "reason", "size")} for r in found[:SHOWN]]}

    @app.put("/api/libraries/{library_id}/left-out", status_code=204, dependencies=admins)
    def forget_left_out(body: Forget, key=Depends(shelf)):
        store.forget_left_out(key, body.path)

    @app.put("/api/comics/{comic_id}/kind", status_code=204, dependencies=admins)
    def set_kind(body: Kind, comic=Depends(wanted)):
        turn_into(store, folders, comic, body.kind)

    @app.put("/api/magazines", dependencies=admins)
    def set_magazines(body: Magazines, request: Request):
        """Those that are EPUBs are left as they are."""
        with store.db() as db:
            ids = [i for i in dict.fromkeys(body.comics) if (r := db.execute("SELECT path FROM comics WHERE id=?", (i,)).fetchone()) and not r["path"].lower().endswith(".epub")]
        changed = store.say_magazine(ids, body.magazine)
        audit.several(request, changed)
        return {"changed": len(changed), "left": len(set(body.comics)) - len(ids)}

    @app.post("/api/libraries/{library_id}/scan", status_code=202, dependencies=admins)
    def scan_library(panels: bool = True, key=Depends(shelf)):
        """Without `panels`, only files and details: the panels of what is new or changed wait for a scan with them."""
        scanner.start(key, panels)

    @app.post("/api/libraries/{library_id}/contents", status_code=202, dependencies=admins)
    def find_chapters(key=Depends(shelf)):
        """Looks for the chapters of all its books without a good contents table, in the background."""
        finder.start(key)

    @app.delete("/api/libraries/{library_id}/contents", status_code=204, dependencies=admins)
    def stop_finding_chapters(key=Depends(shelf)):
        finder.stop(key)

    @app.delete("/api/libraries/{library_id}", status_code=204, dependencies=admins)
    def remove_library(key=Depends(shelf)):
        finder.stop(key)
        store.remove_library(key)
        scanner.start()     # files moved out of it can now come over

    @app.get("/api/status")
    def status(me=Depends(watcher)):
        all_of_it = runs(me)       # what went wrong can name folders and files
        chosen = finders.chosen(store)
        shown, values = rule(me)
        with store.db() as db:
            counts, missing = {}, {}
            for r in db.execute(f"SELECT c.library, c.state, c.missing, count(*) FROM comics c WHERE c.missing<2 AND (c.missing OR c.kind='comic' AND c.magazine=0) AND {shown} "
                                "GROUP BY c.library, c.state, c.missing", values):
                if r[2]:
                    missing[r[0]] = missing.get(r[0], 0) + r[3]
                else:
                    counts.setdefault(r[0], {})[r[1]] = r[3]
            older = dict(db.execute(f"SELECT c.library, count(*) FROM comics c WHERE c.kind='comic' AND c.magazine=0 AND c.state='done' AND c.missing=0 AND c.finder IS NOT ? AND c.error='' AND {shown} "
                                    "GROUP BY c.library", (DONE_BY[chosen], *values)).fetchall()) if not finders.missing(chosen) else {}
            later = dict(db.execute(f"SELECT c.library, count(*) FROM comics c WHERE c.state='queued' AND c.missing=0 AND c.kind='comic' AND c.magazine=0 AND {LATER} AND NOT {ASKED} AND {shown} "
                                    "GROUP BY c.library", values).fetchall())
            magazines = {r[0]: r[1:] for r in db.execute("SELECT c.library, count(*), sum(k.finder IS NOT NULL) FROM comics c LEFT JOIN columns k ON k.fingerprint=c.fingerprint "
                                                         f"WHERE c.magazine=1 AND c.missing=0 AND {shown} GROUP BY c.library", values)}
            current = db.execute(f"SELECT * FROM comics c WHERE c.state='processing' AND {shown} LIMIT 1", values).fetchone()
        errors, finding, guide = (store.get("scan") or {}).get("errors") or {}, store.get("worker"), store.get("guide")
        named = store.named_libraries(me)
        # That a library waits for one they do not know of would tell that there is one
        told = all_of_it or scanner.now is None or scanner.now in {one["id"] for one in named}
        return {"libraries": [{"id": one["id"], "name": one["name"], "running": bool(one["finding"]), "sure": store.sureness(one["id"], chosen), "older": older.get(one["id"], 0), "later": later.get(one["id"], 0), "counts": counts.get(one["id"], {}),
                               "guided": dict(zip(("count", "done"), magazines.get(one["id"], (0, 0))), running=bool(one["guided"]), sure=store.sureness(one["id"], OWN)),
                               "missing": missing.get(one["id"], 0), "scanning": told and scanner.waits(one["id"]), "in_line": told and scanner.in_line(one["id"]),
                               # Its comics are not taken while its folder is not there, see `worker.take`
                               "away": bool(all_of_it and counts.get(one["id"], {}).get("queued")) and not folders.there(one["folder"]),
                               "error": errors.get(one["id"]) if all_of_it else None} for one in named],
                "least": LEAST[chosen], "most": MOST,
                "finders": [{"id": finder, "chosen": finder == chosen, "missing": finders.missing(finder), "with_app": finders.comes_with_the_app(finder)} for finder in FILES] if all_of_it else None,
                "current": {k: current[k] for k in (*PUBLIC, "library")} if current else None,
                "pages_per_minute": store.get("speed"), "worker": finding if all_of_it or not finding else {"device": finding.get("device")},
                "guide": guide if all_of_it or not guide else {"device": guide.get("device")}}

    @app.post("/api/scan", status_code=202, dependencies=admins)
    def start_scan():
        scanner.start()

    @app.put("/api/scan", status_code=204, dependencies=admins)
    def scan_every(body: Often):
        scanner.every(body.hours)

    @app.put("/api/largest-page", status_code=204, dependencies=admins)
    def set_largest_page(body: LargestPage):
        """Larger pages are not read. What was found in a comic stays as it is until its panels are found again."""
        store.set("largest_page", body.megapixels)

    @app.get("/api/checkup", dependencies=admins)
    def look_over(request: Request, library: str | None = None, me=Depends(user)):
        """What in one library, or in all, needs a look."""
        return listing(request, checkup(store, me, library and shelf(library)))

    @app.put("/api/checkup/kept", status_code=204, dependencies=admins)
    def keep_copies(body: Comics):
        keep(store, body.comics)

    @app.put("/api/checkup/apart", status_code=204, dependencies=admins)
    def names_apart(body: Apart):
        keep_apart(store, body.kind, body.library, body.names)
