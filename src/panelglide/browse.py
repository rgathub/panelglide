"""The part of the API with which an app of its own shows a library: panels, the text of books, series, authors, Home, and what changed since the last time."""
import contextlib
from datetime import date
from typing import Annotated, Literal

from fastapi import Depends, HTTPException, Path, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import audit, chapters
from .archive import ArchiveError, why
from .bodies import Login, Name, Panel
from .busy import BOOKS
from .guard import WRONG
from .shelves import alike, filled, home, outline

# What the API calls the shelves of Home. New ones can come, and none of these goes
SHELVES = {"Continue reading": "continue_reading", "Continue series": "continue_series", "New in series": "new_in_series",
           "Recently added": "recently_added", "Discover": "discover", "Read again": "read_again"}


class SignIn(Login):
    app: Name = Field(description="What the key is called in Settings, such as the name of the app and the device")


class SignedIn(BaseModel):
    key: str = Field(description="For all other requests. It is not shown again")


class PagePanels(BaseModel):
    number: int = Field(description="Of the page, from 0")
    width: int | None
    height: int | None
    mode: Literal["panels", "full"] = Field(description="`full` for a page that is shown whole")
    panels: list[Panel] = Field(description="In reading order, as fractions of the page")
    corrected: bool = Field(description="Whether someone corrected this page")


class ComicPanels(BaseModel):
    version: str = Field(description="Of the file they are from")
    direction: Literal["ltr", "rtl"]
    items: list[PagePanels]
    total: int


class Entry(BaseModel):
    title: str
    part: int = Field(description="From 0")
    anchor: str = Field(description="Where in the part: the element with the id `b-` and this. Empty for its start")
    depth: int = Field(description="0 for a chapter, 1 for one in it, and so on")


class Contents(BaseModel):
    """Of a book."""
    version: str
    items: list[Entry]
    total: int
    sizes: list[int] = Field(description="How long each part is, to tell how far one is")


class Part(BaseModel):
    version: str
    html: str = Field(description="Without scripts and styles. Each paragraph has its number in `data-p`, which is the `panel` of a place in a book")


class Series(BaseModel):
    library: str = Field(description="The id of its library")
    key: str = Field(description="For `GET /comics`, with the library")
    name: str
    comics: int
    cover_of: str = Field(description="The id of its first title, whose cover it can have")


class Author(BaseModel):
    name: str
    comics: int
    photo: str | None = Field(description="Changes with the photo. Null when there is none")


class AboutAuthor(Author):
    text: str
    years: str
    source: str = Field(description="Where the text is from. Empty when someone wrote it")
    link: str
    credit: dict | None = Field(description="Of the photo, as its license asks to show")


class Changes(BaseModel):
    changed: list[str] = Field(description="The ids of titles that are new to this user, or of which anything is different")
    deleted: list[str] = Field(description="The ids of titles that are gone, or that this user may not see any more")
    next: str = Field(description="Send it as `since` the next time")


def page_of(number, p):
    return PagePanels(number=number, width=p["width"], height=p["height"], mode=p["mode"], corrected=bool(p.get("corrected")),
                      panels=[Panel.model_construct(**{k: b[k] for k in "xywh"}) for b in p["panels"]] if p["mode"] == "panels" else [])


