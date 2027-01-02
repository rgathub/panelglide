"""What titles are sorted by: tags, age ratings, stars, genres, other names, saved filters and collections."""
from typing import Literal

from fastapi import Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from .. import audit, lists
from ..accounts import runs
from ..answers import attached, received, saved
from ..bodies import ChangedFilter, Collection, Genre, GenreName, Imported, Named, NewCollection, NewName, OldName, Rating, SavedFilter, Stars, Tagging


def name_genre(store, genre, name):
    if "," in name:
        raise HTTPException(422, "A genre cannot have a comma")
    try:
        if not store.name_genre(genre, name):
            raise HTTPException(404, "No comic has this genre any more")
    except ValueError:
        raise HTTPException(409, f"{name} was changed to another genre. Undo that first") from None


def undo_genre(store, scanner, genre):
    if not store.undo_genre(genre):
        raise HTTPException(404, "This genre is not changed any more")
    scanner.start()     # brings back what the files say


def change_name(store, people, kind, body):
    if (kind == "series") != bool(body.library) or body.library and body.library not in {one["id"] for one in store.libraries()}:
        raise HTTPException(404, "A series is one of a library")
    try:
        changed = store.change_name(kind, body.name, body.now, body.library)
    except ValueError as e:
        raise HTTPException(409, f"{e} was changed to another name. Undo that first") from None
    if not changed:
        raise HTTPException(404, "No title has this name any more")
    if kind == "authors":
        people.copy(*changed)


def undo_name(store, scanner, kind, body):
    if not store.undo_name(kind, body.name, body.library):
        raise HTTPException(404, "This name is not changed any more")
    scanner.start()     # brings back what the files say


