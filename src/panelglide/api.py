"""The API for scripts and other services, as API.md and openapi.json describe it. What is there stays: add to it, never change it."""
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Generic, Literal, TypeVar
from urllib.parse import quote, urlencode

from fastapi import Depends, HTTPException, Query, Request, Response
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BaseModel, Field, create_model, model_validator
from starlette.exceptions import HTTPException as AnyHTTPException

from . import __version__, browse, manage, own
from .accounts import runs
from .catalog import Catalog, may_download
from .own import moment
from .shelves import cover_version, put_aside

V1 = "/api/v1"
PROBLEM = "application/problem+json"
IGNORED = "PanelGlide-Ignored"      # the header that names what an address does not know
VERSION = "v"       # may be on every address, so that a new picture gets one of its own. It does nothing here
T = TypeVar("T")


class Me(BaseModel):
    name: str
    download: bool = Field(description="Whether this user may download files")
    share: bool = Field(description="Whether this user may share collections")
    admin: bool = Field(description="Whether this is an admin key, which can manage the library")
    server: str = Field(description="The version of PanelGlide")


class Library(BaseModel):
    id: str
    name: str
    comics: int = Field(description="How many this user sees")
    books: int = Field(description="How many this user sees")


class Progress(BaseModel):
    """Where this user is in a comic or book."""
    page: int = Field(description="In a comic the page, in a book the part. From 0")
    panel: int = Field(description="In a comic the panel of the page, in a book the paragraph of the part. From 0")
    share: float | None = Field(description="How far in the whole book, from 0 to 1. Null in a comic")
    finished: bool
    finished_at: datetime | None
    updated_at: datetime


class NewProgress(BaseModel):
    """Needs a `page`, or `finished`."""
    page: int | None = Field(None, ge=0, description="In a comic the page, in a book the part. From 0")
    panel: int = Field(0, ge=0, le=10_000, description="In a comic the panel of the page, in a book the paragraph of the part. From 0")
    share: float | None = Field(None, ge=0, le=1, description="How far in the whole book. Worked out if left out")
    finished: bool = False
    at: AwareDatetime | None = Field(None, description="When the reader was there, if that is a while ago. It does not replace what is newer")

    sent_at: AwareDatetime | None = Field(None, description="What the clock of the device says as this is sent. With it, `at` is right even if that clock is not")

    @model_validator(mode="after")
    def says_something(self):
        if self.page is None and not self.finished:
            raise ValueError("Give a page, or finished: true. To mark it as unread, use DELETE")
        return self


class Comic(BaseModel):
    """A comic or a book."""
    id: str = Field(description="Stays the same when the file is renamed or moved")
    kind: Literal["comic", "book"]
    magazine: bool = Field(description="A comic by its kind, but shown in whole pages: its panels are never looked for")
    title: str
    series: str | None
    number: float | None = Field(description="In the series. Not always whole")
    authors: list[str]
    genres: list[str]
    tags: list[str] = Field(description="Of its file or Calibre. Not those that the admin gave it in PanelGlide")
    publisher: str | None
    year: int | None
    library: str = Field(description="The id of its library")
    pages: int = Field(description="Pages of a comic, or parts of a book. 0 when the file cannot be read")
    direction: Literal["ltr", "rtl"]
    size: int = Field(description="Of the file, in bytes")
    added_at: datetime
    version: str = Field(description="Changes with the file, and so with its pages")
    cover_version: str = Field(description="Changes with the cover")
    stars: int | None = Field(description="This user's own rating, from 1 to 5")
    hidden: bool = Field(description="Whether this user left it out of Continue reading")
    panels: bool = Field(description="Whether its panels are up to date. While they are found again, those from before may still be there. False for a book or a magazine")
    progress: Progress | None


class ComicDetails(Comic):
    description: str | None


class Items(BaseModel, Generic[T]):
    items: list[T]
    total: int


class Libraries(Items[Library]):
    pass


class Comics(Items[Comic]):
    total: int = Field(description="How many there are in all parts")
    limit: int
    offset: int


