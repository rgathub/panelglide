"""The addresses for other apps: the OPDS catalog, KOReader's sync, and the API. They take a key, and never the web app's cookie."""
import base64
import binascii
import contextlib
import time
from typing import Annotated, Literal

from fastapi import Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from . import koreader, opds
from .archive import ArchiveError, why
from .catalog import LETTERS, LONG, PART, Catalog, letter, may_download
from .contents import whereabouts

ASK = {"WWW-Authenticate": 'Basic realm="PanelGlide", charset="UTF-8"'}
MAKE = "Make a key in PanelGlide, in Settings, Account, and use it as the password"
Part = Annotated[int, Query(ge=1, le=100_000)]


class Synced(BaseModel):
    document: str = Field(min_length=1, max_length=100)
    progress: str = Field(max_length=2000)
    percentage: float = Field(allow_inf_nan=False)
    device: str = Field(max_length=200)
    device_id: str = Field(max_length=200)


class At(BaseModel):
    page: int = Field(ge=0, le=100_000)
    panel: int = Field(0, ge=0, le=10_000)
    share: float | None = Field(None, ge=0, le=1)


class Done(BaseModel):
    finished: bool


def keep_place(store, folders, user, comic, page, panel, age=0, share=None, upto=None, undo=False):
    """Where someone is. For a book without `share`, how far that is gets worked out."""
    (store.undo_finish if undo else store.save_place)(user["id"], comic["id"], page, panel, age, share, upto)
    if comic["kind"] == "book" and share is None and not comic["missing"]:
        with contextlib.suppress(ArchiveError, OSError, IndexError):
            if at := whereabouts(folders.path(comic), None, [(page, panel, panel)])["places"][0]:
                store.learn_share(user["id"], comic["id"], page, panel, at["share"])


class NotSynced(Exception):
    """KOReader shows the `message` of an answer."""


def _sent(request):
    """The key in a request. The name beside it does not matter: apps disagree on how to send letters such as é."""
    kind, _, value = request.headers.get("Authorization", "").partition(" ")
    if kind.lower() == "bearer":
        return value
    if kind.lower() == "basic":
        try:
            return base64.b64decode(value, validate=True).decode(errors="replace").rpartition(":")[2]
        except (binascii.Error, ValueError):
            pass
    return ""