def add(serve, shared, reader, readable, everything, library_of, comic_model, shown, paged, parts):
    store, folders, people = shared.store, shared.folders, shared.people
    limited, skipped = Query(50, ge=1, le=200), Query(0, ge=0)

    def one_library(library: str | None = Query(None, description="The id of a library"), found=Depends(everything)):
        return library and library_of(library, found).id

    # --- signing in ---

    @serve("POST", "/sign-in", "signIn", "Get a key for an app, with a name and password", 403, 409, 422, 429, status_code=201, openapi_extra={"security": []},
           says={401: "The name or password is not right", 403: "This user has to choose a password in the web app first", 409: "This user has too many keys", 429: "Too many attempts"})
    def sign_in(body: SignIn, request: Request, response: Response) -> SignedIn:
        found = store.user_named(body.name)
        shared.check_password(request, found["name"] if found else alike(body.name), body.password, found["password"] if found and not found["disabled"] else None, WRONG)
        if found["must_change"]:
            raise HTTPException(403, "Sign in to PanelGlide in a browser first, and choose a password")
        if not (made := store.add_key(found["id"], body.app, None, found["password"])):
            raise HTTPException(409, "You have too many keys. Remove one first, in PanelGlide: Settings, Account")
        audit.note(request, found["name"])
        response.headers["Cache-Control"] = "no-store"
        return SignedIn(key=made["key"])

    @serve("DELETE", "/me/key", "signOut", "End the key that this is sent with", status_code=204)
    def sign_out(request: Request, me=Depends(reader)) -> None:
        audit.note(request, store.end_key(me["id"], me["key_id"]))

    # --- comics and books ---

    @serve("GET", "/comics/{comic_id}/panels", "getPanels", "The panels of all pages", 404, 409, 422, says={409: "They have not been found yet"})
    def panels(comic=Depends(readable)) -> ComicPanels:
        if comic["kind"] != "comic" or comic["magazine"]:
            raise HTTPException(422, "Only comics have panels")
        if (found := store.ready_pages(comic["id"])) is None:
            store.bump(comic["id"])     # someone waits for it, as when it is opened in the web app
            raise HTTPException(409, "The panels of this comic have not been found yet")
        return ComicPanels(version=comic["fingerprint"], direction=comic["direction"], items=[page_of(i, p) for i, p in enumerate(found)], total=len(found))

    def book(comic=Depends(readable)):
        if comic["kind"] != "book":
            raise HTTPException(422, "Only books have text")
        return comic

    @contextlib.contextmanager
    def reading(comic):
        try:
            yield folders.path(comic)
        except IndexError:
            raise HTTPException(404, "There is no such part in this book") from None
        except (ArchiveError, OSError) as e:
            raise HTTPException(422, f"Cannot read this book: {why(e, folders.path(comic))}") from e

    @serve("GET", "/comics/{comic_id}/contents", "getContents", "The table of contents of a book", 404, 422)
    @BOOKS.work
    def contents(comic=Depends(book)) -> Contents:
        with reading(comic) as path:
            found = chapters.contents(path, store.made_contents(comic))
        items = [Entry(title=e["title"], part=e["chapter"], anchor=e["to"], depth=e["depth"]) for e in found["contents"]]
        return Contents(version=comic["fingerprint"], items=items, total=len(items), sizes=found["sizes"])

    @serve("GET", "/comics/{comic_id}/parts/{number}", "getPart", "The text of one part of a book, as HTML", 404, 422)
    @BOOKS.work
    def part(number: Annotated[int, Path(ge=0, le=100_000)], comic=Depends(book)) -> Part:
        with reading(comic) as path:
            return Part(version=comic["fingerprint"], html=chapters.chapter(path, number, f"/api/v1/comics/{comic['id']}/pictures?v={comic['fingerprint'][:8]}&name="))

    @serve("GET", "/comics/{comic_id}/pictures", "getPicture", "A picture in a book, at the address that its text has", 404, 422, response_class=Response,
           responses={200: {"description": "A picture", "content": {"image/*": {"schema": {"type": "string", "format": "binary"}}}}})
    @BOOKS.work
    def book_picture(name: str = Query(max_length=1000), comic=Depends(book)):
        with reading(comic) as path:
            data, kind = chapters.picture(path, name)
        return Response(data, media_type=kind, headers={"Cache-Control": "private, max-age=2592000"})

    # --- lists ---

    @serve("GET", "/series", "listSeries", "Series, in parts", 404, 422)
    def series(response: Response, library=Depends(one_library), limit: int = limited, offset: int = skipped, found=Depends(everything)) -> parts(Series, "SeriesList"):
        return paged(response, "/series", [Series(**s) for s in found.groups(library)], limit, offset, library=library)

    @serve("GET", "/authors", "listAuthors", "Authors, in parts", 404, 422)
    def authors(response: Response, library=Depends(one_library), limit: int = limited, offset: int = skipped, found=Depends(everything), me=Depends(reader)) -> parts(Author):
        photos = people.photos(me)
        return paged(response, "/authors", [Author(name=name, comics=n, photo=photos.get(name)) for name, n in found.authors(library)], limit, offset, library=library)

    def known(name: Annotated[str, Query(max_length=500, description="As in the list")], me=Depends(reader), found=Depends(everything)):
        if not (ids := found.by(None, name)):
            raise HTTPException(404, "There is no such author")
        return name, len(ids), people.sure(me, name)

    @serve("GET", "/author", "getAuthor", "What is known about one author", 404, 422)
    def author(one=Depends(known)) -> AboutAuthor:
        name, comics, sure = one
        about = people.one(name) if sure else {"text": "", "years": "", "source": "", "link": "", "credit": None, "photo": ""}
        return AboutAuthor(name=name, comics=comics, photo=about["photo"] or None, **{k: about[k] for k in ("text", "years", "source", "link", "credit")})

    @serve("GET", "/author/photo", "getAuthorPhoto", "The photo of an author", 404, 422, response_class=Response,
           responses={200: {"description": "A JPEG", "content": {"image/jpeg": {"schema": {"type": "string", "format": "binary"}}}}})
    def photo(one=Depends(known)):
        if not one[2] or not (file := people.photo(one[0])):
            raise HTTPException(404, "There is no photo")
        return FileResponse(file, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=2592000"})

    class Shelf(BaseModel):
        id: str = Field(description=", ".join(f"`{name}`" for name in SHELVES.values()) + ". Leave out one that you do not know")
        items: list[comic_model]

    class Home(BaseModel):
        items: list[Shelf] = Field(description="Only shelves with something on them")
        total: int

    @serve("GET", "/home", "getHome", "The shelves of Home", 404, 422)
    def shelves(library=Depends(one_library), me=Depends(reader), found=Depends(everything)) -> Home:
        chosen = home(outline(store.outline(me, library)), date.today())
        there = {c["id"]: c for c in found.details(list({c["id"]: None for _, some in chosen for c in some}))}
        full = filled(chosen, [{**c, "place": c["page"] is not None} for c in there.values()])
        items = [Shelf(id=SHELVES[name], items=[shown(there[c["id"]]) for c in some]) for name, some in full if some]
        return Home(items=items, total=len(items))

    # --- what changed ---

    @serve("GET", "/changes", "getChanges", "What is different since the last time", 410, 422, says={410: "`since` is too old, or of another key. Load everything again"})
    def changes(since: str | None = Query(None, max_length=100, description="The `next` of the last answer. Without it, `changed` has all titles"), me=Depends(reader), found=Depends(everything)) -> Changes:
        before = None if since is None else store.sync_marks(me["key_id"], since)
        if since is not None and before is None:
            raise HTTPException(410, "This is too old, or of another key. Load everything again")
        now = found.marks()
        if before == now:
            return Changes(changed=[], deleted=[], next=since)
        following = store.keep_marks(me["key_id"], now, since)
        if before is None:
            return Changes(changed=list(now), deleted=[], next=following)     # to load by id: in a list, one can slip past while others go
        return Changes(changed=[i for i, mark in now.items() if before.get(i) != mark], deleted=[i for i in before if i not in now], next=following)
