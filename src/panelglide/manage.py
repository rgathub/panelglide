"""The part of the API with which an admin key manages the library: scans, uploads, details, panels, cleaning up, and what users may do.

It leaves some things to the admin in the web app: emptying the trash, removing a library, admins, passwords, keys, and deleting users."""
import hashlib
import json
from datetime import datetime
from typing import Annotated, Literal

from fastapi import Depends, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import AfterValidator, BaseModel, Field, model_validator

from . import audit, exchange, fetch
from .accounts import runs
from .answers import attached, matched, received, saved, streamed
from .archive import ArchiveError
from .bodies import (
    CREATORS,
    Description,
    Details,
    Direction,
    Doomed,
    GenreNow,
    Isbn,
    Kind,
    Language,
    LeftOutFile,
    Link,
    Name,
    Names,
    NewLibrary,
    NewName,
    NewUpload,
    Number,
    OldName,
    Page,
    PanelImport,
    Panels,
    Password,
    Person,
    Publisher,
    Sent,
    SeriesName,
    Source,
    Title,
    UserName,
    Year,
    _whole,
)
from .browse import PagePanels, page_of
from .busy import FETCHING
from .checkup import bare, checkup, keep, keep_apart
from .finders import LEAST, MOST
from .match import NAMES as PROVIDERS
from .own import moment
from .pages import picture
from .routes.details import correct, named, pages_of
from .routes.labels import change_name, name_genre, undo_genre, undo_name
from .routes.libraries import finder_that_sure, gone, new_library, turn_into
from .shelves import entries
from .uploads import MAX_PIECE

STATES = {"queued": "waiting", "processing": "working", "done": "done", "failed": "failed"}
KINDS = Literal["authors", "series", "publishers"]
MANY = 10_000
Id = Annotated[str, Field(max_length=100), AfterValidator(_whole)]
# What the API calls the fields of `Details`
CALLED = {"number": "series_index", "tags": "labels"}
DETAILS = Literal["title", "series", "number", "authors", "genres", "tags", "publisher", "year", "language", "isbn", "description", "characters", "teams", "arcs", "roles"]
# What the API calls the rights of a user
RIGHTS = {"fix_panels": "fix", "edit_details": "edit", "see_progress": "watch"}


class Folder(BaseModel):
    name: str


class Folders(BaseModel):
    items: list[Folder]
    total: int
    writable: bool = Field(description="Whether the app can make a new folder")


class AddedLibrary(BaseModel):
    name: Name
    folder: str = Field(max_length=1000, description="One of `GET /folders`, or a new one")
    new: bool = Field(False, description="Make the folder first")


class ChangedLibrary(BaseModel, extra="forbid"):
    """What is left out stays."""
    name: Name | None = None
    find_panels: bool | None = Field(None, description="Whether the panels of its comics are looked for")
    sureness: int | None = Field(None, ge=min(LEAST.values()), le=MOST, description="How sure the panel finder must be of a page to split it into panels, in percent. "
                                 "The state has the least and the most. It counts at once, without a scan")


class LibraryState(BaseModel):
    id: str
    name: str
    folder: str
    find_panels: bool
    sureness: int = Field(description="How sure the panel finder must be of a page to split it into panels, in percent. Other pages are shown whole")
    scanning: bool = Field(description="A scan goes on, or waits for another")
    error: str | None = Field(description="Why the last scan failed")
    comics: int
    books: int
    panels: dict[str, int] = Field(description="How many comics are `waiting`, `working`, `done` and `failed`")
    missing: int = Field(description="Titles whose file is gone")
    unreadable: int = Field(description="Files that could not be read, or were left out for another reason")


class State(BaseModel):
    libraries: list[LibraryState]
    scanning: bool
    working_on: str | None = Field(description="The id of the comic whose panels are looked for now")
    pages_per_minute: float | None
    problem: str | None = Field(description="Why the panels are not looked for")
    finder: Literal["own", "pair"] = Field(description="The panel finder that the admin chose: PanelGlide's own model, or Inkwell and Koharu")
    least_sureness: int = Field(description="The lowest `sureness` that this panel finder can have in a library")
    most_sureness: int


class Role(BaseModel):
    name: str       # as long as the file has it
    role: str


class NewRole(BaseModel):
    name: Person
    role: Literal[CREATORS]


class NewDetails(BaseModel, extra="forbid"):
    """Only what is sent changes. The files stay as they are."""
    title: Title = ""
    series: SeriesName = ""
    number: Annotated[float | None, Number] = None
    authors: Names = []
    genres: Names = []
    tags: Names = Field([], description="Those of the file or Calibre. The ones that decide who sees it are the access tags")
    publisher: Publisher = ""
    year: Year = None
    language: Language = Field("", description="A code, such as en")
    isbn: Isbn = ""
    description: Description = ""
    characters: Names = []
    teams: Names = []
    arcs: Names = Field([], description="Story arcs")
    roles: list[NewRole] = Field([], max_length=MANY, description="What the authors did. Only those of names that are among the authors are kept")
    cover_page: int | None = Field(None, description="The page of a comic to use as its cover, from 0. Needs the `version`")
    version: str = Field("", max_length=1000, description="Of the comic, as it was when the cover page was chosen")
    reset: list[DETAILS] = Field([], max_length=50, description="Fields to have again as the file says")
    match: Source | None = Field(None, description="The `provider` and `id` of the match that these details are from, to remember it")


class MatchedWith(BaseModel):
    provider: str
    name: str = Field(description="Of the provider")
    id: str = Field(description="Of the match, for `GET /matches/{provider}/{match_id}`")
    at: datetime = Field(description="When its details were saved")