def add(app, store, folders, cache):
    def reader(request: Request):
        if found := store.key_user(_sent(request)):
            return found
        raise HTTPException(401, "This needs a key. Make one in PanelGlide: Settings, Account", ASK)

    def syncing(request: Request):
        if found := store.key_user(request.headers.get("x-auth-key", ""), sync=True):
            return found
        raise NotSynced

    @app.exception_handler(NotSynced)
    async def not_synced(_, error):
        return JSONResponse({"message": MAKE}, 401)

    def readable(comic_id: str, me=Depends(reader)):
        comic = store.seen(me, comic_id)
        if not comic or comic["missing"]:
            raise HTTPException(404, "No such comic")
        return comic

    def downloader(me=Depends(reader)):
        if not may_download(me):
            raise HTTPException(403, "You cannot download comics. Ask the admin")
        return me

    # --- pictures and files, for the catalog and the API ---

    def cover(width: int = 400, comic=Depends(readable)):
        try:
            data = cache.cover(folders.path(comic), comic, width, False, store.own_cover(comic))
        except (ArchiveError, OSError) as e:
            raise HTTPException(422, f"Cannot read this cover: {why(e, folders.path(comic))}") from e
        return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})

    def page(number: int, width: int = 1600, comic=Depends(readable)):
        if comic["kind"] == "book":
            raise HTTPException(404, "A book has no such pages")
        try:
            data = cache.get(folders.path(comic), comic, number, width)
        except IndexError:
            raise HTTPException(404, "No such page") from None
        except (ArchiveError, OSError) as e:
            raise HTTPException(422, f"Cannot read this page: {why(e, folders.path(comic))}") from e
        return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})

    def file(may=Depends(downloader), comic=Depends(readable)):
        if not (path := folders.real(comic)):
            raise HTTPException(404, "The comic's file is missing from the library")
        with contextlib.suppress(OSError):      # so that its place is known when KOReader opens it
            store.know_file(comic["fingerprint"], sum=koreader.name_of(path))
        name = comic["path"].rsplit("/", 1)[-1]
        return FileResponse(path, filename=name, media_type=opds.file_type(name), headers={"Cache-Control": "private, no-store"})

    def serve(path, call):
        app.add_api_route(path, call, methods=["GET", "HEAD"])      # some apps ask for the file's name first

    serve("/opds/comics/{comic_id}/cover", cover)
    serve("/opds/comics/{comic_id}/pages/{number}", page)
    serve("/opds/comics/{comic_id}/file/{name}", file)

    # --- the catalog ---

    def catalog(me=Depends(reader)):
        return Catalog(store, folders, me)

    def of_library(library: str | None = None, found=Depends(catalog)):
        """The library that a list is of, if the user has something in it."""
        if library is None:
            return None
        if one := next((one for one in found.libraries() if one["id"] == library), None):
            return one
        raise HTTPException(404, "No such library")

    def listed(found, title, path, ids, part, up="/opds", **values):
        def at(n):
            return opds.address(path, **values, page=n if n > 1 else None)
        shown = found.details(ids[(part - 1) * PART:part * PART])
        return Response(opds.titles(title, at(part), time.time(), shown, found.books, (part, len(ids), PART, at), up),
                        media_type=opds.FEED + "acquisition", headers={"Cache-Control": "private, no-cache"})

    def leading(title, path, entries, part=1, up="/opds", **values):
        def at(n):
            return opds.address(path, **values, page=n if n > 1 else None)
        return Response(opds.places(title, at(part), time.time(), entries[(part - 1) * PART:part * PART], (part, len(entries), PART, at), up),
                        media_type=opds.FEED + "navigation", headers={"Cache-Control": "private, no-cache"})

    def by_letter(title, path, names, one, up):
        """The letters that a long list has, each with its number of names."""
        counts = {}
        for name in names:
            counts[letter(name)] = counts.get(letter(name), 0) + 1
        return leading(title, path, [(shown, opds.address(path, library=one["id"], letter=key), str(counts[key]), path == "/titles")
                                     for key, shown in LETTERS.items() if key in counts], up=up, library=one["id"])

    def inside(one):
        return opds.address(f"/libraries/{one['id']}")

    @app.get("/opds")
    def start(found=Depends(catalog)):
        entries = []
        if found.reading():
            entries.append(("Continue reading", opds.address("/reading"), "Where you stopped", True))
        entries.append(("Recently added", opds.address("/recent"), "The newest first", True))
        if found.collections():
            entries.append(("Collections", opds.address("/collections"), "Yours, in your order", False))
        entries += [(one["name"], inside(one), "Library", False) for one in found.libraries()]
        return leading("PanelGlide", "", entries)

    @app.get("/opds/libraries/{library}")
    def library_lists(found=Depends(catalog), one=Depends(of_library)):
        return leading(one["name"], f"/libraries/{one['id']}", [
            (name, opds.address(path, library=one["id"]), about, titles) for name, path, about, titles in (
                ("Series", "/series", "By name", False), ("Titles", "/titles", "By name", True),
                ("Authors", "/authors", "By name", False), ("Recently added", "/recent", "The newest first", True))])

    @app.get("/opds/reading")
    def reading(page: Part = 1, found=Depends(catalog)):
        return listed(found, "Continue reading", "/reading", found.reading(), page)

    @app.get("/opds/recent")
    def recent(page: Part = 1, found=Depends(catalog), one=Depends(of_library)):
        key = one and one["id"]
        return listed(found, "Recently added", "/recent", found.recent(key), page, one and inside(one) or "/opds", library=key)

    def lettered(one=Depends(of_library)):
        if not one:
            raise HTTPException(404, "No such library")
        return one

    Letter = Annotated[str | None, Query(alias="letter", max_length=5)]

    @app.get("/opds/titles")
    def titles(letter_: Letter = None, page: Part = 1, found=Depends(catalog), one=Depends(lettered)):
        every = found.titles(one["id"])
        if letter_ is None and len(every) > LONG:
            return by_letter("Titles", "/titles", [t for _, t in every], one, inside(one))
        return listed(found, "Titles", "/titles", [i for i, t in every if letter_ in (None, letter(t))], page, inside(one), library=one["id"], letter=letter_)

    @app.get("/opds/series")
    def series(letter_: Letter = None, page: Part = 1, found=Depends(catalog), one=Depends(lettered)):
        every = found.series(one["id"])
        if letter_ is None and len(every) > LONG:
            return by_letter("Series", "/series", [name for _, name, _ in every], one, inside(one))
        return leading("Series", "/series", [(name, opds.address("/series/volumes", library=one["id"], key=key), f"{n} in this series", True)
                                             for key, name, n in every if letter_ in (None, letter(name))], page, inside(one), library=one["id"], letter=letter_)

    @app.get("/opds/series/volumes")
    def volumes(key: str = Query(max_length=1000), page: Part = 1, found=Depends(catalog), one=Depends(lettered)):
        name, ids = found.volumes(one["id"], key)
        if not ids:
            raise HTTPException(404, "No such series")
        return listed(found, name, "/series/volumes", ids, page, opds.address("/series", library=one["id"]), library=one["id"], key=key)

    @app.get("/opds/authors")
    def authors(letter_: Letter = None, page: Part = 1, found=Depends(catalog), one=Depends(lettered)):
        every = found.authors(one["id"])
        if letter_ is None and len(every) > LONG:
            return by_letter("Authors", "/authors", [name for name, _ in every], one, inside(one))
        return leading("Authors", "/authors", [(name, opds.address("/authors/titles", library=one["id"], name=name), f"{n} {'title' if n == 1 else 'titles'}", True)
                                               for name, n in every if letter_ in (None, letter(name))], page, inside(one), library=one["id"], letter=letter_)

    @app.get("/opds/authors/titles")
    def by_author(name: str = Query(max_length=1000), page: Part = 1, found=Depends(catalog), one=Depends(lettered)):
        if not (ids := found.by(one["id"], name)):
            raise HTTPException(404, "No such author")
        return listed(found, name, "/authors/titles", ids, page, opds.address("/authors", library=one["id"]), library=one["id"], name=name)

    @app.get("/opds/collections")
    def collections(page: Part = 1, found=Depends(catalog)):
        return leading("Collections", "/collections", [(c["name"], opds.address(f"/collections/{c['id']}"), f"{len(c['comics'])} in it", True) for c in found.collections()], page)

    @app.get("/opds/collections/{collection_id}")
    def collection(collection_id: str, page: Part = 1, found=Depends(catalog)):
        one = next((c for c in found.collections() if c["id"] == collection_id), None)
        if not one:
            raise HTTPException(404, "No such collection")
        return listed(found, one["name"], f"/collections/{collection_id}", one["comics"], page, "/opds/collections")

    @app.get("/opds/search")
    def search(q: str = Query("", max_length=500), page: Part = 1, found=Depends(catalog)):
        return listed(found, f"Search: {q}", "/search", found.search(q) if q.strip() else [], page, q=q)

    @app.get("/opds/search.xml", dependencies=[Depends(reader)])
    def search_description():
        return Response(opds.search_description(), media_type=opds.DESCRIPTION)

    # --- KOReader's sync ---

    @app.get("/koreader/users/auth")
    def sync_signed_in(me=Depends(syncing)):
        return {"authorized": "OK"}

    @app.post("/koreader/users/create")
    def sync_no_accounts():
        return JSONResponse({"message": MAKE}, 402)

    learner = koreader.Learner(store, folders)

    @app.get("/koreader/syncs/progress/{document}")
    def synced(document: str, me=Depends(syncing)):
        found, known = koreader.pull(store, folders, me, document)
        if not known:
            learner.start()
        return {**{k: v for k, v in found.items() if k != "at"}, "timestamp": int(found["at"])} if found else {}

    @app.put("/koreader/syncs/progress")
    def sync(body: Synced, me=Depends(syncing)):
        at, known = koreader.push(store, folders, me, body.document, body.progress, body.percentage, body.device, body.device_id)
        if not known:
            learner.start()
        return {"document": body.document, "timestamp": int(at)}

    # --- the API ---

    def shown(c):
        return {"id": c["id"], "kind": c["kind"], "title": c["title"], "series": c["series"], "number": c["series_index"], "authors": c["authors"], "genres": c["genres"],
                "publisher": c["publisher"], "year": c["year"], "library": c["library"], "pages": c["pages"], "added": c["added"], "direction": c["direction"], "size": c["size"],
                "place": None if c["page"] is None else {"page": c["page"], "panel": c["panel"], "share": c["share"], "updated": c["updated"]}, "finished": c["finished"]}

    def everything(me=Depends(reader)):
        return Catalog(store, folders, me, books=True)

    @app.get("/api/v1/me")
    def api_me(me=Depends(reader)):
        return {"name": me["name"], "download": may_download(me)}

    @app.get("/api/v1/libraries")
    def api_libraries(found=Depends(everything)):
        counts = found.counts()
        return [{"id": one["id"], "name": one["name"], "comics": counts.get((one["id"], "comic"), 0), "books": counts.get((one["id"], "book"), 0)} for one in found.libraries()]

    @app.get("/api/v1/comics")
    def api_comics(q: str = Query("", max_length=500), library: str | None = None, kind: Literal["comic", "book"] | None = None, sort: Literal["title", "added"] = "title",
                   limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), found=Depends(everything)):
        if library is not None and not any(one["id"] == library for one in found.libraries()):
            raise HTTPException(404, "No such library")
        ids = found.search(q, library, kind, sort)
        return {"total": len(ids), "comics": [shown(c) for c in found.details(ids[offset:offset + limit])]}

    @app.get("/api/v1/comics/{comic_id}")
    def api_comic(comic=Depends(readable), found=Depends(everything)):
        for c in found.details([comic["id"]]):
            return {**shown(c), "description": c["description"]}
        raise HTTPException(404, "No such comic")       # hidden a moment ago

    app.get("/api/v1/comics/{comic_id}/cover")(cover)
    app.get("/api/v1/comics/{comic_id}/pages/{number}")(page)
    serve("/api/v1/comics/{comic_id}/file", file)

    @app.put("/api/v1/comics/{comic_id}/place", status_code=204)
    def api_place(body: At, comic=Depends(readable), me=Depends(reader)):
        keep_place(store, folders, me, comic, body.page, body.panel, share=body.share)

    @app.put("/api/v1/comics/{comic_id}/finished", status_code=204)
    def api_finished(body: Done, comic=Depends(readable), me=Depends(reader)):
        store.set_finished(me["id"], comic["id"], body.finished)
