"""Files that come and go: uploads, downloads, exports and the trash."""
import re
from functools import partial
from pathlib import Path

from fastapi import Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from .. import audit, carry
from ..access import file_name
from ..accounts import runs
from ..answers import UNSAFE, attached, received, streamed
from ..archive import ArchiveError, why
from ..bodies import Comics, Doomed, InTrash, NewUpload
from ..busy import BOOKS, COPIES, EXPORTS
from ..epub import opened
from ..exports import catalog, notes
from ..pages import page_names
from ..uploads import BESIDE, MAX_PIECE


def add(app, parts):
    store, folders, uploads, trash, user, uploader = parts.store, parts.folders, parts.uploads, parts.trash, parts.user, parts.uploader
    downloader, wanted, readable, admins = parts.downloader, parts.wanted, parts.readable, parts.admins

    @app.get("/api/trash", dependencies=admins)
    def in_trash():
        return trash.all()

    @app.post("/api/trash/look", dependencies=admins)
    def before_trash(body: Doomed, me=Depends(user)):
        """Which files would go with these titles, and why some cannot. Changes nothing."""
        return trash.look(body.comics, me, [f.model_dump() for f in body.left_out])

    @app.post("/api/trash", dependencies=admins)
    def to_trash(body: Doomed, request: Request, me=Depends(user)):
        moved, refused = trash.move(body.comics, me, [f.model_dump() for f in body.left_out])
        audit.note(request, moved[0]["title"] if moved else None, len(moved))
        return {"moved": moved, "refused": refused}

    @app.post("/api/trash/back", dependencies=admins)
    def from_trash(body: InTrash, request: Request):
        found = trash.back(body.keys)
        audit.several(request, found.pop("titles"))
        return found

    @app.post("/api/trash/empty", dependencies=admins)
    def empty_trash(body: InTrash, request: Request):
        """Deletes the files of these for good."""
        found = trash.empty(body.keys)
        audit.several(request, found.pop("titles"))
        return found

    @app.get("/api/uploads")
    def about_uploads(library: str, me=Depends(uploader)):
        """`problem` says why this library takes none. `paused` while panels are not being looked for, `hidden` if they may not see what they add."""
        return {"problem": uploads.says(me, uploads.library(me, library)), "paused": not store.finding(library),
                "hidden": not runs(me) and (me["tag_access"] == "only" or me["age_limit"] is not None)}

    @app.post("/api/uploads")
    def start_upload(body: NewUpload, me=Depends(uploader)):
        details = body.details and {"values": body.details.model_dump(exclude={"guessed"}), "guessed": body.details.guessed}
        return {"id": uploads.start(me, body.library, body.name, body.size, details)}

    @app.put("/api/uploads/{upload_id}/files/{name}", status_code=204)
    async def upload_beside(upload_id: str, name: str, request: Request, me=Depends(uploader)):
        """A cover.jpg or metadata.opf for the folder of this comic."""
        data = await received(request, BESIDE[name][1] if name in BESIDE else 1024, "This file is too large")
        me = await run_in_threadpool(parts.still, request, uploader)       # it can have taken long to arrive
        await run_in_threadpool(uploads.beside, me, upload_id, name, data)

    @app.put("/api/uploads/{upload_id}")
    async def upload_piece(upload_id: str, at: int, request: Request, me=Depends(uploader)):
        data = await received(request, MAX_PIECE, "This piece is too large")
        me = await run_in_threadpool(parts.still, request, uploader)
        return {"received": await run_in_threadpool(uploads.piece, me, upload_id, at, data)}

    @app.post("/api/uploads/{upload_id}/finish")
    def finish_upload(upload_id: str, request: Request, me=Depends(uploader)):
        again = (upload_id, me["id"]) in uploads.done       # the answer did not come, so it is asked twice
        done = uploads.finish(me, upload_id)
        audit.note(request, done["name"], 0 if again or done["known"] else 1)
        return done

    @app.delete("/api/uploads/{upload_id}", status_code=204)
    def cancel_upload(upload_id: str, me=Depends(uploader)):
        uploads.cancel(me, upload_id)

    @app.get("/api/comics/{comic_id}/file", dependencies=[Depends(downloader)])
    def download(details: bool = False, look: bool = False, comic=Depends(readable), me=Depends(user)):
        """The file itself, as it is in the library, or with `details` a copy that has the details in it. With `look` only whether that works."""
        if not (path := folders.real(comic)):
            raise HTTPException(404, "The comic's file is missing from the library")
        if details:
            with COPIES.turn():
                try:
                    if comic["kind"] == "book":
                        with opened(path):
                            pass
                    else:
                        now = Path(path).stat()        # the file may be another one since the last scan
                        page_names(path, {"size": now.st_size, "mtime": int(now.st_mtime)})
                except (ArchiveError, OSError) as e:
                    raise HTTPException(422, f"Cannot read this file: {why(e, path)}") from e
                if look:
                    return Response(status_code=204)
                cover = store.own_cover(comic)
                name, size, pieces = carry.copy(Path(path), now_of(store.library(me, only=[comic["id"]], whole=True)[0]), cover if cover and cover.is_file() else None, runs(me),
                                                file_name(comic, me))
            return streamed(pieces, Path(file_name(comic, me)).stem + Path(name).suffix, "application/octet-stream", size)
        return FileResponse(path, filename=file_name(comic, me), media_type="application/octet-stream", headers={"Cache-Control": "private, no-store"})

    def now_of(row):
        """The details of a title to take along, with those that are only shown."""
        return {**store.details(row["id"])[0], **{k: row[k] for k in ("published", "own", "stars")}}

    @app.post("/api/details/export", dependencies=admins)
    def export_details(body: Comics, me=Depends(user)):
        """A metadata.opf for each of these titles, in the folders of the library, as a ZIP."""
        rows = {r["id"]: r for r in store.library(me, whole=True)}
        wanted = [rows[key] for key in dict.fromkeys(body.comics) if key in rows]
        names = {one["id"]: re.sub(UNSAFE, "-", one["name"]) for one in store.libraries()}
        several = len({r["library"] for r in wanted}) > 1
        titles = [(f"{names[r['library']]}/{r['path']}" if several else r["path"], folders.path(store.comic(r["id"])), partial(now_of, r), store.own_cover(r)) for r in wanted]
        return streamed(carry.library(titles), "Details.zip", "application/zip")

    @app.get("/api/notes")
    @EXPORTS.work
    def all_notes(library: str | None = None, me=Depends(user)):
        """This user's highlights and notes, as a file."""
        return attached(notes(store, folders, me, library), "Highlights and notes.md", "text/markdown")

    @app.get("/api/comics/{comic_id}/notes")
    @BOOKS.work
    def notes_of(comic=Depends(wanted), me=Depends(user)):
        return attached(notes(store, folders, me, comic=comic), f"{comic['title']}.md", "text/markdown")

    @app.post("/api/list")
    def list_of(body: Comics, me=Depends(user)):
        """These titles as a file for a spreadsheet."""
        return attached(catalog(store, me, body.comics), "Library.csv", "text/csv")