class AllDetails(BaseModel):
    title: str
    series: str
    number: float | None
    authors: list[str]
    genres: list[str]
    tags: list[str]
    publisher: str
    year: int | None
    language: str
    isbn: str
    description: str
    characters: list[str]
    teams: list[str]
    arcs: list[str]
    roles: list[Role]
    corrected: list[str] = Field(description="The fields that differ from the file because someone changed them")
    path: str = Field(description="Of the file, in the folder of its library")
    version: str
    pages: int = Field(description="That can be the cover. 0 for a book")
    cover: Literal["found", "page", "own"] = Field(description="The one that was found, a chosen page, or a picture of one's own")
    age: int | None = Field(description="For what age it is, as set here or as the file says: 0, 10, 13, 17 or 18")
    age_set: bool = Field(description="Whether that was set here")
    access_tags: list[str] = Field(description="The ids of its access tags")
    panels: str | None = Field(description="Whether its panels are `waiting`, `working`, `done` or `failed`. Null for a book or a magazine")
    error: str | None = Field(description="Why the panels could not be found")
    match: MatchedWith | None = Field(description="Where its details were looked up the last time. Null if they were not, or if that is not known")


class Age(BaseModel):
    age: Literal[0, 10, 13, 17, 18]


class Provider(BaseModel):
    id: str
    name: str
    ready: bool = Field(description="Whether it can be asked")
    needs: list[str] = Field(description="The settings of the server that it lacks")


class Providers(BaseModel):
    items: list[Provider]
    total: int


class Match(BaseModel):
    """What a provider knows. Nothing is saved: send what is right to the details."""
    provider: str
    id: str
    title: str
    series: str
    number: float | None
    authors: list[str]
    genres: list[str]
    publisher: str
    year: int | None
    language: str
    isbn: str
    description: str
    characters: list[str]
    teams: list[str]
    arcs: list[str]
    roles: list[Role]
    cover: str | None = Field(description="The address of a picture, which can be sent as the cover")
    full: bool = Field(description="False when there is more to know, from `GET /matches/{provider}/{match_id}`")


class Matches(BaseModel):
    items: list[Match]
    total: int


class AccessTag(BaseModel):
    """A tag that decides which users see a title. Not those of the files."""
    id: str
    name: str
    comics: int
    users: list[str] = Field(description="The names of the users whose access it decides")


class AccessTags(BaseModel):
    items: list[AccessTag]
    total: int


class TagName(BaseModel):
    name: Name


class Renamed(BaseModel):
    name: str
    now: str
    library: str | None = Field(None, description="Of a series")


class Spelled(BaseModel):
    name: str
    library: str | None = Field(description="Of a series")
    comics: int


class NamesInUse(BaseModel):
    items: list[Spelled]
    total: int
    limit: int
    offset: int
    changed: list[Renamed] = Field(description="Names that were changed, and to what")


class Genres(BaseModel):
    items: list[str]
    total: int
    changed: list[Renamed] = Field(description="Genres that were changed, and to what. Nothing for one that is left out")


class ChangedGenre(BaseModel):
    name: str = Field(min_length=1, max_length=1000)
    now: GenreNow = Field(description="At most 100 characters. Empty to leave it out everywhere")


class GenreAgain(BaseModel):
    name: str = Field(min_length=1, max_length=1000)


class NewPanels(Panels):
    version: str = Field(max_length=1000, description="Of the comic whose page this is")


class PanelsFor(BaseModel):
    id: str
    title: str
    pages: int = Field(description="How many of its pages the file has panels for")
    of: int = Field(description="How many pages it has")
    changes: int = Field(description="How many pages would be different after the import")
    corrected: int = Field(description="How many of them somebody corrected on the other instance")
    kept: int = Field(description="How many pages keep the correction that they have here, which is not the one in the file")
    direction: Literal["ltr", "rtl"] | None = Field(description="The direction that it has in the file, if it is another one here. Only taken over if you ask for it")
    chosen: bool = Field(description="If there is a `direction`: whether the one here is not what its own files say, as when somebody chose it, or they cannot be read now")


class PanelEntry(BaseModel):
    entry: int = Field(description="Its number in the file")
    title: str
    series: str
    number: float | None
    state: Literal["ready", "same", "unsure", "missing", "double", "broken"] = Field(description="`ready`: the pages are the same. `same`: nothing would change. "
        "`unsure`: a comic with this name, but other pages, which is only imported if it is confirmed. `missing`: not in the library. `double`: another entry is used for the same comic. `broken`: cannot be used")
    comics: list[PanelsFor]


class PanelPreview(BaseModel):
    id: str = Field(description="Of the file. It is kept for a day")
    entries: list[PanelEntry]


class PanelsImported(BaseModel):
    comics: int = Field(description="How many comics have other panels or another direction now")


class Copy(BaseModel):
    id: str
    title: str
    library: str
    path: str
    size: int
    pages: int


class Missing(BaseModel):
    id: str
    title: str
    library: str
    path: str


class Failed(Missing):
    error: str


class Unreadable(BaseModel):
    library: str
    path: str
    size: int
    reason: str = Field(description="`broken`, or why else it is in no list")


class Spellings(BaseModel):
    kind: KINDS
    library: str | None = Field(description="Of a series")
    names: list[Spelled]


class NamesApart(BaseModel, extra="forbid"):
    kind: KINDS
    library: str | None = Field(None, max_length=100, description="Of a series")
    names: list[Annotated[str, Field(max_length=1000)]] = Field(min_length=2, max_length=100, description="As the check-up has them")


class Checkup(BaseModel):
    """As new as the last scan."""
    duplicates: list[list[Copy]] = Field(description="Titles that are there twice or more, each with its copies")
    missing: list[Missing] = Field(description="Titles whose file is gone")
    unreadable: list[Unreadable] = Field(description="Files that are broken")
    failed: list[Failed] = Field(description="Comics whose panels could not be found")
    spellings: list[Spellings] = Field(description="Names that differ only in capitals, accents, spaces or punctuation")