class Problem(BaseModel):
    """RFC 9457."""
    type: str = "about:blank"
    title: str
    status: int
    detail: str = Field(description="A sentence for people")
    field: str | None = Field(None, description="Which value is not right")


def owns(request):
    return request.url.path.startswith(V1 + "/")


def problem(status, detail, headers=None, field=None):
    found = Problem(title=HTTPStatus(status).phrase, status=status, detail=detail, field=field)
    return JSONResponse(found.model_dump(exclude_none=True), status, headers, PROBLEM)


def _ago(body):
    """How many seconds ago the reader was there, as the store has it."""
    return 0 if body.at is None else min(1e9, max(0, ((body.sent_at or datetime.now(timezone.utc)) - body.at).total_seconds()))


def _progress(c):
    if c["page"] is None:
        return None
    return Progress(page=c["page"], panel=c["panel"], share=c["share"], finished=bool(c["finished"]), finished_at=moment(c["finished"]), updated_at=moment(c["updated"]))


def _shown(c, kind=Comic, **more):
    same = {k: c[k] for k in ("id", "kind", "title", "authors", "genres", "year", "library", "pages", "direction", "size")}
    return kind(**same, magazine=bool(c["magazine"]), tags=c["labels"], series=c["series"] or None, number=c["series_index"], publisher=c["publisher"] or None, added_at=moment(c["added"]),
                version=c["fingerprint"], cover_version=cover_version(c) + (f"-{c['own_cover']}" if c["own_cover"] else ""), stars=c["own_stars"], hidden=put_aside(c), panels=c["kind"] == "comic" and not c["magazine"] and c["state"] == "done", progress=_progress(c), **more)


def _links(path, limit, offset, total, **values):
    """To the other parts, as RFC 8288 has it."""
    last = (total - 1) // limit * limit if total else 0
    parts = {"first": 0, "prev": max(0, offset - limit) if offset else None, "next": offset + limit if offset + limit < total else None, "last": last}
    given = {k: v for k, v in values.items() if v}
    return ", ".join(f'<{path}?{urlencode({**given, "limit": limit, "offset": at})}>; rel="{rel}"' for rel, at in parts.items() if at is not None)


def _takes(needs):
    """The names that an address knows after the `?`, also those of what it depends on."""
    return list(dict.fromkeys([*(p.alias for p in needs.query_params), *(name for one in needs.dependencies for name in _takes(one))]))