def add(app, parts):
    store, scanner, people, user, wanted, private = parts.store, parts.scanner, parts.people, parts.user, parts.wanted, parts.private
    admins = parts.admins

    @app.get("/api/filters")
    def saved_filters(me=Depends(user)):
        """This user's own, of the libraries they have."""
        mine = {one["id"] for one in store.libraries(me)}
        return [f for f in store.filters(me["id"]) if f["library"] in mine]

    def kept(call):
        try:
            key = call()
        except ValueError as e:
            raise HTTPException(409, str(e)) from e
        if not key:
            raise HTTPException(404, "There is no such filter")
        return key

    @app.post("/api/filters")
    def save_filter(body: SavedFilter, me=Depends(user)):
        if body.library not in {one["id"] for one in store.libraries(me)}:
            raise HTTPException(404, "No such library")
        return {"id": kept(lambda: store.save_filter(me["id"], **body.model_dump()))}

    @app.put("/api/filters/{filter_id}", status_code=204)
    def change_filter(filter_id: str, body: ChangedFilter, me=Depends(user)):
        kept(lambda: store.save_filter(me["id"], filter_id, **body.model_dump()))

    @app.delete("/api/filters/{filter_id}", status_code=204)
    def delete_filter(filter_id: str, me=Depends(user)):
        if not store.delete_filter(me["id"], filter_id):
            raise HTTPException(404, "There is no such filter")

    def tag(tag_id: str):
        if not any(t["id"] == tag_id for t in store.tags()):
            raise HTTPException(404, "No such tag")
        return tag_id

    @app.get("/api/tags", dependencies=admins)
    def tags():
        return store.tags()

    @app.post("/api/tags", dependencies=admins)
    def add_tag(body: Named):
        return {"id": saved(store.save_tag(body.name), "tag")}

    @app.put("/api/tags/{tag_id}", status_code=204, dependencies=admins)
    def rename_tag(body: Named, key=Depends(tag)):
        saved(store.save_tag(body.name, key), "tag")

    @app.delete("/api/tags/{tag_id}", status_code=204, dependencies=admins)
    def delete_tag(key=Depends(tag)):
        store.delete_tag(key)

    @app.put("/api/tags/{tag_id}/comics", status_code=204, dependencies=admins)
    def tag_comics(body: Tagging, key=Depends(tag)):
        store.tag(key, body.comics, body.tagged)

    @app.put("/api/ages", status_code=204, dependencies=admins)
    def rate(body: Rating, request: Request):
        audit.several(request, store.rate(body.comics, body.age))

    @app.put("/api/stars", status_code=204)
    def give_stars(body: Stars, me=Depends(user)):
        store.give_stars(me, body.comics, body.stars)

    @app.get("/api/genres", dependencies=admins)
    def genres():
        return store.genres()

    @app.put("/api/genres", status_code=204, dependencies=admins)
    def another_genre(body: GenreName):
        name_genre(store, body.genre, body.name)

    @app.post("/api/genres/undo", status_code=204, dependencies=admins)
    def genre_as_it_was(body: Genre):
        undo_genre(store, scanner, body.genre)

    @app.get("/api/names/{kind}", dependencies=admins)
    def names(kind: Literal["authors", "series", "publishers"]):
        return store.names(kind)

    @app.put("/api/names/{kind}", status_code=204, dependencies=admins)
    def another_name(kind: Literal["authors", "series", "publishers"], body: NewName):
        """Another name in all titles, also in those that are added later. The files stay as they are."""
        change_name(store, people, kind, body)

    @app.post("/api/names/{kind}/undo", status_code=204, dependencies=admins)
    def name_as_it_was(kind: Literal["authors", "series", "publishers"], body: OldName):
        undo_name(store, scanner, kind, body)

    def collection(collection_id: str, me=Depends(user)):
        if not store.has_collection(me, collection_id):
            raise HTTPException(404, "No such collection")
        return collection_id

    def collected(call):
        try:
            return call()
        except ValueError as e:
            raise HTTPException(409, str(e)) from e

    def had(library, me):
        """This library, if the user has it. None stays none."""
        if library is not None and library not in {one["id"] for one in store.libraries(me)}:
            raise HTTPException(404, "No such library")
        return library

    @app.get("/api/collections")
    def collections(me=Depends(user)):
        """This user's own, then those that others share."""
        return store.collections(me, others=True)

    @app.post("/api/collections/read")
    async def read_list(request: Request, library: str | None = None, me=Depends(user)):
        """What is in this .cbl file, and which titles that is. Nothing is saved."""
        data = await received(request, lists.MAX_FILE, "This file is larger than 5 MB")
        me = await run_in_threadpool(parts.still, request, user)       # it can have taken long to arrive

        def found():
            had(library, me)
            name, entries = lists.read(data)
            with store.db() as db:
                titles = lists.Titles(db, me, library)
            return {"name": name, "entries": [{**e, "state": state, "comics": ids} for e in entries for state, ids in [titles.find(e)]]}
        try:
            return await run_in_threadpool(found)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e

    @app.post("/api/collections/import")
    def import_list(body: Imported, me=Depends(user)):
        key = collected(lambda: store.import_collection(me, body.name, [e.model_dump() for e in body.entries], had(body.library, me)))
        if key is False:
            raise HTTPException(404, "One of these comics is not available any more, so nothing was saved")
        return {"id": saved(key, "collection")}

    @app.get("/api/collections/{collection_id}/file")
    def export_list(collection_id: str, me=Depends(user)):
        """As a .cbl file for other apps. Of one that is shared, what this user sees of it."""
        if not (one := next((c for c in store.collections(me, others=True) if c["id"] == collection_id), None)):
            raise HTTPException(404, "No such collection")
        return attached(lists.export(store, me, one), f"{one['name']}.cbl", "application/xml")

    @app.delete("/api/collections/{collection_id}/gaps/{gap}", status_code=204, dependencies=private)
    def remove_gap(gap: int, key=Depends(collection)):
        store.remove_gap(key, gap)

    @app.post("/api/collections")
    def add_collection(body: NewCollection, me=Depends(user)):
        return {"id": saved(collected(lambda: store.name_collection(me["id"], body.name, library=had(body.library, me))), "collection")}

    @app.put("/api/collections/{collection_id}", status_code=204)
    def change_collection(body: Collection, key=Depends(collection), me=Depends(user)):
        if body.shared and not runs(me) and not me["share"]:
            raise HTTPException(403, "You cannot share collections. Ask the admin")
        if body.name is not None:
            saved(store.name_collection(me["id"], body.name, key), "collection")
        if body.comics is not None:
            store.order_collection(key, body.comics, me)
        if body.shared is not None:
            store.share_collection(key, body.shared)

    @app.delete("/api/collections/{collection_id}", status_code=204, dependencies=private)
    def delete_collection(key=Depends(collection)):
        store.delete_collection(key)

    @app.put("/api/collections/{collection_id}/comics/{comic_id}", status_code=204, dependencies=private)
    def collect(key=Depends(collection), comic=Depends(wanted)):
        collected(lambda: store.collect(key, comic["id"], True))

    @app.delete("/api/collections/{collection_id}/comics/{comic_id}", status_code=204, dependencies=private)
    def uncollect(key=Depends(collection), comic=Depends(wanted)):
        store.collect(key, comic["id"], False)
