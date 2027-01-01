"""Columns in magazines: the optional model and its download, and where columns are looked for. For the admin, but one magazine for whoever may fix panels."""
from fastapi import Depends, HTTPException

from ..bodies import Running
from ..layout import Cannot


def add(app, parts):
    store, layout, wanted, admins, fixers = parts.store, parts.layout, parts.wanted, parts.admins, parts.fixers

    def needed():
        if not layout.ready():
            raise HTTPException(409, "The model for magazines is not there. Download it first")
        store.set("guide", {**(store.get("guide") or {}), "warning": None})     # it was about the time before

    @app.get("/api/columns/model", dependencies=admins)
    def model():
        return layout.state()

    @app.post("/api/columns/model", status_code=204, dependencies=admins)
    def download_model():
        try:
            layout.start()
        except Cannot as e:
            raise HTTPException(409, str(e)) from e

    @app.delete("/api/columns/model", status_code=204, dependencies=admins)
    def remove_model():
        """Or stops its download. The columns that were found stay."""
        if layout.state()["state"] == "downloading":
            layout.stop()
            return
        try:
            layout.remove()
        except Cannot as e:
            raise HTTPException(409, str(e)) from e
        store.set_guided(False)

    @app.put("/api/libraries/{library_id}/guided", status_code=204, dependencies=admins)
    def find_columns(library_id: str, body: Running):
        """Start or pause looking for columns in the magazines of this library."""
        if not any(one["id"] == library_id for one in store.libraries()):
            raise HTTPException(404, "No such library")
        if body.running:
            needed()
        store.set_guided(body.running, library_id)

    @app.post("/api/comics/{comic_id}/guided", status_code=204, dependencies=fixers)
    def find_again(comic=Depends(wanted)):
        """The columns of this magazine, also where that is off for its library."""
        if not comic["magazine"]:
            raise HTTPException(409, "Only a magazine has columns")
        needed()
        store.ask_columns(comic["id"])