def add(app, shared, reader, readable, keep_place, cover, page, file):
    """The arguments from `reader` on are what the other addresses for apps use too."""
    store, folders = shared.store, shared.folders

    @app.exception_handler(AnyHTTPException)
    async def failed(request, error):
        if not owns(request):
            return await http_exception_handler(request, error)
        headers = dict(error.headers or {})
        if error.status_code == 401:
            headers["WWW-Authenticate"] = 'Bearer realm="PanelGlide"'
        if error.status_code == 405:        # the framework only names those of one function
            allowed = {m for r in app.routes if r.path_regex.match(request.url.path) for m in r.methods}
            headers["Allow"] = ", ".join(sorted(allowed | ({"HEAD"} if "GET" in allowed else set())))     # it answers HEAD by itself
        return problem(error.status_code, error.detail, headers)

    def everything(me=Depends(reader)):
        return Catalog(store, folders, me, books=True)

    def known(request: Request, response: Response, me=Depends(reader)):
        """A wrong name in the address, such as `search` for `q`, would give all titles as if they were found. With an admin key, whose next step
        can be to change them, it is refused. Other apps may always have sent something more, so they go on as before, and a header says it."""
        route = request.scope["route"]
        takes = names.get(route.operation_id) or names.setdefault(route.operation_id, _takes(route.dependant))
        if not (extra := [name for name in dict.fromkeys(request.query_params) if name not in takes and name != VERSION]):
            return
        if me["key_admin"]:
            raise RequestValidationError([{"type": "extra_forbidden", "loc": ("query", extra[0][:100]), "input": None,
                                           "msg": f"This address does not know this. It takes: {', '.join(takes)}" if takes else "This address takes nothing after a ?"}])
        response.headers[IGNORED] = ", ".join(quote(name[:100]) for name in extra[:10])

    names = {}

    def serve(method, path, name, summary, *statuses, says=None, **more):
        """An address, with what it can refuse beside a missing key. `says` is why, where that is something else than usual."""
        said = {401: "The key is missing, or does not work", 403: "This user may not download", 404: "There is none, or this user may not see it", 422: "A value is not right, or the file cannot be read"} | (says or {})
        responses = {status: {"model": Problem, "description": said[status]} for status in (401, *statuses, 422)} | more.pop("responses", {})
        if more.get("openapi_extra", {}).get("security") != []:      # signing in has no key yet
            more["dependencies"] = [Depends(known)]
        return app.api_route(V1 + path, methods=[method], operation_id=name, summary=summary, responses=responses, **more)

    def library_of(library, found):
        if one := next((one for one in found.libraries() if one["id"] == library), None):
            counts = found.counts()
            return Library(id=one["id"], name=one["name"], comics=counts.get((library, "comic"), 0), books=counts.get((library, "book"), 0))
        raise HTTPException(404, "No such library")

    def one_of(comic, found):
        for c in found.details([comic["id"]]):
            return c
        raise HTTPException(404, "No such comic")       # hidden a moment ago

    def whole(comic, found, page):
        if page >= (one_of(comic, found)["pages"] or 100_000):
            raise HTTPException(422, "It has no such page")

    @serve("GET", "/me", "getMe", "Whose key this is")
    def me(me=Depends(reader)) -> Me:
        return Me(name=me["name"], download=may_download(me), share=runs(me) or bool(me["share"]), admin=bool(me["key_admin"]), server=__version__)

    @serve("GET", "/libraries", "listLibraries", "The libraries in which this user sees something")
    def libraries(found=Depends(everything)) -> Libraries:
        items = [library_of(one["id"], found) for one in found.libraries()]
        return Libraries(items=items, total=len(items))

    @serve("GET", "/libraries/{library_id}", "getLibrary", "One library", 404, 422)
    def library(library_id: str, found=Depends(everything)) -> Library:
        return library_of(library_id, found)

    @serve("GET", "/comics", "listComics", "Comics and books, in parts", 404, 422, responses={200: {"headers": {"Link": {
        "description": "The first, prev, next and last part, when there are several", "schema": {"type": "string"}}}}})
    def comics(response: Response, q: str = Query("", max_length=500, description="Words that are all in the title, series or authors"),
               library: str | None = Query(None, description="The id of a library"), kind: Literal["comic", "book"] | None = None,
               magazine: bool | None = Query(None, description="Only magazines, or only what is none"),
               series: str | None = Query(None, max_length=500, description="The key of a series. Needs its library, and is in the order of the series"),
               author: str | None = Query(None, max_length=500, description="The name of an author"),
               id: list[str] | None = Query(None, max_length=200, description="Only these, which can be given many times. They all come at once, whatever the limit"),
               sort: Literal["title", "added"] = Query("title", description="`added` has the newest first"),
               limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), found=Depends(everything)) -> Comics:
        if library is not None:
            library_of(library, found)
        if series is not None and library is None:
            raise HTTPException(422, "Give the library too, as a series is one of a library")
        ids = found.search(q, library, kind, sort, magazine)
        for some in ([] if id is None else [id]), ([] if author is None else [found.by(library, author)]):
            for only in map(set, some):
                ids = [i for i in ids if i in only]
        if series is not None:
            there = set(ids)
            ids = [i for i in found.volumes(library, series)[1] if i in there]
        if id is not None:      # no links, which would have all of them in a header
            limit, offset = 200, 0
        elif offset or limit < len(ids):
            response.headers["Link"] = _links(f"{V1}/comics", limit, offset, len(ids), q=q, library=library, kind=kind, magazine=None if magazine is None else str(magazine).lower(), series=series, author=author, sort=sort if sort != "title" else None)
        return Comics(items=[_shown(c) for c in found.details(ids[offset:offset + limit])], total=len(ids), limit=limit, offset=offset)

    @serve("GET", "/comics/{comic_id}", "getComic", "One comic or book, with its description", 404, 422)
    def comic(comic=Depends(readable), found=Depends(everything)) -> ComicDetails:
        c = one_of(comic, found)
        return _shown(c, ComicDetails, description=c["description"] or None)

    @serve("GET", "/comics/{comic_id}/progress", "getProgress", "Where this user is. 404 when not started", 404, 422)
    def progress(comic=Depends(readable), found=Depends(everything)) -> Progress:
        if at := _progress(one_of(comic, found)):
            return at
        raise HTTPException(404, "This user has not started it")

    @serve("PUT", "/comics/{comic_id}/progress", "putProgress", "Set where this user is, or that it is finished", 404, 422)
    def put_progress(body: NewProgress, comic=Depends(readable), me=Depends(reader), found=Depends(everything)) -> Progress:
        if body.page is not None:
            whole(comic, found, body.page)
            keep_place(store, folders, me, comic, body.page, body.panel, _ago(body), body.share)
        if body.finished:
            store.set_finished(me["id"], comic["id"], True, _ago(body))
        if at := _progress(one_of(comic, found)):
            return at
        raise HTTPException(404, "This user has not started it")        # deleted since, or a moment ago

    @serve("DELETE", "/comics/{comic_id}/progress", "deleteProgress", "Mark it as unread", 404, 422, status_code=204)
    def delete_progress(comic=Depends(readable), me=Depends(reader)) -> None:
        store.set_finished(me["id"], comic["id"], False)

    def parts(kind, name=None):
        return create_model(name or f"{kind.__name__}s", __base__=Items[kind], limit=(int, ...), offset=(int, ...))

    def paged(response, path, items, limit, offset, **values):
        """One part of a list that is all here."""
        if offset or limit < len(items):
            response.headers["Link"] = _links(V1 + path, limit, offset, len(items), **values)
        return {"items": items[offset:offset + limit], "total": len(items), "limit": limit, "offset": offset}

    own.add(store, serve, reader, readable, everything, whole, paged, parts)
    browse.add(serve, shared, reader, readable, everything, library_of, Comic, _shown, paged, parts)
    manage.add(serve, shared, reader, paged, parts)

    def sent(kind, what):
        return {200: {"description": what, "content": {kind: {"schema": {"type": "string", "format": "binary"}}}}}

    serve("GET", "/comics/{comic_id}/cover", "getCover", "The cover. The nearest size to `width` is sent", 404, 422, responses=sent("image/jpeg", "A JPEG"), response_class=Response)(cover)
    serve("GET", "/comics/{comic_id}/pages/{number}", "getPage", "A page of a comic, from 0. Does not change the progress", 404, 422,
          responses=sent("image/jpeg", "A JPEG"), response_class=Response)(page)
    serve("GET", "/comics/{comic_id}/file", "getFile", "The file as it is in the library", 403, 404, 422,
          responses=sent("application/octet-stream", "A CBZ, CBR or EPUB. Its name is in Content-Disposition"), response_class=Response)(file)
    app.head(V1 + "/comics/{comic_id}/file", include_in_schema=False, dependencies=[Depends(known)])(file)

    written = {}

    @app.get(V1 + "/openapi.json", include_in_schema=False)
    def openapi(request: Request):
        """Needs no key, as it is the same for everyone."""
        if not written:
            written.update(described(app))
        return JSONResponse(written)


def described(app):
    """OpenAPI, for these addresses only."""
    found = get_openapi(title="PanelGlide", version="1", description="Comics and books of one PanelGlide server, as one user sees them. "
                        "Make a key in Settings, Account, Other apps. See API.md in the repository.",
                        routes=[r for r in app.routes if r.path.startswith(V1 + "/")], servers=[{"url": "/", "description": "Your server"}])
    for operations in found["paths"].values():
        for operation in operations.values():
            for status, response in operation["responses"].items():
                if status >= "4":
                    response["content"] = {PROBLEM: response["content"].pop("application/json")}
    found["components"]["securitySchemes"] = {"key": {"type": "http", "scheme": "bearer", "description": "The key"},
                                              "basic": {"type": "http", "scheme": "basic", "description": "Any name, and the key as the password"}}
    found["security"] = [{"key": []}, {"basic": []}]
    return found
