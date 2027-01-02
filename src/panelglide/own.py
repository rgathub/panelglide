"""The part of the API with what a user keeps: bookmarks, highlights, ratings, collections, and what they have read."""
from datetime import date, datetime, timezone
from typing import Annotated, Literal

from fastapi import Depends, HTTPException, Path, Query, Response
from pydantic import BaseModel, Field, StringConstraints, model_validator

from .accounts import runs
from .bodies import HighlightId, Name, Page, PanelNumber, Reading
from .shelves import series_key
from .stats import history, in_year, stats

NOTE = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
DAY = r"^\d{4}-\d\d-\d\d$"


def moment(seconds):
    return None if seconds is None else datetime.fromtimestamp(int(seconds), timezone.utc)


class Bookmark(BaseModel):
    comic: str = Field(description="The id of the comic or book")
    page: int = Field(description="As in the progress")
    panel: int = Field(description="As in the progress")
    note: str
    created_at: datetime


class Note(BaseModel):
    note: NOTE = ""


class NewHighlight(BaseModel):
    """Of one that is there, only the color and the note change."""
    page: int = Field(ge=0, le=100_000, description="The part of the book. From 0")
    panel: int = Field(ge=0, le=100_000, description="The paragraph in which it starts. From 0")
    start: int = Field(ge=0, le=50_000_000, description="Where it starts in the text of the part, in UTF-16 units")
    end: int = Field(ge=1, le=50_000_000, description="Where it ends")
    text: str = Field(min_length=1, max_length=5000)
    color: Literal["yellow", "green", "blue", "pink"] = "yellow"
    note: NOTE = ""

    @model_validator(mode="after")
    def forward(self):
        if self.end <= self.start:
            raise ValueError("A highlight ends after it starts")
        return self


class Highlight(NewHighlight):
    id: str
    color: str = Field(description="yellow, green, blue or pink. There can be more later")
    comic: str = Field(description="The id of the book")
    created_at: datetime


class Stars(BaseModel):
    stars: Literal[1, 2, 3, 4, 5]


class Collection(BaseModel):
    id: str
    name: str
    comics: list[str] = Field(description="The ids of those that this user sees, in order")
    shared: bool = Field(description="Whether other users see it too")
    owner: str | None = Field(description="The name of whose it is. Null for this user's own")
    library: str | None = Field(description="The id of the library that all its comics are of. Null as long as none is decided")


class NewCollection(BaseModel):
    name: Name
    library: str | None = Field(None, max_length=100, description="The id of the library it is for. Without one, the first comic decides")


class ChangedCollection(BaseModel):
    """What is left out stays."""
    name: Name | None = None
    shared: bool | None = None
    order: list[str] | None = Field(None, max_length=100_000, description="The ids of its comics as they should follow. Others go last. None is added or taken out")


class Day(BaseModel):
    day: date
    seconds: float
    pages: int


class Statistics(BaseModel):
    """What this user has read, in all libraries."""
    finished: int
    finished_this_year: int
    run: int = Field(description="Days in a row that were read on, up to today or yesterday")
    longest_run: int
    days: list[Day] = Field(description="Of the last 365 days, those that were read on")


class Year(BaseModel):
    year: int
    finished: int
    seconds: float
    pages: int
    days: int = Field(description="On how many days there was a minute of reading or more")
    longest_run: int
    months: list[float] = Field(description="The seconds of each month, from January")
    years: list[int] = Field(description="The years that have something, the last first")


class ReadTitle(BaseModel):
    comic: str = Field(description="Its id")
    title: str
    seconds: float
    pages: int
    finished: bool = Field(description="Whether it was finished on this day")
    deleted: bool = Field(description="Whether it is not in the library any more")


class ReadDay(BaseModel):
    day: date
    titles: list[ReadTitle]


class History(BaseModel):
    items: list[ReadDay]
    next: str | None = Field(description="Give this as `before` for the days before these. Null when there are none")