class Incomplete(BaseModel):
    id: str
    title: str
    library: str
    lacks: list[str]


class SomeComics(BaseModel):
    comics: list[Id] = Field(min_length=1, max_length=1000)


class ToTrash(BaseModel, extra="forbid"):
    comics: list[Id] = Field([], max_length=100)
    files: list[LeftOutFile] = Field([], max_length=100, description="Files that are in no list, by library and path, as in the list of unreadable ones")

    @model_validator(mode="after")
    def something(self):
        if not self.comics and not self.files:
            raise ValueError("Say what to delete, in comics or files")
        return self


class ToTrashNow(ToTrash):
    confirm: str = Field(max_length=100, description="From the preview of the same titles")


class TrashFile(BaseModel):
    name: str
    size: int


class TrashTitle(BaseModel):
    id: str | None
    title: str
    files: list[TrashFile] = Field(description="All that would go")
    problem: str | None = Field(description="Why it cannot be moved to the trash")


class TrashPreview(BaseModel):
    items: list[TrashTitle]
    total: int
    size: int
    confirm: str = Field(description="Send this along to do it. It fits only while the same files would go")


class Moved(BaseModel):
    key: str
    title: str


class Refused(BaseModel):
    title: str
    problem: str


class TrashAnswer(BaseModel):
    moved: list[Moved]
    refused: list[Refused]


class Trashed(BaseModel):
    key: str
    title: str
    library: str
    size: int
    files: list[str]
    deleted_at: datetime
    days_left: int | None = Field(description="Until it is deleted for good. Null when that waits for the admin")
    problem: str | None


class Trash(BaseModel):
    items: list[Trashed]
    total: int
    size: int


class Keys(BaseModel):
    keys: list[Id] = Field(min_length=1, max_length=1000)


class Restored(BaseModel):
    restored: int
    refused: list[Refused]


class Cleared(BaseModel):
    cleared: int


class NewFile(BaseModel):
    library: str = Field(max_length=100)
    name: str = Field(min_length=1, max_length=1000, description="With its ending: .cbz, .cbr or .epub")
    size: int = Field(ge=0, le=2 ** 53)
    title: Title | None = Field(None, description="With it, the file gets a folder of its own by its details")
    series: SeriesName = ""
    number: Annotated[float | None, Number] = None
    authors: Names = []


class Upload(BaseModel):
    id: str
    piece: int = Field(description="The most bytes that one piece can have")


class Piece(BaseModel):
    received: int = Field(description="How much is there now, which is where the next piece begins")


class Uploaded(BaseModel):
    id: str | None = Field(description="Of the new title")
    name: str
    known: bool = Field(description="Whether the same file was there already, so that nothing was added")


class Access(BaseModel, extra="forbid"):
    """What a user may see and do. Only what is sent changes."""
    disabled: bool = Field(False, description="Cannot sign in, and their keys do not work meanwhile")
    fix_panels: bool = False
    edit_details: bool = False
    see_progress: bool = Field(False, description="How scans and the panel finder go")
    upload: bool = False
    download: bool = False
    share: bool = Field(False, description="Their collections, with everyone")
    all_libraries: bool = True
    libraries: list[str] = Field([], max_length=MANY, description="The ids of theirs, when not all")
    tag_access: Literal["all", "only", "except"] = Field("only", description="Whether they see all titles, only those with one of their access tags, or all but those")
    access_tags: list[str] = Field([], max_length=MANY, description="The ids")
    age_limit: Literal[0, 10, 13, 17] | None = Field(None, description="The highest age of what they see. Null for none")
    unrated: bool = Field(False, description="With an age limit, whether they see what has no age")


class NewUser(Access):
    name: UserName = Field(description="Without spaces")
    password: Password = Field(description="To sign in with once. They have to choose another one then")


class User(Access):
    id: str
    name: str
    admin: bool
    comics: int = Field(description="How many titles they see")


class Users(BaseModel):
    items: list[User]
    total: int


def _plain(result):
    return Match(**{k: result[k] for k in ("provider", "id", "title", "series", "authors", "genres", "publisher", "year", "description", "characters", "teams", "arcs", "cover", "full")},
                 number=result["series_index"], language=result["language"] or "", isbn=result["isbn"] or "", roles=[Role(name=n, role=r) for n, r in result["roles"]])


