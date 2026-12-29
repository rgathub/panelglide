"""Where someone is, what they marked, and what they have read."""
from datetime import date
from typing import Annotated

from fastapi import Depends, HTTPException, Query

from .. import apps
from ..answers import stop
from ..bodies import Bookmark, Finished, Hidden, Highlight, HighlightId, Page, PanelNumber, Place, Reading
from ..shelves import entries, series_key
from ..stats import history, in_year, of_title, stats

RATED = 10          # of the year, the highest


def add(app, parts):
    store, folders, user, wanted = parts.store, parts.folders, parts.user, parts.wanted

    @app.put("/api/comics/{comic_id}/place", status_code=204)
    def place(body: Place, comic=Depends(wanted), me=Depends(user)):
        apps.keep_place(store, folders, me, comic, **body.model_dump())

    @app.put("/api/comics/{comic_id}/finished", status_code=204)
    def finished(body: Finished, comic=Depends(wanted), me=Depends(user)):
        store.set_finished(me["id"], comic["id"], body.finished, body.age)

    @app.put("/api/comics/{comic_id}/hidden", status_code=204)
    def hide(body: Hidden, comic=Depends(wanted), me=Depends(user)):
        store.hide(me["id"], body.hidden, comic_id=comic["id"])

    @app.post("/api/comics/{comic_id}/reading", status_code=204)
    def reading(body: Reading, comic=Depends(wanted), me=Depends(user)):
        store.add_reading(me["id"], comic["id"], body.seconds, body.pages, body.day and body.day.isoformat(), body.id)

    @app.put("/api/comics/{comic_id}/bookmarks/{page}/{panel}", status_code=204)
    def bookmark(body: Bookmark, page: Page, panel: PanelNumber, comic=Depends(wanted), me=Depends(user)):
        if not store.bookmark(me["id"], comic["id"], page, panel, body.note):
            raise HTTPException(422, "There are too many bookmarks. Remove some first")

    @app.delete("/api/comics/{comic_id}/bookmarks/{page}/{panel}", status_code=204)
    def unmark(page: Page, panel: PanelNumber, comic=Depends(wanted), me=Depends(user)):
        store.unmark(me["id"], comic["id"], page, panel)

    @app.get("/api/bookmarks")
    def bookmarks(library: str | None = None, me=Depends(user)):
        """All of this user's, of the comics they see, each with the panel to show for it."""
        seen = {e["id"]: e for e in entries(store.library(me, library))}
        return [{**{k: m[k] for k in ("page", "panel", "note", "created")}, "comic": seen[m["comic_id"]], "stop": stop(store, seen[m["comic_id"]], m)}
                for m in store.bookmarks(me["id"]) if m["comic_id"] in seen]

    @app.put("/api/comics/{comic_id}/highlights/{key}", status_code=204)
    def highlight(body: Highlight, key: HighlightId, comic=Depends(wanted), me=Depends(user)):
        """Keeps a highlight under the id the web app gave it, so that it can be sent again. One that is there changes its color and note.

        Also while the file is missing, as it can have been made without a connection."""
        if comic["kind"] != "book":
            raise HTTPException(404, "This is not a book")
        if not store.highlight(me["id"], comic["id"], key, **body.model_dump()):
            raise HTTPException(422, "There are too many highlights in this book")

    @app.delete("/api/comics/{comic_id}/highlights/{key}", status_code=204)
    def remove_highlight(key: HighlightId, comic=Depends(wanted), me=Depends(user)):
        store.remove_highlight(me["id"], comic["id"], key)

    @app.get("/api/highlights")
    def highlights(library: str | None = None, me=Depends(user)):
        """All of this user's, of the books they see."""
        seen = {e["id"]: e for e in entries(store.library(me, library))}
        return [{**{k: v for k, v in h.items() if k != "comic_id"}, "comic": seen[h["comic_id"]]} for h in store.highlights(me["id"]) if h["comic_id"] in seen]

    @app.get("/api/stats")
    def statistics(library: str | None = None, me=Depends(user)):
        with store.db() as db:
            return stats(db, me, library, date.today(), series_key)

    @app.get("/api/history")
    def reading_history(before: Annotated[str | None, Query(pattern=r"^\d{4}-\d\d-\d\d$")] = None, me=Depends(user)):
        """What this user read, day by day, in all libraries."""
        with store.db() as db:
            return history(db, me, before)

    @app.get("/api/comics/{comic_id}/history")
    def history_of(comic=Depends(wanted), me=Depends(user)):
        with store.db() as db:
            return of_title(db, me, comic["id"])

    @app.get("/api/stats/year")
    def year_of(year: Annotated[int | None, Query(ge=1970, le=9999)] = None, me=Depends(user)):
        today = date.today()
        with store.db() as db:
            found = in_year(db, me, year or today.year, today)
        seen = {e["id"]: e for e in entries(store.library(me)) if not e["missing"]}
        shown = lambda c: {k: seen[c][k] for k in ("id", "title", "cover_version")}
        return {**found, "covers": [shown(c) for c in found["covers"] if c in seen],
                "rated": [{**shown(c), "stars": stars} for c, stars in found["rated"] if c in seen][:RATED]}
