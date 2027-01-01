"""The lists of titles, and opening one: its pages, cover and panels."""
import json
from datetime import date

from fastapi import Depends, HTTPException, Request, Response

from .. import audit
from ..access import rule
from ..accounts import runs
from ..answers import listing, page_answer, stop
from ..archive import ArchiveError, why
from ..bodies import Direction, Panels, SeriesDirection, SeriesHidden, SeriesView
from ..busy import PICTURES
from ..details import CREATORS, with_authors
from ..like import like
from ..pages import page_names
from ..shelves import entries, filled, following, home, outline, series_key


def add(app, parts):
    store, folders, cache, user, fixer = parts.store, parts.folders, parts.cache, parts.user, parts.fixer
    wanted, readable, private, fixers = parts.wanted, parts.readable, parts.private, parts.fixers

    @app.get("/api/comics")
    def comics(request: Request, library: str | None = None, me=Depends(user)):
        return listing(request, entries(store.library(me, library)))

    @app.get("/api/home")
    def home_shelves(request: Request, library: str | None = None, me=Depends(user)):
        chosen = home(outline(store.outline(me, library)), date.today())
        ids = list({c["id"]: None for _, found in chosen for c in found})
        shelves = [(name, found) for name, found in filled(chosen, entries(store.library(me, library, only=ids))) if found]
        return listing(request, [{"name": name, "comics": [{**c, "stop": stop(store, c)} for c in found] if name == "Continue reading" else found}
                                 for name, found in shelves])

    @app.get("/api/comics/{comic_id}/like")
    def more_like_it(request: Request, comic=Depends(readable), me=Depends(user)):
        return listing(request, like(store, me, comic))

    @app.get("/api/comics/{comic_id}")
    def open_comic(comic=Depends(readable), me=Depends(user)):
        """Opening a comic that is still waiting moves it to the front of the queue."""
        store.bump(comic["id"])
        store.bump_columns(comic["id"])
        found = store.guided_pages(comic) or store.ready_pages(comic["id"])
        if comic["kind"] == "book":
            found = [{"name": str(n + 1)} for n in range(comic["page_count"])]
        try:
            pages = found if found is not None else [{"name": n} for n in page_names(folders.path(comic), comic)]
        except (ArchiveError, OSError) as e:
            if comic["state"] != "failed" or comic["magazine"]:       # a magazine shows nothing of a failed search for panels
                raise HTTPException(422, f"Cannot read this comic: {why(e, folders.path(comic))}") from e
            pages = []  # its own page still shows why it failed
        everything = entries(store.library(me, comic["library"], beside=comic))
        entry = next((e for e in everything if e["id"] == comic["id"]), None)
        if not entry:       # hidden a moment ago
            raise HTTPException(404, "No such comic")
        roles = {}
        with store.db() as db:
            pairs = db.execute("SELECT name, role FROM comic_roles WHERE comic_id=?", (comic["id"],)).fetchall()
        for name, role in with_authors(entry["authors"], pairs):
            roles.setdefault(name, []).append(role)
        roles = {name: sorted(roles[name], key=CREATORS.index) for name in entry["authors"] if name in roles}
        finder = store.get("worker") or {}
        stopped = finder.get("warning") if not finder.get("device") else None
        if not runs(me):       # it can name folders of the server
            stopped = "the admin can see why" if stopped and me["fix"] else None
        more = json.loads(comic["more"]) if comic["more"] else {}
        return {**entry, **more, "isbn": comic["isbn"], "finding": bool(store.finds(comic)),
                "finder_problem": stopped, "roles": roles, "description": comic["description"], "version": comic["fingerprint"], "uploaded": bool(comic["uploaded"]), "pages": pages,
                "guided": store.columns_state(comic), "bookmarks": store.bookmarks(me["id"], comic["id"]), "highlights": store.highlights(me["id"], comic["id"]),
                "next": following(everything, comic["id"])}

    @app.get("/api/comics/{comic_id}/pages/{number}", dependencies=private)
    @PICTURES.pictures
    def page(number: int, width: int = 1600, comic=Depends(readable)):
        return page_answer(cache, folders, comic, number, width)

    @app.get("/api/comics/{comic_id}/cover", dependencies=private)
    @PICTURES.pictures
    def cover(width: int = 400, found: bool = False, comic=Depends(readable)):
        try:
            data = cache.cover(folders.path(comic), comic, width, found, store.own_cover(comic))
        except (ArchiveError, OSError) as e:
            raise HTTPException(422, f"Cannot read this cover: {why(e, folders.path(comic))}") from e
        # The address includes the cover's version, so a replaced cover has a new address
        return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=2592000"})

    def correctable(number: int, version: str, comic=Depends(wanted)):
        """`version` is of the file as it was opened: the same number can be another page since then."""
        if comic["magazine"]:
            raise HTTPException(409, "A magazine has no panels. Make it a comic first")
        result = store.read_panels(comic["id"]) if comic["state"] == "done" else None
        if not result:
            raise HTTPException(409, "The panels of this comic have not been found yet")
        if version != comic["fingerprint"]:
            raise HTTPException(409, "The file of this comic has changed. Close it and open it again")
        if not 0 <= number < len(result["pages"]):
            raise HTTPException(404, "No such page")
        return comic["id"]

    @app.put("/api/comics/{comic_id}/pages/{number}/panels", status_code=204, dependencies=fixers)
    def correct(body: Panels, number: int, comic_id=Depends(correctable)):
        store.correct(comic_id, number, body.model_dump())

    @app.delete("/api/comics/{comic_id}/pages/{number}/panels", status_code=204, dependencies=fixers)
    def reset(number: int, comic_id=Depends(correctable)):
        store.correct(comic_id, number, None)

    def volumes(me, library, key):
        """The ids of the volumes of a series that this user may see."""
        shown, values = rule(me, library)
        with store.db() as db:
            rows = db.execute(f"SELECT c.id, c.series FROM comics c WHERE {shown}", values).fetchall()
        ids = [r["id"] for r in rows if key and series_key(r["series"]) == key]
        if not ids:
            raise HTTPException(404, "No such series")
        return ids

    @app.put("/api/series/direction", status_code=204)
    def series_direction(body: SeriesDirection, request: Request, me=Depends(fixer)):
        ids = volumes(me, body.library, body.key)
        for comic_id in ids:
            store.set_direction(comic_id, body.direction)
        audit.note(request, store.comic(ids[0])["title"], len(ids))

    @app.put("/api/series/hidden", status_code=204)
    def hide_series(body: SeriesHidden, me=Depends(user)):
        volumes(me, body.library, body.key)
        store.hide(me["id"], body.hidden, library=body.library, series=body.key)

    @app.put("/api/comics/{comic_id}/direction", status_code=204, dependencies=fixers)
    def direction(body: Direction, comic=Depends(wanted)):
        store.set_direction(comic["id"], body.direction)

    @app.put("/api/comics/{comic_id}/view", status_code=204)
    def view_of_series(body: SeriesView, comic=Depends(wanted), me=Depends(user)):
        """How its series opens for this user."""
        store.set_view(me["id"], comic, body.view)

    @app.post("/api/comics/{comic_id}/process", status_code=204, dependencies=fixers)
    def process(comic=Depends(readable)):
        if comic["magazine"]:
            raise HTTPException(409, "A magazine has no panels. Make it a comic first")
        store.ask(comic["id"])