def add(serve, shared, reader, paged, parts):
    store, folders, scanner, finders, uploads, trash, people, providers = shared.store, shared.folders, shared.scanner, shared.scanner.finders, shared.uploads, shared.trash, shared.people, shared.providers
    limited, skipped = Query(50, ge=1, le=200), Query(0, ge=0)

    def manager(me=Depends(reader)):
        if not me["key_admin"]:
            raise HTTPException(403, "This needs an admin key. Make one in PanelGlide: Settings, Account")
        return me

    def wanted(comic_id: str, me=Depends(manager)):
        """Also one whose file is missing."""
        if comic := store.seen(me, comic_id):
            return comic
        raise HTTPException(404, "No such comic")

    def still(request):
        """Checks the key again, as what came with it can have taken long."""
        return manager(reader(request))

    def shelf(library_id: str, me=Depends(manager)):
        if one := next((one for one in store.libraries() if one["id"] == library_id), None):
            return one
        raise HTTPException(404, "No such library")

    def only(library: str | None = Query(None, description="The id of a library"), me=Depends(manager)):
        return library and shelf(library, me)["id"]

    def do(method, path, name, summary, *statuses, says=None, **more):
        """An address for admin keys only."""
        return serve(method, path, name, summary, 403, *statuses, says={403: "This is no admin key"} | (says or {}), tags=["Admin keys"], **more)

    # --- libraries ---

    @do("GET", "/folders", "listFolders", "The folders that could be a library")
    def folders_there(me=Depends(manager)) -> Folders:
        items = [Folder(name=name) for name in folders.available([one["folder"] for one in store.libraries()])]
        return Folders(items=items, total=len(items), writable=folders.writable())

    def states(one=None):
        scan, left, finder = store.get("scan") or {}, store.count_left_out(), finders.chosen(store)
        with store.db() as db:
            counts = {}
            for r in db.execute("SELECT library, state, count(*) FROM comics WHERE kind='comic' AND magazine=0 AND missing=0 GROUP BY library, state"):
                counts.setdefault(r[0], {})[STATES[r[1]]] = r[2]
        return [LibraryState(id=r["id"], name=r["name"], folder=r["folder"], find_panels=bool(r["finding"]), sureness=store.sureness(r["id"], finder), scanning=scanner.waits(r["id"]), error=(scan.get("errors") or {}).get(r["id"]),
                             comics=r["comics"], books=r["books"], panels=dict.fromkeys(STATES.values(), 0) | counts.get(r["id"], {}), missing=r["missing"], unreadable=left.get(r["id"], 0))
                for r in store.libraries() if one in (None, r["id"])]

    @do("GET", "/state", "getState", "How scans and the panel finder go")
    def state(me=Depends(manager)) -> State:
        with store.db() as db:
            now = db.execute("SELECT id FROM comics WHERE state='processing' LIMIT 1").fetchone()
        libraries, finder = states(), finders.chosen(store)
        return State(libraries=libraries, scanning=any(one.scanning for one in libraries), working_on=now and now[0], pages_per_minute=store.get("speed"),
                     problem=(store.get("worker") or {}).get("warning"), finder=finder, least_sureness=LEAST[finder], most_sureness=MOST)

    @do("POST", "/scan", "scanAll", "Look for new, changed and missing files in all libraries", status_code=202)
    def scan_all(me=Depends(manager)) -> None:
        scanner.start()

    @do("POST", "/libraries", "addLibrary", "Add a folder as a library, and scan it", 409, 422, says={409: "There is one with this name, or the folder cannot be used"}, status_code=201)
    def add_library(body: AddedLibrary, me=Depends(manager)) -> LibraryState:
        return states(new_library(store, folders, scanner, NewLibrary(**body.model_dump())))[0]

    @do("PATCH", "/libraries/{library_id}", "changeLibrary", "Rename a library, start or pause finding panels in it, or say how sure the panel finder must be", 404, 409, 422, says={409: "There is one with this name"})
    def change_library(body: ChangedLibrary, one=Depends(shelf)) -> LibraryState:
        finder = body.sureness is not None and finder_that_sure(store, finders, body.sureness)      # first, so that nothing is changed when it cannot be
        if body.name is not None:
            saved(store.name_library(body.name, one["id"]), "library")
        if body.find_panels is not None:
            store.set_finding(body.find_panels, one["id"])
        if finder:
            store.set_sureness(one["id"], finder, body.sureness)
        if found := states(one["id"]):
            return found[0]
        raise HTTPException(404, "No such library")     # removed a moment ago

    @do("POST", "/libraries/{library_id}/scan", "scanLibrary", "Look for new, changed and missing files in one library", 404, 422, status_code=202)
    def scan_library(panels: bool = Query(True, description="Also find the panels of what waits"), one=Depends(shelf)) -> None:
        scanner.start(one["id"], panels)

    # --- uploads ---

    @do("POST", "/uploads", "startUpload", "Begin to upload a comic or book", 422, 429, 503, 507, status_code=201,
        says={403: "This is no admin key, or there is no such library", 422: "This file cannot be uploaded", 429: "Too many uploads at once", 503: "The folder of the library cannot be used now", 507: "The disk is full"})
    def start_upload(body: NewFile, me=Depends(manager)) -> Upload:
        details = None if body.title is None else Sent(title=body.title, series=body.series, series_index=body.number, authors=body.authors)
        new = NewUpload(library=body.library, name=body.name, size=body.size, details=details)
        key = uploads.start(me, new.library, new.name, new.size, details and {"values": details.model_dump(exclude={"guessed"}), "guessed": []})
        return Upload(id=key, piece=MAX_PIECE)

    broken = {404: "There is no such upload any more", 413: "This piece is too large", 422: "The file is larger than it was said to be", 503: "The folder of the library cannot be used now", 507: "The disk is full"}

    @do("PUT", "/uploads/{upload_id}", "sendPiece", "Send the next piece of the file, as it is", 404, 413, 422, 503, 507, says=broken,
        openapi_extra={"requestBody": {"required": True, "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}}}})
    async def send_piece(upload_id: str, request: Request, at: int = Query(ge=0, description="Where in the file it begins"), me=Depends(manager)) -> Piece:
        data = await received(request, MAX_PIECE, "This piece is too large")
        me = await run_in_threadpool(still, request)
        return Piece(received=await run_in_threadpool(uploads.piece, me, upload_id, at, data))

    @do("POST", "/uploads/{upload_id}/finish", "finishUpload", "Check the file, and put it in the library", 404, 409, 422, 503, 507,
        says=broken | {409: "Part of it is still missing", 422: "It does not open as a comic or book"})
    def finish_upload(upload_id: str, request: Request, me=Depends(manager)) -> Uploaded:
        again = (upload_id, me["id"]) in uploads.done       # the answer did not come, so it is asked twice
        done = uploads.finish(me, upload_id)
        audit.note(request, done["name"], 0 if again or done["known"] else 1)
        return Uploaded(id=done["id"], name=done["name"], known=done["known"])

    @do("DELETE", "/uploads/{upload_id}", "cancelUpload", "Throw away what was sent of it", 404, 422, says=broken, status_code=204)
    def cancel_upload(upload_id: str, me=Depends(manager)) -> None:
        uploads.cancel(me, upload_id)

    # --- details ---

    def all_details(key):
        comic, (values, found), matched_with = store.comic(key), store.details(key), store.matched(key)
        with store.db() as db:
            tags = [r[0] for r in db.execute("SELECT tag_id FROM tagged WHERE comic_id=? ORDER BY 1", (key,))]
        back = {ours: theirs for theirs, ours in CALLED.items()}
        values = {back.get(k, k): v for k, v in named(values).items() if k in Details.model_fields}
        return AllDetails(**{**values, "roles": [Role(name=n, role=r) for n, r in values["roles"]]}, corrected=sorted(back.get(k, k) for k in found), path=comic["path"], version=comic["fingerprint"],
                          pages=pages_of(folders, comic), cover="own" if comic["own_cover"] else "page" if comic["cover_page"] is not None else "found",
                          age=comic["age"] if comic["age_set"] is None else comic["age_set"], age_set=comic["age_set"] is not None, access_tags=tags,
                          panels=STATES[comic["state"]] if comic["kind"] == "comic" and not comic["magazine"] else None, error=None if comic["magazine"] else comic["error"] or None,
                          match=matched_with and MatchedWith(**{**matched_with, "name": PROVIDERS[matched_with["provider"]], "at": moment(matched_with["at"])}))

    @do("GET", "/comics/{comic_id}/details", "getDetails", "All details, as they can be changed", 404, 422)
    def details(comic=Depends(wanted)) -> AllDetails:
        return all_details(comic["id"])

    @do("PATCH", "/comics/{comic_id}/details", "changeDetails", "Correct details. The file stays as it is", 404, 409, 422, says={409: "The file has changed since the cover page was chosen"})
    def change_details(body: NewDetails, comic=Depends(wanted), me=Depends(manager)) -> AllDetails:
        changes = {CALLED.get(k, k): v for k, v in body.model_dump(exclude_unset=True, exclude={"roles", "reset", "match"}).items()}
        if "roles" in body.model_fields_set:
            changes["roles"] = [(r.name, r.role) for r in body.roles]
        correct(store, folders, me, comic, Details(**changes, back=[CALLED.get(k, k) for k in body.reset], matched=body.match))
        return all_details(comic["id"])

    @do("PUT", "/comics/{comic_id}/cover", "putCover", "Use this picture as the cover: a JPEG, PNG or WebP", 404, 413, 422, status_code=204, says={413: "It is larger than 20 MB", 422: "It is no picture that can be read"},
        openapi_extra={"requestBody": {"required": True, "content": {"image/*": {"schema": {"type": "string", "format": "binary"}}}}})
    async def put_cover(request: Request, comic_id: str, comic=Depends(wanted)) -> None:
        data = await received(request, 20 * 1024 ** 2, "This picture is larger than 20 MB")
        try:
            data = await run_in_threadpool(picture, data)
        except ArchiveError as e:
            raise HTTPException(422, str(e)) from e
        await run_in_threadpool(lambda: store.set_own_cover(wanted(comic_id, still(request))["id"], data))

    @do("POST", "/comics/{comic_id}/cover", "fetchCover", "Use a picture from the internet as the cover, such as that of a match", 404, 422, status_code=204, says={422: "It could not be fetched"})
    def fetch_cover(body: Link, request: Request, comic=Depends(wanted)) -> None:
        try:
            with FETCHING.turn():
                data = fetch.picture(body.url)
            store.set_own_cover(wanted(comic["id"], still(request))["id"], data)
        except fetch.FetchError as e:
            raise HTTPException(422, str(e)) from e

    @do("DELETE", "/comics/{comic_id}/cover", "deleteCover", "Use the cover that was found again", 404, 422, status_code=204)
    def delete_cover(comic=Depends(wanted), me=Depends(manager)) -> None:
        store.edit(me, [comic["id"]], lambda i, now: {"cover_page": None})
        store.set_own_cover(comic["id"])

    @do("GET", "/providers", "listProviders", "Where details can be looked up. The admin turns them on in Settings")
    def match_providers(me=Depends(manager)) -> Providers:
        items = [Provider(id=p["id"], name=p["name"], ready=p["ready"] and p["on"], needs=p["needs"]) for p in providers.list(store)]
        return Providers(items=items, total=len(items))

    asked = {409: "This provider is turned off, or lacks a key", 429: "This provider asks to wait", 502: "This provider did not answer as it should"}

    @do("GET", "/matches", "findMatches", "Look details up on the internet. At most 10 are found", 409, 422, 429, 502, says=asked)
    def matches(provider: str = Query(max_length=50, description="The id of a provider"), q: str = Query("", max_length=500, description="The title"), series: str = Query("", max_length=500),
                number: str = Query("", max_length=20), isbn: str = Query("", max_length=20), me=Depends(manager)) -> Matches:
        items = [_plain(r) for r in matched(lambda: providers.ask(providers.search, store, provider, q, series, number, isbn))]
        return Matches(items=items, total=len(items))

    @do("GET", "/matches/{provider}/{match_id}", "getMatch", "All that is known about one match", 409, 422, 429, 502, says=asked)
    def match(provider: str, match_id: str, me=Depends(manager)) -> Match:
        return _plain(matched(lambda: providers.ask(providers.one, store, provider, match_id)))

    @do("PUT", "/comics/{comic_id}/kind", "putKind", "Say that an EPUB is a comic or a book, or that a CBZ or CBR is a comic or a magazine", 404, 409, 422, status_code=204,
        says={409: "This file cannot be that, or it cannot be read"})
    def put_kind(body: Kind, comic=Depends(wanted)) -> None:
        turn_into(store, folders, comic, body.kind)

    # --- ages, access tags, genres and names ---

    @do("PUT", "/comics/{comic_id}/age", "putAge", "Say for what age it is", 404, 422, status_code=204)
    def put_age(body: Age, comic=Depends(wanted)) -> None:
        store.rate([comic["id"]], body.age)

    @do("DELETE", "/comics/{comic_id}/age", "deleteAge", "Use the age that the file says", 404, 422, status_code=204)
    def delete_age(comic=Depends(wanted)) -> None:
        store.rate([comic["id"]], None)

    def tag(tag_id: str, me=Depends(manager)):
        if not any(t["id"] == tag_id for t in store.tags()):
            raise HTTPException(404, "No such tag")
        return tag_id

    def one_tag(key):
        if one := next((t for t in store.tags() if t["id"] == key), None):
            return AccessTag(**one)
        raise HTTPException(404, "No such tag")

    same = {409: "There is one with this name"}

    @do("GET", "/access-tags", "listAccessTags", "The tags that decide which users see a title")
    def tags(me=Depends(manager)) -> AccessTags:
        items = [AccessTag(**t) for t in store.tags()]
        return AccessTags(items=items, total=len(items))

    @do("POST", "/access-tags", "addAccessTag", "Make an access tag", 409, 422, says=same, status_code=201)
    def add_tag(body: TagName, me=Depends(manager)) -> AccessTag:
        return one_tag(saved(store.save_tag(body.name), "tag"))

    @do("PATCH", "/access-tags/{tag_id}", "changeAccessTag", "Rename an access tag", 404, 409, 422, says=same)
    def rename_tag(body: TagName, key=Depends(tag)) -> AccessTag:
        return one_tag(saved(store.save_tag(body.name, key), "tag"))

    @do("PUT", "/access-tags/{tag_id}/comics/{comic_id}", "tagComic", "Give a title this access tag", 404, 422, status_code=204)
    def tag_comic(key=Depends(tag), comic=Depends(wanted)) -> None:
        store.tag(key, [comic["id"]], True)

    @do("DELETE", "/access-tags/{tag_id}/comics/{comic_id}", "untagComic", "Take this access tag from a title", 404, 422, status_code=204)
    def untag_comic(key=Depends(tag), comic=Depends(wanted)) -> None:
        store.tag(key, [comic["id"]], False)

    @do("GET", "/genres", "listGenres", "The genres and tags of the files")
    def genres(me=Depends(manager)) -> Genres:
        found = store.genres()
        return Genres(items=found["genres"], total=len(found["genres"]), changed=[Renamed(name=g["genre"], now=g["name"]) for g in found["changed"]])

    another = {404: "No title has this name", 409: "That name was changed itself. Undo that first"}

    @do("POST", "/genres/rename", "renameGenre", "Give a genre another name in all titles, or leave it out", 404, 409, 422, says=another, status_code=204)
    def rename_genre(body: ChangedGenre, me=Depends(manager)) -> None:
        name_genre(store, body.name, body.now)

    @do("POST", "/genres/undo", "undoGenre", "Have a genre as the files say again. This starts a scan", 404, 422, says={404: "It was not changed"}, status_code=204)
    def genre_again(body: GenreAgain, me=Depends(manager)) -> None:
        undo_genre(store, scanner, body.name)

    @do("GET", "/names/{kind}", "listNames", "The names of all authors, series or publishers", 422)
    def names(kind: KINDS, limit: int = limited, offset: int = skipped, me=Depends(manager)) -> NamesInUse:
        found = store.names(kind)
        items = [Spelled(name=n["name"], library=n["library"] or None, comics=n["comics"]) for n in found["names"][offset:offset + limit]]
        return NamesInUse(items=items, total=len(found["names"]), limit=limit, offset=offset, changed=[Renamed(name=c["name"], now=c["now"], library=c["library"] or None) for c in found["changed"]])

    @do("POST", "/names/{kind}/rename", "renameName", "Give an author, series or publisher another name in all titles", 404, 409, 422, says=another, status_code=204)
    def rename(kind: KINDS, body: NewName, me=Depends(manager)) -> None:
        change_name(store, people, kind, body)

    @do("POST", "/names/{kind}/undo", "undoName", "Have a name as the files say again. This starts a scan", 404, 422, says={404: "It was not changed"}, status_code=204)
    def name_again(kind: KINDS, body: OldName, me=Depends(manager)) -> None:
        undo_name(store, scanner, kind, body)

    # --- panels ---

    def comic_only(comic=Depends(wanted)):
        if comic["kind"] != "comic":
            raise HTTPException(422, "Only comics have panels")
        return comic

    def with_panels(comic=Depends(comic_only)):
        if comic["magazine"]:
            raise HTTPException(422, "A magazine has no panels. Make it a comic first")
        return comic

    def ready(comic):
        """The same as in the web app: nothing to correct while they are looked for."""
        if comic["state"] != "done" or (found := store.pages(comic["id"])) is None:
            raise HTTPException(409, "The panels of this comic have not been found yet")
        return found

    wait = {409: "The panels have not been found yet, or the file has changed"}

    def fixed(comic, number, version, fix):
        found = ready(comic)
        if version != comic["fingerprint"]:
            raise HTTPException(409, "The file of this comic has changed. Ask for its panels again")
        if number >= len(found):
            raise HTTPException(404, "No such page")
        store.correct(comic["id"], number, fix)
        found = store.pages(comic["id"]) or []
        if number >= len(found):
            raise HTTPException(409, "The file of this comic has changed. Ask for its panels again")
        return page_of(number, found[number])

    @do("PUT", "/comics/{comic_id}/panels/{page}", "putPanels", "Correct the panels of a page, in reading order", 404, 409, 422, says=wait)
    def put_panels(body: NewPanels, page: Page, comic=Depends(with_panels)) -> PagePanels:
        return fixed(comic, page, body.version, body.model_dump(exclude={"version"}))

    @do("DELETE", "/comics/{comic_id}/panels/{page}", "deletePanels", "Have the panels of a page as they were found again", 404, 409, 422, says=wait)
    def delete_panels(page: Page, version: str = Query(max_length=1000, description="Of the comic whose page this is"), comic=Depends(with_panels)) -> PagePanels:
        return fixed(comic, page, version, None)

    @do("POST", "/comics/{comic_id}/panels/find", "findPanels", "Find the panels again, before those of other comics", 404, 409, 422, says={409: "Its file is missing"}, status_code=202)
    def find_panels(comic=Depends(with_panels)) -> None:
        if comic["missing"]:
            raise HTTPException(409, "The comic's file is missing from the library")
        store.ask(comic["id"])

    def download(kind, about):
        return {200: {"content": {kind: {"schema": {"type": "string", "format": "binary"}}}, "description": about}}

    @do("GET", "/comics/{comic_id}/panels/export", "exportPanels", "The panels as a file for another PanelGlide", 404, 409, 422, says={409: "The panels have not been found yet"},
        responses=download("application/json", "The format is in PANELS.md"), response_class=Response)
    def export_panels(comic=Depends(with_panels)):
        if not (one := exchange.shared(store, folders, comic)):
            raise HTTPException(409, "The panels of this comic have not been found yet")
        return attached(exchange.text(one), f"{comic['title']}.panels.json", "application/json")

    @do("GET", "/libraries/{library_id}/panels/export", "exportLibraryPanels", "The panels of all comics in a library, as a ZIP with a file for each", 404, 422,
        responses=download("application/zip", "The format is in PANELS.md"), response_class=Response)
    def export_library_panels(one=Depends(shelf), me=Depends(manager)):
        return streamed(exchange.library(store, folders, exchange.comics_of(store, me, one["id"])), f"{one['name']}.panels.zip", "application/zip")

    @do("POST", "/panels/imports", "previewPanels", "Send a file with panels, and see which comics it is for. No panels are saved", 413, 422,
        says={413: "This file is too large", 422: "This is not a file with panels"}, status_code=201,
        openapi_extra={"requestBody": {"required": True, "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}}}})
    async def preview_panels(request: Request, comic: str | None = Query(None, max_length=100, description="Only for this comic"), me=Depends(manager)) -> PanelPreview:
        key = await shared.exchange.receive(request.stream())
        try:
            me = await run_in_threadpool(still, request)
            return await run_in_threadpool(shared.exchange.look, me, key, comic)
        except Exception:
            shared.exchange.forget(key)
            raise

    @do("POST", "/panels/imports/{import_id}", "importPanels", "Import the panels of a file that was sent. A correction made here is never replaced", 404, 422,
        says={404: "This file is not here any more"})
    def import_panels(import_id: str, body: PanelImport, request: Request, me=Depends(manager)) -> PanelsImported:
        changed = shared.exchange.save(me, import_id, [(c.entry, c.comic) for c in body.confirmed], body.comic, body.directions)
        audit.several(request, [c["title"] for c in changed])
        return PanelsImported(comics=len(changed))

    @do("DELETE", "/panels/imports/{import_id}", "forgetPanels", "Throw away a file that was sent", 404, 422, says={404: "This file is not here any more"}, status_code=204)
    def forget_panels(import_id: str, me=Depends(manager)) -> None:
        shared.exchange.forget(import_id)

    @do("PUT", "/comics/{comic_id}/direction", "putDirection", "Say in which direction it is read", 404, 422, status_code=204)
    def direction(body: Direction, comic=Depends(comic_only)) -> None:
        store.set_direction(comic["id"], body.direction)

    # --- cleaning up ---

    @do("GET", "/checkup", "getCheckup", "What needs a look: duplicates, missing and broken files, and names that differ a little", 404, 422)
    def look_over(library=Depends(only), me=Depends(manager)) -> Checkup:
        found = checkup(store, me, library)
        return Checkup(duplicates=[[Copy(id=c["id"], title=c["title"], library=c["library"], path=c["path"], size=c["size"], pages=c["page_count"]) for c in group] for group in found["twice"]],
                       missing=found["gone"], failed=found["failed"], unreadable=[Unreadable(**f, reason="broken") for f in found["broken"]],
                       spellings=[Spellings(kind=s["kind"], library=s["library"] or None, names=[Spelled(**n, library=s["library"] or None) for n in s["names"]]) for s in found["spelled"]])

    @do("POST", "/checkup/keep", "keepCopies", "Say that these copies of a title are meant to be there", 422, status_code=204)
    def keep_copies(body: SomeComics, me=Depends(manager)) -> None:
        keep(store, body.comics)

    @do("POST", "/checkup/apart", "keepNamesApart", "Say that these names, which differ only a little, are meant to differ", 404, 422, says={404: "No such library"}, status_code=204)
    def names_apart(body: NamesApart, me=Depends(manager)) -> None:
        if (body.kind == "series") != bool(body.library):
            raise HTTPException(422, "Give the library of a series, and only of a series")
        if len(set(body.names)) < 2 or len(set(map(bare, body.names))) > 1:
            raise HTTPException(422, "Give two or more names that differ only in capitals, accents, spaces or punctuation")
        keep_apart(store, body.kind, shelf(body.library, me)["id"] if body.library else "", body.names)

    @do("GET", "/incomplete", "listIncomplete", "Titles that lack details, in parts", 404, 422)
    def incomplete(response: Response, library=Depends(only), lacks: Literal["author", "publisher", "year", "genre", "description", "cover", "series", "number"] | None = Query(None, description="Only those without this"),
                   limit: int = limited, offset: int = skipped, me=Depends(manager)) -> parts(Incomplete):
        found = [Incomplete(id=e["id"], title=e["title"], library=e["library"], lacks=e["lacks"]) for e in entries([r for r in store.library(me, library) if not r["missing"]])
                 if (lacks in e["lacks"] if lacks else e["lacks"])]
        return paged(response, "/incomplete", found, limit, offset, library=library, lacks=lacks)

    @do("GET", "/unreadable", "listUnreadable", "Files that are in no list, because they are broken or for another reason", 404, 422)
    def unreadable(response: Response, library=Depends(only), limit: int = limited, offset: int = skipped, me=Depends(manager)) -> parts(Unreadable):
        return paged(response, "/unreadable", [Unreadable(**{k: r[k] for k in ("library", "path", "size", "reason")}) for r in store.left_out(library)], limit, offset, library=library)

    @do("POST", "/missing/clear", "clearMissing", "Take titles whose file is gone off the lists", 409, 422, says={409: "The folder of the library is not there now"})
    def clear(body: SomeComics, request: Request, me=Depends(manager)) -> Cleared:
        cleared = store.clear(set(body.comics), gone(folders))
        audit.several(request, cleared)
        return Cleared(cleared=len(cleared))

    def looked(body, me):
        """What would go, and a word that stands for just that."""
        doomed = Doomed(comics=body.comics, left_out=body.files)
        found = trash.look(doomed.comics, me, [f.model_dump() for f in doomed.left_out])
        what = json.dumps([[sorted(set(body.comics)), sorted({(f.library, f.path) for f in body.files})], [[t["id"], t["title"], t["files"], t["problem"]] for t in sorted(found["titles"], key=lambda t: (t["id"] or "", t["title"]))]])
        return doomed, found, hashlib.sha256(what.encode()).hexdigest()[:32]

    @do("POST", "/trash/preview", "previewTrash", "Which files would go to the trash with these titles. Changes nothing", 422)
    def preview(body: ToTrash, me=Depends(manager)) -> TrashPreview:
        _, found, confirm = looked(body, me)
        return TrashPreview(items=found["titles"], total=len(found["titles"]), size=found["size"], confirm=confirm)

    @do("POST", "/trash", "moveToTrash", "Move titles to the trash, after a preview. They can be put back for 30 days", 409, 422, says={409: "Other files would go than in the preview, or there was none"})
    def to_trash(body: ToTrashNow, request: Request, me=Depends(manager)) -> TrashAnswer:
        doomed, _, confirm = looked(body, me)
        if confirm != body.confirm:
            raise HTTPException(409, "This is not what the preview showed. Ask for a new one, and look at it")
        moved, refused = trash.move(doomed.comics, me, [f.model_dump() for f in doomed.left_out])
        audit.note(request, moved[0]["title"] if moved else None, len(moved))
        return TrashAnswer(moved=moved, refused=refused)

    @do("GET", "/trash", "listTrash", "What is in the trash, the newest first")
    def in_trash(me=Depends(manager)) -> Trash:
        found = trash.all()
        return Trash(items=[Trashed(**{k: t[k] for k in ("key", "title", "library", "size", "files", "problem")}, deleted_at=moment(t["deleted"]), days_left=t["left"]) for t in found["titles"]],
                     total=len(found["titles"]), size=found["size"])

    @do("POST", "/trash/restore", "restoreFromTrash", "Put titles back where they were", 409, 422, says={409: "The libraries are being looked through at the moment"})
    def restore(body: Keys, request: Request, me=Depends(manager)) -> Restored:
        found = trash.back(body.keys)
        audit.several(request, found["titles"])
        return Restored(restored=found["back"], refused=found["refused"])

    # --- users ---

    def shown(u):
        return User(**{k: u[k] for k in ("id", "name", "comics", "libraries", "tag_access", "age_limit")}, access_tags=u["tags"], admin=runs(u),
                    **{k: bool(u[RIGHTS.get(k, k)]) for k in ("disabled", "fix_panels", "edit_details", "see_progress", "upload", "download", "share", "all_libraries", "unrated")})

    def person(user_id: str, me=Depends(manager)):
        if found := next((u for u in store.users() if u["id"] == user_id), None):
            return found
        raise HTTPException(404, "No such user")

    def settled(body, without=()):
        """As the store has it."""
        given = {k: v for k, v in body.model_dump(exclude_unset=True).items() if k not in without}
        for name, known, what in (("libraries", store.libraries, "library"), ("access_tags", store.tags, "tag")):
            if set(given.get(name, ())) - {one["id"] for one in known()}:
                raise HTTPException(422, f"No such {what}")
        if "age_limit" in given and given["age_limit"] is None:
            given["age_limit"] = "none"
        if "access_tags" in given:
            given["tags"] = given.pop("access_tags")
        return {RIGHTS.get(k, k): v for k, v in given.items()}

    @do("GET", "/users", "listUsers", "All users, and what they may see and do")
    def users(me=Depends(manager)) -> Users:
        items = [shown(u) for u in store.users()]
        return Users(items=items, total=len(items))

    @do("GET", "/users/{user_id}", "getUser", "One user", 404, 422)
    def user(found=Depends(person)) -> User:
        return shown(found)

    @do("POST", "/users", "addUser", "Add a user. Without more, they see nothing until they get access tags", 409, 422, says=same, status_code=201)
    def add_user(body: NewUser, me=Depends(manager)) -> User:
        return shown(person(saved(store.save_user(**settled(body), change=True), "user"), me))

    @do("PATCH", "/users/{user_id}", "changeUser", "Change what a user may see and do. Not that of an admin", 404, 422, says={403: "This is no admin key, or the user is an admin"})
    def change_user(body: Access, found=Depends(person), me=Depends(manager)) -> User:
        if runs(found):
            raise HTTPException(403, "An admin can only be changed in the web app")
        store.save_user(found["id"], **settled(body))
        return shown(person(found["id"], me))
