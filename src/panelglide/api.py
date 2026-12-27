"""The API for scripts and other services, as API.md and openapi.json describe it. What is there stays: add to it, never change it."""
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Generic, Literal, TypeVar
from urllib.parse import urlencode

from fastapi import Depends, HTTPException, Query, Request, Response
from fastapi.exception_handlers import http_exception_handler
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, model_validator
from starlette.exceptions import HTTPException as AnyHTTPException

from .catalog import Catalog, may_download

V1 = "/api/v1"
PROBLEM = "application/problem+json"
T = TypeVar("T")


class Me(BaseModel):
    name: str
    download: bool = Field(description="Whether this user may download files")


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

    @model_validator(mode="after")
    def says_something(self):
        if self.page is None and not self.finished:
            raise ValueError("Give a page, or finished: true. To mark it as unread, use DELETE")
        return self


class Comic(BaseModel):
    """A comic or a book."""
    id: str = Field(description="Stays the same when the file is renamed or moved")
    kind: Literal["comic", "book"]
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


def _time(seconds):
    return None if seconds is None else datetime.fromtimestamp(int(seconds), timezone.utc)


def _progress(c):
    if c["page"] is None:
        return None
    return Progress(page=c["page"], panel=c["panel"], share=c["share"], finished=bool(c["finished"]), finished_at=_time(c["finished"]), updated_at=_time(c["updated"]))


def _shown(c, kind=Comic, **more):
    same = {k: c[k] for k in ("id", "kind", "title", "authors", "genres", "year", "library", "pages", "direction", "size")}
    return kind(**same, tags=c["labels"], series=c["series"] or None, number=c["series_index"], publisher=c["publisher"] or None, added_at=_time(c["added"]), progress=_progress(c), **more)


def _links(path, limit, offset, total, **values):
    """To the other parts, as RFC 8288 has it."""
    last = (total - 1) // limit * limit if total else 0
    parts = {"first": 0, "prev": max(0, offset - limit) if offset else None, "next": offset + limit if offset + limit < total else None, "last": last}
    given = {k: v for k, v in values.items() if v}
    return ", ".join(f'<{path}?{urlencode({**given, "limit": limit, "offset": at})}>; rel="{rel}"' for rel, at in parts.items() if at is not None)


def add(app, store, folders, reader, readable, keep_place, cover, page, file):
    """The arguments from `reader` on are what the other addresses for apps use too."""

    @app.exception_handler(AnyHTTPException)
    async def failed(request, error):
        if not owns(request):
            return await http_exception_handler(request, error)
        headers = dict(error.headers or {})
        if error.status_code == 401:
            headers["WWW-Authenticate"] = 'Bearer realm="PanelGlide"'
        if error.status_code == 405:        # the framework only names those of one function
            headers["Allow"] = ", ".join(sorted({m for r in app.routes if r.path_regex.match(request.url.path) for m in r.methods}))
        return problem(error.status_code, error.detail, headers)

    def everything(me=Depends(reader)):
        return Catalog(store, folders, me, books=True)

    def serve(method, path, name, summary, *statuses, **more):
        """An address, with what it can refuse beside a missing key."""
        said = {401: "The key is missing, or does not work", 403: "This user may not download", 404: "There is none, or this user may not see it", 422: "A value is not right, or the file cannot be read"}
        responses = {status: {"model": Problem, "description": said[status]} for status in (401, *statuses)} | more.pop("responses", {})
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

    @serve("GET", "/me", "getMe", "Whose key this is")
    def me(me=Depends(reader)) -> Me:
        return Me(name=me["name"], download=may_download(me))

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
               sort: Literal["title", "added"] = Query("title", description="`added` has the newest first"),
               limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), found=Depends(everything)) -> Comics:
        if library is not None:
            library_of(library, found)
        ids = found.search(q, library, kind, sort)
        if offset or limit < len(ids):
            response.headers["Link"] = _links(f"{V1}/comics", limit, offset, len(ids), q=q, library=library, kind=kind, sort=sort if sort != "title" else None)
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
            if body.page >= (one_of(comic, found)["pages"] or 100_000):
                raise HTTPException(422, "It has no such page")
            keep_place(store, folders, me, comic, body.page, body.panel, share=body.share)
        if body.finished:
            store.set_finished(me["id"], comic["id"], True)
        if at := _progress(one_of(comic, found)):
            return at
        raise HTTPException(404, "This user has not started it")        # deleted a moment ago

    @serve("DELETE", "/comics/{comic_id}/progress", "deleteProgress", "Mark it as unread", 404, 422, status_code=204)
    def delete_progress(comic=Depends(readable), me=Depends(reader)) -> None:
        store.set_finished(me["id"], comic["id"], False)

    def sent(kind, what):
        return {200: {"description": what, "content": {kind: {"schema": {"type": "string", "format": "binary"}}}}}

    serve("GET", "/comics/{comic_id}/cover", "getCover", "The cover. The nearest size to `width` is sent", 404, 422, responses=sent("image/jpeg", "A JPEG"), response_class=Response)(cover)
    serve("GET", "/comics/{comic_id}/pages/{number}", "getPage", "A page of a comic, from 0. Does not change the progress", 404, 422,
          responses=sent("image/jpeg", "A JPEG"), response_class=Response)(page)
    serve("GET", "/comics/{comic_id}/file", "getFile", "The file as it is in the library", 403, 404, 422,
          responses=sent("application/octet-stream", "A CBZ, CBR or EPUB. Its name is in Content-Disposition"), response_class=Response)(file)
    app.head(V1 + "/comics/{comic_id}/file", include_in_schema=False)(file)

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