def add(store, serve, reader, readable, everything, whole, paged, parts):
    """`whole` checks that a comic has this page. `paged` makes a list in parts, of the kind that `parts` gives."""
    limited, skipped = Query(50, ge=1, le=200), Query(0, ge=0)

    def of(kept, me, comic):
        """All that this user keeps of a kind, or that of one comic, the newest first."""
        return sorted(({"comic_id": comic, **one} for one in kept(me["id"], comic)), key=lambda one: -one["created"])

    # --- bookmarks ---

    def marked(comic_id, m):
        return Bookmark(comic=comic_id, page=m["page"], panel=m["panel"], note=m["note"], created_at=moment(m["created"]))

    @serve("GET", "/bookmarks", "listBookmarks", "This user's bookmarks, the newest first", 422)
    def bookmarks(response: Response, comic: str | None = Query(None, description="Only of the comic with this id"), limit: int = limited, offset: int = skipped,
                  me=Depends(reader), found=Depends(everything)) -> parts(Bookmark):
        marks = of(store.bookmarks, me, comic)
        there = found.present({m["comic_id"] for m in marks})
        return paged(response, "/bookmarks", [marked(m["comic_id"], m) for m in marks if m["comic_id"] in there], limit, offset, comic=comic)

    @serve("PUT", "/comics/{comic_id}/bookmarks/{page}/{panel}", "putBookmark", "Mark this spot, or change its note", 404, 409, 422, says={409: "There are too many"})
    def bookmark(body: Note, page: Page, panel: PanelNumber, comic=Depends(readable), me=Depends(reader), found=Depends(everything)) -> Bookmark:
        whole(comic, found, page)
        if not store.bookmark(me["id"], comic["id"], page, panel, body.note):
            raise HTTPException(409, "There are too many bookmarks. Remove some first")
        if at := next((m for m in store.bookmarks(me["id"], comic["id"]) if (m["page"], m["panel"]) == (page, panel)), None):
            return marked(comic["id"], at)
        raise HTTPException(404, "No such bookmark")        # removed a moment ago

    @serve("DELETE", "/comics/{comic_id}/bookmarks/{page}/{panel}", "deleteBookmark", "Remove a bookmark", 404, 422, status_code=204)
    def unmark(page: Page, panel: PanelNumber, comic=Depends(readable), me=Depends(reader)) -> None:
        store.unmark(me["id"], comic["id"], page, panel)

    # --- highlights ---

    def lit(comic_id, h):
        return Highlight(id=h["id"], comic=comic_id, page=h["chapter"], **{k: h[k] for k in ("panel", "start", "end", "text", "color", "note")}, created_at=moment(h["created"]))

    @serve("GET", "/highlights", "listHighlights", "This user's highlights in books, the newest first", 422)
    def highlights(response: Response, comic: str | None = Query(None, description="Only of the book with this id"), limit: int = limited, offset: int = skipped,
                   me=Depends(reader), found=Depends(everything)) -> parts(Highlight):
        lights = of(store.highlights, me, comic)
        there = found.present({h["comic_id"] for h in lights})
        return paged(response, "/highlights", [lit(h["comic_id"], h) for h in lights if h["comic_id"] in there], limit, offset, comic=comic)

    @serve("PUT", "/comics/{comic_id}/highlights/{highlight_id}", "putHighlight", "Keep a highlight under an id that you make: 32 of 0-9 and a-f. It can be sent again", 404, 409, 422,
           says={409: "There are too many, or this id is one of another book"})
    def highlight(body: NewHighlight, highlight_id: HighlightId, comic=Depends(readable), me=Depends(reader), found=Depends(everything)) -> Highlight:
        if comic["kind"] != "book":
            raise HTTPException(422, "Only books have highlights")
        whole(comic, found, body.page)
        kept = body.model_dump()
        if not store.highlight(me["id"], comic["id"], highlight_id, chapter=kept.pop("page"), **kept):
            raise HTTPException(409, "There are too many highlights, or this id is one of another book")
        if at := next((h for h in store.highlights(me["id"], comic["id"]) if h["id"] == highlight_id), None):
            return lit(comic["id"], at)
        raise HTTPException(404, "No such highlight")       # removed a moment ago

    @serve("DELETE", "/comics/{comic_id}/highlights/{highlight_id}", "deleteHighlight", "Remove a highlight", 404, 422, status_code=204)
    def remove_highlight(highlight_id: HighlightId, comic=Depends(readable), me=Depends(reader)) -> None:
        store.remove_highlight(me["id"], comic["id"], highlight_id)

    # --- stars, and what Home leaves out ---

    @serve("PUT", "/comics/{comic_id}/stars", "putStars", "Rate it", 404, 422, status_code=204)
    def rate(body: Stars, comic=Depends(readable), me=Depends(reader)) -> None:
        store.give_stars(me, [comic["id"]], body.stars)

    @serve("DELETE", "/comics/{comic_id}/stars", "deleteStars", "Take the rating away", 404, 422, status_code=204)
    def unrate(comic=Depends(readable), me=Depends(reader)) -> None:
        store.give_stars(me, [comic["id"]], None)

    @serve("PUT", "/comics/{comic_id}/hidden", "hideComic", "Leave it out of Continue reading, until it is read again", 404, 422, status_code=204)
    def hide(comic=Depends(readable), me=Depends(reader)) -> None:
        store.hide(me["id"], True, comic_id=comic["id"])

    @serve("DELETE", "/comics/{comic_id}/hidden", "showComic", "Have it in Continue reading again", 404, 422, status_code=204)
    def show(comic=Depends(readable), me=Depends(reader)) -> None:
        store.hide(me["id"], False, comic_id=comic["id"])

    # --- collections ---

    def collected(me, found):
        every = store.collections(me, others=True)
        there = found.present({i for c in every for i in c["comics"]})
        shown = [Collection(**{k: c[k] for k in ("id", "name", "shared", "owner", "library")}, comics=[i for i in c["comics"] if i in there]) for c in every]
        return [c for c in shown if c.comics or c.owner is None]

    def one_of(me, found, key):
        if one := next((c for c in collected(me, found) if c.id == key), None):
            return one
        raise HTTPException(404, "No such collection")

    def owned(collection_id: str, me=Depends(reader)):
        if not store.has_collection(me, collection_id):
            raise HTTPException(404, "No such collection")
        return collection_id

    def named(name, me, key=None, library=None):
        try:
            made = store.name_collection(me["id"], name, key, library)
        except ValueError as e:
            raise HTTPException(409, str(e)) from e
        if not made:
            raise HTTPException(409, "There is already a collection with that name")
        return made

    taken = {409: "There is one with this name, or there are too many"}

    @serve("GET", "/collections", "listCollections", "This user's collections, then those that others share", 422)
    def collections(response: Response, limit: int = limited, offset: int = skipped, me=Depends(reader), found=Depends(everything)) -> parts(Collection):
        return paged(response, "/collections", collected(me, found), limit, offset)

    @serve("POST", "/collections", "addCollection", "Make a collection", 404, 409, 422, says=taken | {404: "There is no such library"}, status_code=201)
    def add_collection(body: NewCollection, me=Depends(reader), found=Depends(everything)) -> Collection:
        if body.library is not None and body.library not in {one["id"] for one in store.libraries(me)}:
            raise HTTPException(404, "No such library")
        return one_of(me, found, named(body.name, me, library=body.library))

    @serve("GET", "/collections/{collection_id}", "getCollection", "One collection", 404, 422)
    def collection(collection_id: str, me=Depends(reader), found=Depends(everything)) -> Collection:
        return one_of(me, found, collection_id)

    @serve("PATCH", "/collections/{collection_id}", "changeCollection", "Rename, share or order one's own", 403, 404, 409, 422, says=taken | {403: "This user may not share"})
    def change_collection(body: ChangedCollection, key=Depends(owned), me=Depends(reader), found=Depends(everything)) -> Collection:
        if body.shared and not runs(me) and not me["share"]:
            raise HTTPException(403, "You cannot share collections. Ask the admin")
        if body.name is not None:
            named(body.name, me, key)
        if body.order is not None:
            store.order_collection(key, body.order, me, missing=False)
        if body.shared is not None:
            store.share_collection(key, body.shared)
        return one_of(me, found, key)

    @serve("DELETE", "/collections/{collection_id}", "deleteCollection", "Delete one's own. The comics stay", 404, 422, status_code=204)
    def delete_collection(key=Depends(owned)) -> None:
        store.delete_collection(key)

    @serve("PUT", "/collections/{collection_id}/comics/{comic_id}", "addToCollection", "Put a comic in one's own, as the last", 404, 409, 422, says={409: "The collection is for comics of another library"}, status_code=204)
    def collect(key=Depends(owned), comic=Depends(readable)) -> None:
        try:
            store.collect(key, comic["id"], True)
        except ValueError as e:
            raise HTTPException(409, str(e)) from e

    @serve("DELETE", "/collections/{collection_id}/comics/{comic_id}", "removeFromCollection", "Take a comic out of one's own", 404, 422, status_code=204)
    def uncollect(key=Depends(owned), comic=Depends(readable)) -> None:
        store.collect(key, comic["id"], False)

    # --- reading ---

    @serve("POST", "/comics/{comic_id}/reading", "addReading", "Add time that was spent reading, for the statistics", 404, 422, status_code=204)
    def reading(body: Reading, comic=Depends(readable), me=Depends(reader)) -> None:
        store.add_reading(me["id"], comic["id"], body.seconds, body.pages, body.day and body.day.isoformat(), body.id)

    @serve("GET", "/statistics", "getStatistics", "What this user has read")
    def statistics(me=Depends(reader)) -> Statistics:
        with store.db() as db:
            found = stats(db, me, None, date.today(), series_key)
        return Statistics(finished=found["finished"]["all"], finished_this_year=found["finished"]["year"], run=found["run"]["now"], longest_run=found["run"]["longest"], days=found["days"])

    @serve("GET", "/statistics/{year}", "getYear", "What this user has read in one year", 422)
    def one_year(year: Annotated[int, Path(ge=1970, le=9999)], me=Depends(reader)) -> Year:
        with store.db() as db:
            found = in_year(db, me, year, date.today())
        return Year(longest_run=found["run"], **{k: found[k] for k in ("year", "finished", "seconds", "pages", "days", "months", "years")})

    @serve("GET", "/history", "getHistory", "What this user read on each day, the last first, 30 days at a time", 422)
    def days(before: str | None = Query(None, pattern=DAY, description="Only days before this one, such as 2026-12-24"), me=Depends(reader)) -> History:
        with store.db() as db:
            found = history(db, me, before)
        return History(items=[ReadDay(day=d["day"], titles=[ReadTitle(comic=t["id"], **{k: t[k] for k in ("title", "seconds", "pages", "finished", "deleted")}) for t in d["titles"]])
                              for d in found["days"]], next=found["next"])
