"""Details from the internet: Match, looking up many titles, and authors."""
from functools import partial
from typing import Annotated

from fastapi import Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from .. import audit, fetch
from ..answers import matched, received
from ..archive import ArchiveError
from ..bodies import AboutAuthor, Acceptance, Comics, LookUp, Switch
from ..busy import FETCHING, Busy
from ..match import NAMES as PROVIDERS
from ..pages import picture
from ..people import EMPTY


def add(app, parts):
    store, people, providers, lookup, user, editor = parts.store, parts.people, parts.providers, parts.lookup, parts.user, parts.editor
    wanted, private, admins, editors, still = parts.wanted, parts.private, parts.admins, parts.editors, parts.still

    @app.get("/api/match/providers", dependencies=editors)
    def match_providers():
        return providers.list(store)

    @app.put("/api/match/providers/{provider}", status_code=204, dependencies=admins)
    def switch_provider(provider: str, body: Switch):
        if provider not in PROVIDERS:
            raise HTTPException(404, "There is no such provider")
        if body.on and (needs := providers.needs(provider)):
            raise HTTPException(409, f"{PROVIDERS[provider]} needs {' and '.join(needs)} in the container's settings")
        store.set(f"match_{provider}", body.on)

    @app.get("/api/comics/{comic_id}/match", dependencies=editors)
    def match_comic(provider: str, q: str = Query("", max_length=500), series: str = Query("", max_length=500),
                    number: str = Query("", max_length=20), isbn: str = Query("", max_length=20), comic=Depends(wanted)):
        return matched(lambda: providers.ask(providers.search, store, provider, q, series, number, isbn))

    @app.get("/api/comics/{comic_id}/match/{provider}/{key}", dependencies=editors)
    def match_one(provider: str, key: str, comic=Depends(wanted)):
        return matched(lambda: providers.ask(providers.one, store, provider, key))

    @app.get("/api/match/search", dependencies=editors)
    def match_new(provider: str, q: str = Query("", max_length=500), series: str = Query("", max_length=500), number: str = Query("", max_length=20)):
        """For a comic that is not uploaded yet."""
        return matched(lambda: providers.ask(providers.search, store, provider, q, series, number))

    @app.get("/api/match/results/{provider}/{key}", dependencies=editors)
    def match_new_one(provider: str, key: str):
        return matched(lambda: providers.ask(providers.one, store, provider, key))

    @app.get("/api/lookup")
    def lookup_status(me=Depends(editor)):
        return lookup.status(me)

    @app.post("/api/lookup")
    def look_up(body: LookUp, me=Depends(editor)):
        """Look up what these titles lack, in the background."""
        if bool(body.comics) == bool(body.library):
            raise HTTPException(422, "Say which comics, or which library")
        if body.library and body.library not in {one["id"] for one in store.libraries(me)}:
            raise HTTPException(404, "No such library")
        added = matched(lambda: lookup.add(me, body.comics, body.fields, body.again, body.library))
        if added is None:
            raise HTTPException(404, "One of these comics is not available any more")
        return {"added": added}

    @app.delete("/api/lookup", status_code=204)
    def stop_lookup(me=Depends(editor)):
        lookup.stop(me)

    @app.get("/api/lookup/suggestions")
    def suggestions(me=Depends(editor)):
        return {"titles": lookup.suggestions(me)}

    @app.post("/api/lookup/accept")
    def accept(body: Acceptance, request: Request, me=Depends(editor)):
        """Save what was found. `no_cover`: the titles whose picture did not come."""
        saved = []
        covers = matched(lambda: lookup.accept(me, [t.model_dump() for t in body.titles], body.sure, saved, partial(still, request)))
        if covers is None:
            raise HTTPException(404, "One of these suggestions is not there any more, so nothing was saved")
        audit.note(request, store.comic(saved[0])["title"] if saved else None, len(saved))
        failed = []
        for comic_id, address, source in covers:
            try:
                with FETCHING.turn():
                    data = fetch.picture(address)
                data = picture(data)
                wanted(comic_id, still(request))        # many take long, in which they can lose the right to it
                store.set_own_cover(comic_id, data, source)
            except (fetch.FetchError, ArchiveError, Busy, HTTPException):
                failed.append(comic_id)
        return {"no_cover": failed}

    @app.post("/api/lookup/refuse", status_code=204)
    def refuse(body: Comics, me=Depends(editor)):
        if not lookup.refuse(me, body.comics):
            raise HTTPException(404, "One of these suggestions is not there any more")

    def known(name: Annotated[str, Query(max_length=500)], me=Depends(user)):
        """An author, for whoever sees one of the titles."""
        if not people.seen(me, name):
            raise HTTPException(404, "There is no such author")
        return name

    def sure(name=Depends(known), me=Depends(user)):
        if not people.sure(me, name):
            raise HTTPException(403, "Only the admin can do this")
        return name

    @app.get("/api/authors")
    def photos_of_authors(me=Depends(user)):
        return people.photos(me)

    @app.get("/api/authors/lookup", dependencies=admins)
    def looking_up():
        return people.status()

    @app.put("/api/authors/lookup", status_code=204, dependencies=admins)
    def switch_lookup(body: Switch):
        people.turn(body.on)

    @app.post("/api/authors/lookup", status_code=204, dependencies=admins)
    def look_up_all():
        matched(people.start)

    @app.delete("/api/authors/lookup", status_code=204, dependencies=admins)
    def stop_looking_up():
        people.stop()

    @app.get("/api/author")
    def about_author(name=Depends(known), me=Depends(user)):
        return {**(people.one(name) if people.sure(me, name) else EMPTY), "lookup": people.on}

    @app.get("/api/author/photo", dependencies=private)
    def photo_of_author(name=Depends(known), me=Depends(user)):
        if not people.sure(me, name) or not (file := people.photo(name)):
            raise HTTPException(404, "There is no photo")
        return FileResponse(file, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=2592000"})

    @app.get("/api/author/search", dependencies=editors)
    def look_up_author(name=Depends(sure), q: str = Query("", max_length=200), me=Depends(user)):
        return matched(lambda: people.search(me, name, q.strip()))

    @app.put("/api/author", status_code=204, dependencies=editors)
    def write_author(body: AboutAuthor, request: Request, name=Depends(sure)):
        def again():
            me = still(request)
            sure(known(name, me), me)
        words, found = ((who.provider, who.id) if who else None for who in (body.words, body.found))
        matched(lambda: people.save(name, body.text.strip(), body.years.strip(), words, found, body.photo, again))

    @app.put("/api/author/photo", status_code=204, dependencies=editors)
    async def own_photo(request: Request, name=Depends(sure)):
        data = await received(request, 20 * 1024 ** 2, "This picture is larger than 20 MB")
        try:
            data = await run_in_threadpool(picture, data)
        except ArchiveError as e:
            raise HTTPException(422, str(e)) from e
        me = await run_in_threadpool(still, request)       # the picture can have taken long to arrive
        await run_in_threadpool(lambda: sure(known(name, me), me))
        await run_in_threadpool(people.set_photo, name, data)
