"""Correcting the details of titles, their covers, and the files beside them."""
import re
from pathlib import PurePosixPath

from fastapi import Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool

from .. import fetch, files
from ..access import COUNTED, file_name, limited
from ..accounts import runs
from ..answers import received
from ..archive import ArchiveError
from ..bodies import Details, Link, Rows, SeveralDetails
from ..busy import FETCHING, PICTURES
from ..details import NAMED
from ..match import NAMES as PROVIDERS
from ..pages import page_names, picture
from ..shelves import series_name
from ..store import Replaced

FILE_CHANGED = "The file of this comic has changed. Open this page again to choose a cover"


def pages_of(folders, comic):
    if comic["kind"] == "book":     # none of which can be its cover
        return 0
    try:
        return len(page_names(folders.path(comic), comic))
    except (ArchiveError, OSError):
        return 0


def named(values):
    return {**values, "series": series_name(values["series"])} if "series" in values else values


def correct(store, folders, me, comic, body):
    """What was sent of the `Details`. `version` is of the file that the cover page was chosen from."""
    changes = body.model_dump(exclude_unset=True, exclude={"version", "back", "matched"})
    if "roles" in changes:
        changes["roles"] = [list(p) for p in dict.fromkeys(changes["roles"])]
    if body.cover_page is not None:
        if body.version != comic["fingerprint"]:
            raise HTTPException(409, FILE_CHANGED)
        if not 0 <= body.cover_page < pages_of(folders, comic):
            raise HTTPException(422, "There is no such page")
    try:
        if not store.edit(me, [comic["id"]], lambda i, now: changes, body.back, body.version if body.cover_page is not None else None,
                          source=lambda i: body.matched and (body.matched.provider, body.matched.id)):
            raise HTTPException(404, "No such comic")
    except Replaced as e:
        raise HTTPException(409, FILE_CHANGED) from e
    if "cover_page" in changes:
        store.set_own_cover(comic["id"])


def add(app, parts):
    store, folders, cache, user, editor, wanted = parts.store, parts.folders, parts.cache, parts.user, parts.editor, parts.wanted
    admins, editors, still = parts.admins, parts.editors, parts.still

    @app.get("/api/comics/{comic_id}/details", dependencies=editors)
    def details(comic=Depends(wanted)):
        (values, found), matched = store.details(comic["id"]), store.matched(comic["id"])
        return {"kind": comic["kind"], "magazine": bool(comic["magazine"]), "epub": comic["path"].lower().endswith(".epub"), "values": named(values), "found": named(found), "cover_page": comic["cover_page"], "own_cover": bool(comic["own_cover"]),
                "pages": pages_of(folders, comic), "version": comic["fingerprint"], "matched": matched and {"name": PROVIDERS[matched["provider"]], "at": matched["at"]}}

    @app.put("/api/comics/{comic_id}/details", status_code=204, dependencies=editors)
    def edit(body: Details, comic=Depends(wanted), me=Depends(user)):
        correct(store, folders, me, comic, body)

    @app.put("/api/comics/{comic_id}/cover", status_code=204, dependencies=editors)
    async def own_cover(request: Request, comic_id: str, comic=Depends(wanted)):
        data = await received(request, 20 * 1024 ** 2, "This picture is larger than 20 MB")
        try:
            data = await run_in_threadpool(picture, data)
        except ArchiveError as e:
            raise HTTPException(422, str(e)) from e
        me = await run_in_threadpool(still, request)       # the picture can have taken long to arrive
        comic = await run_in_threadpool(wanted, comic_id, me)
        await run_in_threadpool(store.set_own_cover, comic["id"], data)

    @app.post("/api/pictures", dependencies=editors)
    def internet_picture(body: Link):
        """A picture from the internet, for the browser to show and maybe upload as a cover."""
        try:
            with FETCHING.turn():
                return Response(fetch.picture(body.url), media_type="image/jpeg")
        except fetch.FetchError as e:
            raise HTTPException(422, str(e)) from e

    @app.get("/api/comics/{comic_id}/files", dependencies=editors)
    def comic_files(comic=Depends(wanted), me=Depends(user)):
        """To others than the admin, not that the folder has more comics: they could be hidden from them."""
        found = files.files(store, folders, comic)
        if runs(me):
            return found
        own = PurePosixPath(comic["path"]).name
        return {**found, "shared": False, "folder": re.sub(rf"{COUNTED}$", "", found["folder"]) if comic["uploaded"] and limited(me) else found["folder"],
                "files": [{**f, "name": file_name(comic, me)} if f["name"] == own else f for f in found["files"]]}

    @app.get("/api/comics/{comic_id}/files/{name}/picture", dependencies=editors)
    @PICTURES.pictures
    def picture_beside(name: str, comic=Depends(wanted)):
        path, file = files.picture(store, folders, comic, name)
        try:
            data = cache.beside(path, comic, file)
        except (ArchiveError, OSError) as e:
            raise HTTPException(422, "This picture cannot be read") from e
        # The app's address for it has its size and time, so a changed one has a new address
        return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})

    @app.delete("/api/comics/{comic_id}/files/{name}", status_code=204, dependencies=admins)
    def delete_beside(name: str, size: int, modified: int, comic=Depends(wanted)):
        files.delete(store, folders, comic, name, size, modified)

    @app.put("/api/details", status_code=204)
    def edit_several(body: SeveralDetails, me=Depends(editor)):
        if body.number_from is not None and body.number_from + len(body.comics) - 1 > 100_000:
            raise HTTPException(422, "The last number would be over 100000")
        same = body.model_dump(include={"series", "publisher", "year", "language"}, exclude_unset=True)

        def changes(i, now):
            lists = {name: change.on(now[name]) for name in ("authors", "genres", "labels", *NAMED) if (change := getattr(body, name))}
            numbered = body.number_from is not None and same.get("series", now["series"])      # a number is one in a series
            return {**same, **lists, **({"series_index": body.number_from + i} if numbered else {})}
        if not store.edit(me, body.comics, changes):
            raise HTTPException(404, "One of these comics is not available any more, so nothing was saved")

    @app.put("/api/details/rows", status_code=204)
    def edit_rows(body: Rows, me=Depends(editor)):
        """Each comic its own changes: all of them, or none."""
        rows = []
        for row in body.rows:
            changes = row.model_dump(exclude_unset=True, exclude={"id", "version", "back", "cover_page", "matched"})
            if "roles" in changes:
                changes["roles"] = [list(p) for p in dict.fromkeys(changes["roles"])]
            rows.append(changes)
        if len({r.id for r in body.rows}) != len(body.rows):
            raise HTTPException(422, "A comic is in more than one row")
        if not store.edit(me, [r.id for r in body.rows], lambda i, now: rows[i]):
            raise HTTPException(404, "One of these comics is not available any more, so nothing was saved")
