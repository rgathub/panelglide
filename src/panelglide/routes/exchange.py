"""Panels as files for another PanelGlide, and those that come from one. For admins."""
from functools import partial

from fastapi import Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool

from .. import audit, exchange
from ..answers import attached, streamed
from ..bodies import PanelImport


def add(app, parts):
    store, folders, files, admin, admins = parts.store, parts.folders, parts.exchange, parts.admin, parts.admins

    @app.get("/api/comics/{comic_id}/panels/file", dependencies=admins)
    def export_comic(comic=Depends(parts.wanted)):
        if comic["magazine"]:
            raise HTTPException(409, "A magazine has no panels. Make it a comic first")
        if not (one := exchange.shared(store, folders, comic)):
            raise HTTPException(409, "The panels of this comic have not been found yet")
        return attached(exchange.text(one), f"{comic['title']}.panels.json", "application/json")

    @app.get("/api/libraries/{library_id}/panels/file")
    def export_library(library_id: str, me=Depends(admin)):
        if not (name := next((one["name"] for one in store.libraries() if one["id"] == library_id), None)):
            raise HTTPException(404, "No such library")
        return streamed(exchange.library(store, folders, exchange.comics_of(store, me, library_id)), f"{name}.panels.zip", "application/zip")

    @app.post("/api/panels/files")
    async def look(request: Request, comic: str | None = Query(None, max_length=100), me=Depends(admin)):
        """Take a file with panels, and say what it is for. No panels are saved."""
        key = await files.receive(request.stream())
        try:
            me = await run_in_threadpool(parts.still, request, admin)       # it can have taken long to arrive
            return await run_in_threadpool(partial(files.look, me, key, comic))
        except Exception:
            files.forget(key)
            raise

    @app.post("/api/panels/files/{key}")
    def save(key: str, body: PanelImport, request: Request, me=Depends(admin)):
        changed = files.save(me, key, [(c.entry, c.comic) for c in body.confirmed], body.comic, body.directions)
        audit.several(request, [c["title"] for c in changed])
        return {"comics": len(changed)}

    @app.delete("/api/panels/files/{key}", status_code=204, dependencies=admins)
    def forget(key: str):
        files.forget(key)
