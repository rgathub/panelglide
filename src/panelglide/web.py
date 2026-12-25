"""The HTTP API, and the files of the web app."""
import contextlib
import gzip
import hashlib
import json
import re
import secrets
import threading
import time
from collections import Counter
from datetime import date
from functools import partial
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import Depends, FastAPI, HTTPException, Path as PathParameter, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, StreamingResponse
from pydantic import AfterValidator, BaseModel, BeforeValidator, Field, StringConstraints, model_validator

from .access import rule
from .accounts import ADMIN, STANDARD, matches
from .archive import ArchiveError, why
from . import api, apps, carry, chapters, fetch, files, lists, words
from .contents import Finder, look, whereabouts
from .lookup import FIELDS as LOOKED_FOR, TAKEN, Lookup
from .match import NAMES as PROVIDERS, MatchError, NotReady, Providers
from .checkup import checkup, keep, keep_apart
from .codes import isbn, language
from .details import CREATORS, FIELDS, NAMED, with_authors
from .devices import device
from .epub import opened
from .exports import catalog, notes
from .libraries import Folders, NameTooLong
from .like import like
from .pages import PageCache, page_names, picture
from .scan import ignored, reclassify, scan
from .shelves import composed, entries, folded, following, home, series_key, series_name
from .stats import history, in_year, of_title, stats
from .store import USED_SECONDS, Replaced
from .people import LONGEST as LONGEST_TEXT
from .people import People
from .trash import Trash
from .tongues import SIZE as TONGUE_SIZE, Tongues
from .updates import Updates
from .uploads import BESIDE, MAX_PIECE, Problem, Uploads

COOKIE = "panelglide"
RATED = 10          # of the year, the highest
SHOWN = 200         # of the EPUBs that were left out
SCAN_HOURS = 24
UNSAFE = r'[\x00-\x1f\x7f"*/:<>?\\|]'      # in the name of a file
SESSION_SECONDS = 90 * 24 * 3600
ATTEMPTS, ATTEMPTS_IN_ALL, WINDOW = 5, 30, 60      # wrong passwords for one name, for all names, and the seconds
STATIC = Path(__file__).with_name("static")
WHO = "PanelGlide-User"      # the user a request is meant for
WRONG = "Wrong name or password"
FILE_CHANGED = "The file of this comic has changed. Open this page again to choose a cover"
ASSET = re.compile(r"[\w-][\w.-]*")
PUBLIC = ("id", "title", "authors", "series", "series_index", "direction", "state", "missing", "error",
          "page_count", "pages_done", "unsure_pages")

class Measured:
    """Refuses a request that is too large while it comes in, before all of it is in memory."""
    ANYONE, MOST = 64 * 1024, 32 * 1024 ** 2

    def __init__(self, app, signed_in):
        self.app, self.signed_in = app, signed_in

    async def __call__(self, scope, receive, send):
        size, known = 0, False

        async def measured():
            nonlocal size, known
            message = await receive()
            size += len(message.get("body", b""))
            if size > self.ANYONE and not known:
                await run_in_threadpool(self.signed_in, Request(scope))
                known = True
            if size > self.MOST:
                raise HTTPException(413, "This is too much for one request")
            return message

        await self.app(scope, measured if scope["type"] == "http" else receive, send)


class Ended(HTTPException):
    """This device was signed out from another one, so it must not keep comics either."""

    def __init__(self):
        super().__init__(401, "This device was signed out")


Page = Annotated[int, PathParameter(ge=0, le=100_000)]
PanelNumber = Annotated[int, PathParameter(ge=0, le=10_000)]
HighlightId = Annotated[str, PathParameter(pattern="^[0-9a-f]{32}$")]


def listing(request, value):
    """A long list as an answer. The usual way looks at every value first, which takes longer than all the rest."""
    data, headers = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode(), {"Vary": "Accept-Encoding"}
    if len(data) > 10_000 and "gzip" in request.headers.get("Accept-Encoding", ""):
        data, headers = gzip.compress(data, 1), {**headers, "Content-Encoding": "gzip"}
    return Response(data, media_type="application/json", headers=headers)


def _whole(text):
    try:
        text.encode()
    except UnicodeEncodeError:
        raise ValueError("The text has a broken character") from None
    return composed(text)


def _line(what, longest, needed=False):
    """One line of text, without needless spaces."""
    def check(text):
        text = " ".join(_whole(text).split())
        if needed and not text:
            raise ValueError(f"The {what} cannot be empty")
        if len(text) > longest:
            raise ValueError(f"The {what} can have at most {longest} characters")
        return text
    return AfterValidator(check)


def _names(names):
    """Each name once, whatever its capitals."""
    once = {}
    for name in filter(None, names):
        once.setdefault(name.casefold(), name)
    names = list(once.values())
    if len(names) > 100:
        raise ValueError("There can be at most 100")
    return names


def _between(low, high, message):
    def check(number):
        if number is not None and not low <= number <= high:
            raise ValueError(message)
        return number
    return AfterValidator(check)


def _integer(number):
    if number is not None and (type(number) not in (int, float) or number != number // 1):
        raise ValueError("The year must be a whole number")
    return number


def _text(text):
    text = _whole(text).replace("\r\n", "\n").strip()
    if len(text) > 20_000:
        raise ValueError("The description can have at most 20000 characters")
    return text


def _strong(password):
    if len(password) < 8:
        raise ValueError("The password needs at least 8 characters")
    if password == STANDARD:
        raise ValueError("That is the standard password. Choose another one")
    return password


Password = Annotated[str, Field(max_length=1000), AfterValidator(_strong)]


class Login(BaseModel):
    name: str = Field(max_length=1000)
    password: str = Field(max_length=1000)


class OwnPassword(BaseModel):
    old: str = Field("", max_length=1000)
    password: Password


class Running(BaseModel):
    running: bool


class Splitting(BaseModel):
    sure: int = Field(ge=70, le=90)


class Direction(BaseModel):
    direction: Literal["ltr", "rtl"]


class Preferences(BaseModel):
    """Only what was sent changes."""
    whole_page: bool = Field(None)      # shown after the last panel of a page
    near_end: bool = Field(None)        # closing a comic on its last pages finishes it


Opening = Literal["panels", "full", "two", "scroll"]
LookName = Annotated[str, Field(pattern="^[a-z0-9]{1,40}$")]        # of a look in the web app, or the id of one's own
Color = Annotated[str, Field(pattern="^#[0-9a-fA-F]{6}$"), AfterValidator(str.lower)]


class BookSettings(BaseModel, extra="forbid"):
    font: Literal["serif", "sans", "literata", "lora", "atkinson", "dyslexic"] = Field(None)
    align: Literal["start", "justify"] = Field(None)
    lines: Literal["tight", "normal", "loose"] = Field(None)
    margins: Literal["narrow", "normal", "wide"] = Field(None)
    paper: Literal["light", "sepia", "dark"] = Field(None)
    flow: Literal["pages", "scroll"] = Field(None)


class OwnSettings(BaseModel, extra="forbid"):
    """What goes with the account, as `Travels` in the web app. Only what was sent changes."""
    language: Annotated[str, Field(pattern="^([A-Za-z]{2,3}(-[A-Za-z0-9]{2,8}){0,2})?$")] = Field(None)       # of the app, or nothing for that of the browser
    shelves: LookName = Field(None)
    follow: bool = Field(None)
    day: LookName = Field(None)
    night: LookName = Field(None)
    view: Opening = Field(None)
    ask: bool = Field(None)     # whether to start over, after a long time
    strips: Literal["panels", "scroll"] | None = Field(None)
    book: BookSettings = Field(None)


class Look(BaseModel, extra="forbid"):
    """Only colors, never CSS."""
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    background: Color
    text: Color
    accent: Color
    shelf: Color


class SeriesView(BaseModel):
    view: Opening | None


class Place(BaseModel):
    page: int = Field(ge=0, le=100_000)
    panel: int = Field(0, ge=0, le=10_000)
    share: float | None = Field(None, ge=0, le=1)          # of a book: how far in all its text
    upto: int | None = Field(None, ge=0, le=100_000)       # and the last paragraph that began on the screen
    age: float = Field(0, ge=0, le=1e9)     # seconds since the reader was there
    undo: bool = False      # it counted as finished because it was closed near its end, which this takes back


class Finished(BaseModel):
    finished: bool
    age: float = Field(0, ge=0, le=1e9)     # seconds since then


class Hidden(BaseModel):
    hidden: bool


class Reading(BaseModel):
    seconds: float = Field(ge=0, le=600)
    pages: int = Field(ge=0, le=1000)
    day: date | None = None     # when it was read without a connection
    id: str | None = Field(None, pattern="^[0-9a-f]{32}$")     # the same when it is sent again

    @model_validator(mode="after")
    def lately(self):
        if self.day and not -400 <= (self.day - date.today()).days <= 1:
            raise ValueError("this day is too far away")
        return self


class Bookmark(BaseModel):
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""


class Highlight(Bookmark):
    chapter: int = Field(ge=0, le=100_000)
    panel: int = Field(ge=0, le=100_000)
    start: int = Field(ge=0, le=50_000_000)     # letters in the text of the chapter, as the browser counts them
    end: int = Field(ge=1, le=50_000_000)
    text: str = Field(min_length=1, max_length=5000)
    color: Literal["yellow", "green", "blue", "pink"]

    @model_validator(mode="after")
    def forward(self):
        if self.end <= self.start:
            raise ValueError("a highlight ends after it starts")
        return self


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class Collection(BaseModel):
    name: Name | None = None
    shared: bool | None = None
    comics: list[str] | None = Field(None, max_length=100_000)


class Named(BaseModel):
    name: Name


ListText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=lists.LONGEST)]


class ListEntry(BaseModel):
    comic: str | None = Field(None, max_length=100)
    series: ListText = ""
    number: ListText = ""
    volume: ListText = ""
    year: ListText = ""


class Imported(BaseModel):
    name: Name
    entries: list[ListEntry] = Field(max_length=lists.MOST)


class Tagging(BaseModel):
    comics: list[str] = Field(max_length=100_000)
    tagged: bool


class Rating(BaseModel):
    comics: list[str] = Field(max_length=100_000)
    age: Literal[0, 10, 13, 17, 18] | None


class Stars(BaseModel):
    comics: list[str] = Field(max_length=100_000)
    stars: Literal[1, 2, 3, 4, 5] | None


class Comics(BaseModel):
    comics: list[str] = Field(max_length=100_000)


class LeftOutFile(BaseModel):
    library: str = Field(max_length=100)
    path: str = Field(max_length=5000)


class Doomed(BaseModel):
    """What to move to the trash: titles, and EPUBs that are in no list."""
    comics: list[str] = Field([], max_length=100)
    left_out: list[LeftOutFile] = Field([], max_length=100)


class InTrash(BaseModel):
    keys: list[str] = Field(max_length=100_000)


class Genre(BaseModel):
    genre: str = Field(max_length=1000)


class GenreName(Genre):
    name: Annotated[str, _line("name", 100)]        # nothing to leave the genre out


class OldName(BaseModel):
    name: str = Field(max_length=1000)
    library: str = Field("", max_length=100)       # only for a series


class NewName(OldName):
    now: Annotated[str, _line("name", 500, needed=True)]


class Apart(BaseModel):
    kind: Literal["authors", "series", "publishers"]
    library: str = Field("", max_length=100)
    names: list[Annotated[str, Field(max_length=1000)]] = Field(min_length=2, max_length=100)


class LookUp(BaseModel):
    comics: list[Annotated[str, Field(max_length=100)]] = Field([], max_length=100_000)
    library: str = Field("", max_length=100)       # all of it, instead of some comics
    fields: list[Literal[LOOKED_FOR]] = Field(min_length=1, max_length=20)
    again: bool = False     # also those that were looked up before


class Accepted(BaseModel):
    id: str = Field(max_length=100)
    result: int = Field(ge=0, le=100)
    fields: list[Literal[(*TAKEN, "cover")]] = Field(max_length=20)


class Acceptance(BaseModel):
    titles: list[Accepted] = Field([], max_length=1000)
    sure: bool = False      # all sure ones, with the details that are missing


class NewLibrary(Named):
    folder: str = Field(max_length=1000)
    new: bool = False       # make the folder first


class ChangedUser(BaseModel):
    name: Name | None = None
    password: Password | None = None
    disabled: bool | None = None
    fix: bool | None = None
    edit: bool | None = None
    upload: bool | None = None
    download: bool | None = None
    share: bool | None = None
    all_libraries: bool | None = None
    libraries: list[str] | None = Field(None, max_length=10_000)
    tag_access: Literal["all", "only", "except"] | None = None
    tags: list[str] | None = Field(None, max_length=10_000)
    age_limit: Literal["none", 0, 10, 13, 17] | None = None
    unrated: bool | None = None        # comics without a rating too


class NewUser(ChangedUser):
    name: Name
    password: Password


class Panel(BaseModel):
    """Fractions of the page."""
    x: float = Field(ge=0, le=1, allow_inf_nan=False)
    y: float = Field(ge=0, le=1, allow_inf_nan=False)
    w: float = Field(ge=.01, le=1, allow_inf_nan=False)
    h: float = Field(ge=.01, le=1, allow_inf_nan=False)

    @model_validator(mode="after")
    def inside(self):
        if max(self.x + self.w, self.y + self.h) > 1.0001:
            raise ValueError("the panel goes off the page")
        return self


class Panels(BaseModel):
    mode: Literal["panels", "full"]
    panels: list[Panel] = Field([], max_length=100)

    @model_validator(mode="after")
    def fits(self):
        if (self.mode == "panels") != bool(self.panels):
            raise ValueError("a page in panels needs at least one, and a whole page none")
        return self


class SeriesDirection(Direction):
    library: str = Field(max_length=100)
    key: str = Field(max_length=1000)


class Opened(BaseModel):
    """One's own column of Calibre, and whether everyone sees it."""
    name: str = Field(max_length=1000)
    open: bool


class Column(BaseModel):
    name: str = Field(max_length=1000)


class OneFilter(BaseModel):
    kind: str = Field(max_length=20)
    value: str = Field(max_length=1000)


class View(BaseModel):
    """What the library shows, as the web app has it."""
    filters: list[OneFilter] = Field(max_length=30)
    sort: str = Field(max_length=20)
    descending: bool
    grouped: bool


class ChangedFilter(BaseModel):
    name: Name | None = None
    home: bool | None = None
    view: View | None = None


class SavedFilter(ChangedFilter):
    name: Name
    library: str = Field(max_length=100)
    home: bool
    view: View


class SeriesHidden(Hidden):
    library: str = Field(max_length=100)
    key: str = Field(max_length=1000)


Names = Annotated[list[Annotated[str, _line("name", 200)]], Field(max_length=10_000), AfterValidator(_names)]
Number = _between(0, 100_000, "The number must be between 0 and 100000")


def _code(text):
    if text.strip() and not (code := language(text)):
        raise ValueError("The language must be a code of two or three letters, such as en")
    return code if text.strip() else ""


def _isbn(text):
    if text.strip() and not (number := isbn(text)):
        raise ValueError("This is not an ISBN. Check its digits")
    return number if text.strip() else ""


class Shared(BaseModel):
    """Details that can be the same for several comics. Only the fields that were sent count."""
    series: Annotated[str, _line("series", 500)] = ""
    publisher: Annotated[str, _line("publisher", 500)] = ""
    year: Annotated[int | None, BeforeValidator(_integer), _between(1000, 9999, "The year must be between 1000 and 9999")] = None
    language: Annotated[str, Field(max_length=100), AfterValidator(_code)] = ""


class Details(Shared):
    title: Annotated[str, _line("title", 500, needed=True)] = ""
    authors: Names = []
    series_index: Annotated[float | None, Number] = None
    genres: Names = []
    characters: Names = []
    teams: Names = []
    arcs: Names = []
    isbn: Annotated[str, Field(max_length=100), AfterValidator(_isbn)] = ""
    roles: Annotated[list[tuple[Annotated[str, _line("name", 200)], Literal[CREATORS]]], Field(max_length=10_000)] = []
    description: Annotated[str, AfterValidator(_text)] = ""
    cover_page: int | None = None
    version: str = ""       # of the file the cover page was chosen from
    back: list[Literal[FIELDS]] = []        # to what was found


class Sent(BaseModel):
    """What is known about a comic that is uploaded, for its folder and its details."""
    title: Annotated[str, _line("title", 500, needed=True)]
    authors: Names = []
    series: Annotated[str, _line("series", 500)] = ""
    series_index: Annotated[float | None, Number] = None
    guessed: list[Literal["title", "authors", "series", "series_index"]] = Field([], max_length=4)     # not typed by anyone


class NewUpload(BaseModel):
    library: str = Field(max_length=100)
    name: str = Field(min_length=1, max_length=1000)
    size: int = Field(ge=0, le=2 ** 53)
    details: Sent | None = None     # without, the file goes straight in the library's folder


class Row(Details):
    id: str
    cover_page: None = None


class Rows(BaseModel):
    rows: list[Row] = Field(min_length=1, max_length=100_000)


class Switch(BaseModel):
    on: bool


class Kind(BaseModel):
    kind: Literal["comic", "book"]


class Link(BaseModel):
    url: str = Field(max_length=4000)


class Found(BaseModel):
    provider: Literal["wikipedia", "openlibrary"]
    id: str = Field(pattern=r"^(\d{1,12}|OL\d{1,12}A)$")


class AboutAuthor(BaseModel):
    text: Annotated[str, AfterValidator(_whole)] = Field(max_length=LONGEST_TEXT)
    years: Annotated[str, AfterValidator(_whole)] = Field(max_length=40)
    words: Found | None = None      # who the text is from, if it was looked up now
    found: Found | None = None      # the same for the photo
    photo: Literal["keep", "none", "found"] = "keep"


class NamesChange(BaseModel):
    how: Literal["add", "remove", "replace"]
    names: Names

    def on(self, now):
        given = {n.casefold() for n in self.names}
        if self.how == "replace":
            return self.names
        if self.how == "remove":
            return [n for n in now if n.casefold() not in given]
        there = {n.casefold() for n in now}
        return now + [n for n in self.names if n.casefold() not in there]


class SeveralDetails(Shared):
    comics: list[str] = Field(min_length=1, max_length=100_000)
    authors: NamesChange | None = None
    genres: NamesChange | None = None
    characters: NamesChange | None = None
    teams: NamesChange | None = None
    arcs: NamesChange | None = None
    number_from: Annotated[float | None, Number] = None     # in the order of the comics


class Forget(BaseModel):
    path: str | None        # without, all


class NewKey(BaseModel):
    name: Name
    days: Literal[30, 90, 365] | None = None
    password: str = Field(max_length=1000)


class Often(BaseModel):
    hours: Literal[0, 1, 6, 12, 24, 168]


class Scanner:
    def __init__(self, store, library):
        self.store, self.folders, self.lock, self.wanted = store, Folders.of(library), threading.Lock(), set()
        self.asking, self.changed, self.doing = threading.Lock(), threading.Event(), set()

    def run(self, library=None):
        """Scans this library, or every one. If a scan is going on already, it is done afterwards."""
        with self.asking:
            self.wanted.add(library)
        self._go()

    def _go(self):
        while self.wanted and self.lock.acquire(blocking=False):
            try:
                with self.asking:
                    wanted, self.wanted = self.wanted, set()
                    self.doing = wanted
                if wanted:
                    self._scan(wanted)
            finally:
                self.doing = set()
                self.lock.release()

    @contextlib.contextmanager
    def paused(self, wait=-1):
        """No scan goes on meanwhile. Those that are asked for are done after it. `wait` is how many seconds one that goes on may take."""
        if not self.lock.acquire(timeout=wait):
            raise Problem(409, "The libraries are being looked through at the moment. Try again when that is done")
        try:
            yield
        finally:
            self.lock.release()
            if self.wanted:
                threading.Thread(target=self._go, daemon=True).start()

    def waits(self, library):
        """Whether a scan of this library was asked for and is not done yet."""
        return bool((self.wanted | self.doing) & {library, None})

    def _scan(self, wanted):
        libraries = self.store.libraries()
        chosen = [one for one in libraries if None in wanted or one["id"] in wanted]
        # What was wrong in the others still is
        errors = {key: error for key, error in ((self.store.get("scan") or {}).get("errors") or {}).items()
                  if any(one["id"] == key for one in libraries if one not in chosen)}
        self.store.set("scan", {"active": True, "libraries": [one["id"] for one in chosen], "errors": errors})
        counts = {}
        for one in chosen:
            try:
                for what, n in scan(self.store, self.folders, one["id"]).items():
                    counts[what] = counts.get(what, 0) + n
                if one["id"] in wanted:         # a Rescan of this library, not one of all. After it, so that new files are not behind these
                    self.store.find_again(one["id"])
            except Exception as e:
                errors[one["id"]] = str(e)
        error = "; ".join(f"{one['name']}: {errors[one['id']]}" if len(libraries) > 1 else errors[one["id"]]
                          for one in libraries if one["id"] in errors) or None
        self.store.set("scan", {"active": False, "finished": time.time(), "counts": counts, "error": error, "errors": errors})
        print("scan:", error or counts, flush=True)

    def start(self, library=None):
        with self.asking:
            self.wanted.add(library)        # at once, so that it shows
        threading.Thread(target=self._go, daemon=True).start()

    def every(self, hours):
        """How often to scan every library. 0 is only when the app starts, or when asked."""
        self.store.set("scan_hours", hours)
        self.changed.set()

    def left(self, begun):
        """Seconds until the next one, after one that began then. None is never."""
        hours = self.store.get("scan_hours", SCAN_HOURS)
        return begun + hours * 3600 - time.monotonic() if hours else None

    def repeat(self):
        def loop():
            while True:
                begun = time.monotonic()
                self.run()
                while (left := self.left(begun)) is None or left > 0:
                    self.changed.wait(left)
                    self.changed.clear()
        threading.Thread(target=loop, daemon=True).start()


def create_app(store, library, password=None, cache_bytes=5 * 1024 ** 3, scanner=None, static=STATIC, match=None, updates=None, people=None):
    """`password` is for the admin, and only used if there is none yet."""
    store.first_password(password)
    updates = updates or Updates()
    people = people or People(store)
    tongues = Tongues(store.data)
    folders = Folders.of(library)
    cache = PageCache(store.data / "cache", cache_bytes)
    scanner = scanner or Scanner(store, folders)
    uploads = Uploads(store, folders)
    uploads.open()
    trash = Trash(store, folders, scanner, uploads.finishing)
    trash.tidy()
    finder = Finder(store, folders)
    app = FastAPI(title="PanelGlide", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.library, app.state.trash = folders.mount, trash
    failures, failures_lock = {}, threading.Lock()

    def session_key(token):
        return hashlib.sha256(token.encode()).hexdigest()

    def signed_in(request: Request):
        """The user, who may still have to choose a password."""
        if token := request.cookies.get(COOKIE):
            key, now = session_key(token), time.time()
            with store.db() as db:
                found = db.execute("SELECT u.*, s.used FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=? AND s.expires>? "
                                   "AND u.disabled=0", (key, now)).fetchone()
                if found and not now - USED_SECONDS < (found["used"] or 0) <= now:
                    db.execute("UPDATE sessions SET used=?, device=? WHERE token=?", (now, device(request.headers.get("User-Agent", "")), key))
                elif not found and db.execute("SELECT 1 FROM ended WHERE token=?", (key,)).fetchone():
                    raise Ended
            # A page that someone else left open must not act as the one who signed in after them
            if found and request.headers.get(WHO, found["id"]) == found["id"]:
                return found
        raise HTTPException(401, "Please sign in")

    app.add_middleware(Measured, signed_in=signed_in)

    def user(found=Depends(signed_in)):
        if found["must_change"]:
            raise HTTPException(403, "Choose a new password first")
        return found

    def admin(found=Depends(user)):
        if found["id"] != ADMIN:
            raise HTTPException(403, "Only the admin can do this")
        return found

    def fixer(found=Depends(user)):
        if found["id"] != ADMIN and not found["fix"]:
            raise HTTPException(403, "Only the admin can do this")
        return found

    def editor(found=Depends(user)):
        if found["id"] != ADMIN and not found["edit"]:
            raise HTTPException(403, "Only the admin can do this")
        return found

    def uploader(found=Depends(user)):
        if not uploads.may(found):
            raise HTTPException(403, "You cannot upload comics. Ask the admin")
        return found

    def downloader(found=Depends(user)):
        if found["id"] != ADMIN and not found["download"]:
            raise HTTPException(403, "You cannot download comics. Ask the admin")
        return found

    async def received(request, most, problem):
        data = bytearray()
        async for part in request.stream():
            data += part
            if len(data) > most:
                raise HTTPException(413, problem)
        return bytes(data)

    def start_session(user_id, password, request, response):
        """False if `password`, as it is stored, is not theirs any more, or they may not sign in now."""
        token, now = secrets.token_urlsafe(32), time.time()
        with store.db() as db:
            for table in ("sessions", "ended"):
                db.execute(f"DELETE FROM {table} WHERE expires<=?", (now,))
            if not db.execute("INSERT INTO sessions (token, user_id, expires, id, device, used) SELECT ?, id, ?, ?, ?, ? FROM users WHERE id=? AND password=? AND disabled=0",
                              (session_key(token), now + SESSION_SECONDS, secrets.token_hex(16), device(request.headers.get("User-Agent", "")), now,
                               user_id, password)).rowcount:
                return False
        response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True, samesite="strict",
                            secure=request.url.scheme == "https")
        return True

    def check_password(request, name, password, stored, problem):
        """Counts wrong ones by name, so that signing in as oneself does not allow more guesses for others.

        Passwords are compared one at a time, as that takes memory."""
        address, now = request.client.host if request.client else "", time.time()
        who = address, name.strip().casefold()
        with failures_lock:
            for key in [k for k, times in failures.items() if times[-1] <= now - WINDOW]:
                del failures[key]
            recent = [t for t in failures.get(who, []) if t > now - WINDOW]
            in_all = sum(t > now - WINDOW for (a, _), times in failures.items() if a == address for t in times)
            if len(recent) >= ATTEMPTS or in_all >= ATTEMPTS_IN_ALL:
                raise HTTPException(429, "Too many attempts. Wait a minute.")
            if not matches(password, stored):
                failures[who] = recent + [now]
                raise HTTPException(401 if problem == WRONG else 403, problem)
            failures.pop(who, None)

    def wanted(comic_id: str, me=Depends(user)):
        comic = store.seen(me, comic_id)
        if not comic:
            raise HTTPException(404, "No such comic")
        return comic

    def readable(comic=Depends(wanted)):
        if comic["missing"]:
            raise HTTPException(410, "The comic's file is missing from the library")     # not 404: it can come back, so a copy on a device stays
        return comic

    private, admins, fixers, editors = [Depends(user)], [Depends(admin)], [Depends(fixer)], [Depends(editor)]

    @app.middleware("http")
    async def headers(request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' blob:; frame-ancestors 'none'"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request, error):
        # One sentence for the screen. Leaves out the input, which can hold numbers that JSON does not know
        first = error.errors()[0]
        field = next((part for part in reversed(first["loc"]) if isinstance(part, str)), None)
        if api.owns(request):
            return api.problem(422, first["msg"].removeprefix("Value error, "), field=field if field != "body" else None)
        row = next((part for a, part in zip(first["loc"], first["loc"][1:]) if a == "rows" and isinstance(part, int)), None)
        return JSONResponse({"detail": first["msg"].removeprefix("Value error, "), "field": field,
                             **({"row": row} if row is not None else {})}, 422)

    @app.exception_handler(Ended)
    async def ended(_, error):
        return JSONResponse({"detail": error.detail, "ended": True}, error.status_code)

    @app.exception_handler(Problem)
    async def refused(_, problem):
        return JSONResponse({"detail": str(problem)}, problem.status)

    built = {}

    @app.get("/api/health")
    def health():
        """`version` changes with each build of the web app, so an open one can tell that it is old."""
        store.get("running")
        page = static / "index.html"
        try:
            stamp = page.stat().st_mtime_ns
            if built.get("stamp") != stamp:
                built.update(stamp=stamp, version=hashlib.sha256(page.read_bytes()).hexdigest()[:16])
        except OSError:
            built.clear()
        return {"ok": True, "version": built.get("version")}

    @app.post("/api/login")
    def login(body: Login, request: Request, response: Response):
        found = store.user_named(body.name)
        check_password(request, body.name, body.password, found["password"] if found and not found["disabled"] else None, WRONG)
        if not start_session(found["id"], found["password"], request, response):     # changed while it was compared
            raise HTTPException(401, WRONG)
        return {"id": found["id"], "must_change": bool(found["must_change"])}

    @app.post("/api/logout", status_code=204, dependencies=[Depends(signed_in)])
    def logout(request: Request, response: Response):
        with store.db() as db:
            db.execute("DELETE FROM sessions WHERE token=?", (session_key(request.cookies[COOKIE]),))
        response.delete_cookie(COOKIE)

    @app.get("/api/me")
    def about_me(me=Depends(signed_in)):
        mine = [] if me["must_change"] else store.libraries(me)
        into = {one["id"] for one in mine if uploads.may(me) and not uploads.problem(one)}
        if me["all_libraries"] and (me["tag_access"] != "all" or me["age_limit"] is not None) and me["id"] != ADMIN:       # a name can tell what is hidden
            allowed, values = rule(me)
            with store.db() as db:
                shown = {r[0] for r in db.execute(f"SELECT DISTINCT c.library FROM comics c WHERE {allowed}", values)}
            mine = [one for one in mine if one["id"] in shown | into]
        return {"id": me["id"], "name": me["name"], "admin": me["id"] == ADMIN, "fix": me["id"] == ADMIN or bool(me["fix"]),
                "edit": me["id"] == ADMIN or bool(me["edit"]), "whole_page": bool(me["whole_page"]), "near_end": bool(me["near_end"]),
                "upload": bool(into), "download": me["id"] == ADMIN or bool(me["download"]), "share": me["id"] == ADMIN or bool(me["share"]),
                "must_change": bool(me["must_change"]), "version": updates.version, "languages": tongues.all(),
                "update": updates.newer() if me["id"] == ADMIN else None,       # nobody else can update it
                "settings": None if me["must_change"] else store.own_settings(me["id"]), "looks": [] if me["must_change"] else store.looks(me["id"]),
                "libraries": [{"id": one["id"], "name": one["name"], "upload": one["id"] in into} for one in mine]}

    @app.put("/api/me/password", status_code=204)
    def own_password(body: OwnPassword, request: Request, response: Response, me=Depends(signed_in)):
        if not me["must_change"]:
            check_password(request, me["name"], body.old, me["password"], "The current password is not right")
        now = store.set_password(me["id"], body.password, me["password"], session_key(request.cookies[COOKIE]))
        if not now or not start_session(me["id"], now, request, response):
            raise HTTPException(403, "Your password was changed meanwhile. Sign in again")

    @app.put("/api/me/preferences", status_code=204)
    def own_preferences(body: Preferences, me=Depends(user)):
        store.save_preferences(me["id"], **body.model_dump(exclude_unset=True))

    @app.put("/api/me/settings")
    def save_own_settings(body: OwnSettings, me=Depends(user)):
        return store.save_settings(me["id"], body.model_dump(exclude_unset=True))

    def saved_look(me, body, key=None):
        try:
            key = store.save_look(me["id"], body.name, body.model_dump(exclude={"name"}), key)
        except ValueError as e:
            raise HTTPException(409, str(e)) from e
        if not key:
            raise HTTPException(404, "There is no such look")
        return key

    @app.post("/api/me/looks")
    def add_look(body: Look, me=Depends(user)):
        return {"id": saved_look(me, body)}

    @app.put("/api/me/looks/{look_id}", status_code=204)
    def change_look(look_id: str, body: Look, me=Depends(user)):
        saved_look(me, body, look_id)

    @app.delete("/api/me/looks/{look_id}", status_code=204)
    def delete_look(look_id: str, me=Depends(user)):
        if not store.delete_look(me["id"], look_id):
            raise HTTPException(404, "There is no such look")

    @app.get("/api/me/sessions")
    def own_sessions(request: Request, me=Depends(user)):
        """Where one is signed in. The tokens stay here."""
        here = session_key(request.cookies[COOKIE])
        found = [{"id": s["id"], "device": s["device"], "used": s["used"], "current": s["token"] == here} for s in store.sessions(me["id"])]
        return sorted(found, key=lambda s: not s["current"])

    @app.delete("/api/me/sessions", status_code=204)
    def end_other_sessions(request: Request, me=Depends(user)):
        store.end_sessions(me["id"], session_key(request.cookies[COOKIE]))

    @app.delete("/api/me/sessions/{session_id}", status_code=204)
    def end_session(session_id: str, request: Request, me=Depends(user)):
        here = session_key(request.cookies[COOKIE])
        if any(s["id"] == session_id and s["token"] == here for s in store.sessions(me["id"])):
            raise HTTPException(409, "This is the device you are using. Press Sign out instead")
        store.end_sessions(me["id"], here, session_id)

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

    @app.get("/api/me/keys")
    def own_keys(me=Depends(user)):
        return store.keys(me["id"])

    @app.post("/api/me/keys")
    def add_key(body: NewKey, request: Request, response: Response, me=Depends(user)):
        """Asks for the password, so that a browser left open does not give lasting access."""
        check_password(request, me["name"], body.password, me["password"], "The password is not right")
        if not (made := store.add_key(me["id"], body.name, body.days, me["password"])):
            raise HTTPException(409, "You have too many keys. Remove one first")
        response.headers["Cache-Control"] = "no-store"
        return made

    @app.delete("/api/me/keys/{key_id}", status_code=204)
    def end_key(key_id: str, me=Depends(user)):
        store.end_key(me["id"], key_id)

    def person(user_id: str):
        if user_id == ADMIN:
            raise HTTPException(409, "The admin can see everything, and only has a password to change")
        if not (found := store.user(user_id)):
            raise HTTPException(404, "No such user")
        return found

    def saved(key, what):
        if not key:
            raise HTTPException(409, f"There is already a {what} with that name")
        return key

    @app.get("/api/users", dependencies=admins)
    def users():
        return [{**u, **{flag: bool(u[flag]) for flag in ("must_change", "disabled", "fix", "edit", "upload", "download", "share", "all_libraries", "whole_page", "near_end", "unrated")}} for u in store.users()]

    @app.post("/api/users", dependencies=admins)
    def add_user(body: NewUser):
        return {"id": saved(store.save_user(**body.model_dump()), "user")}

    @app.put("/api/users/{user_id}", status_code=204, dependencies=admins)
    def change_user(body: ChangedUser, found=Depends(person)):
        saved(store.save_user(found["id"], **body.model_dump()), "user")

    @app.delete("/api/users/{user_id}", status_code=204, dependencies=admins)
    def delete_user(found=Depends(person)):
        store.delete_user(found["id"])

    @app.get("/api/users/{user_id}/comics", dependencies=admins)
    def what_a_user_sees(found=Depends(person)):
        return [{"id": r["id"], "title": r["title"]} for r in store.library(found)]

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
    def rate(body: Rating):
        store.rate(body.comics, body.age)

    @app.put("/api/stars", status_code=204)
    def give_stars(body: Stars, me=Depends(user)):
        store.give_stars(me, body.comics, body.stars)

    @app.get("/api/genres", dependencies=admins)
    def genres():
        return store.genres()

    @app.put("/api/genres", status_code=204, dependencies=admins)
    def name_genre(body: GenreName):
        if "," in body.name:
            raise HTTPException(422, "A genre cannot have a comma")
        try:
            if not store.name_genre(body.genre, body.name):
                raise HTTPException(404, "No comic has this genre any more")
        except ValueError:
            raise HTTPException(409, f"{body.name} was changed to another genre. Undo that first") from None

    @app.post("/api/genres/undo", status_code=204, dependencies=admins)
    def undo_genre(body: Genre):
        if not store.undo_genre(body.genre):
            raise HTTPException(404, "This genre is not changed any more")
        scanner.start()     # brings back what the files say

    def of_names(kind: Literal["authors", "series", "publishers"], body: OldName):
        if (kind == "series") != bool(body.library) or body.library and body.library not in {one["id"] for one in store.libraries()}:
            raise HTTPException(404, "A series is one of a library")
        return kind

    @app.get("/api/names/{kind}", dependencies=admins)
    def names(kind: Literal["authors", "series", "publishers"]):
        return store.names(kind)

    @app.put("/api/names/{kind}", status_code=204, dependencies=admins)
    def change_name(kind: Literal["authors", "series", "publishers"], body: NewName):
        """Another name in all titles, also in those that are added later. The files stay as they are."""
        of_names(kind, body)
        try:
            changed = store.change_name(kind, body.name, body.now, body.library)
        except ValueError as e:
            raise HTTPException(409, f"{e} was changed to another name. Undo that first") from None
        if not changed:
            raise HTTPException(404, "No title has this name any more")
        if kind == "authors":
            people.copy(*changed)

    @app.post("/api/names/{kind}/undo", status_code=204, dependencies=admins)
    def undo_name(kind: Literal["authors", "series", "publishers"], body: OldName):
        if not store.undo_name(kind, body.name, body.library):
            raise HTTPException(404, "This name is not changed any more")
        scanner.start()     # brings back what the files say

    @app.post("/api/comics/clear", dependencies=admins)
    def clear_missing(body: Comics):
        """Take those of these comics off the lists whose files are gone. Never a file."""
        def gone(comic):
            if not folders.there(comic["folder"]):
                raise HTTPException(409, "The folder of this library is empty or not there now, so nothing was cleared")
            path, root = folders.path(comic), folders.root(comic["folder"])
            # Scans follow no links, so what is behind one stays missing
            linked = any(p.is_symlink() for p in path.parents if p != root and p.is_relative_to(root))
            return not path.exists() or linked or ignored(root, path.parent)
        return {"cleared": store.clear(set(body.comics), gone)}

    def shelf(library_id: str):
        if not any(one["id"] == library_id for one in store.libraries()):
            raise HTTPException(404, "No such library")
        return library_id

    @app.get("/api/libraries", dependencies=admins)
    def libraries():
        added, left, columns = store.libraries(), store.count_left_out(), store.columns()
        scanned = store.get("scan") or {}
        errors, going = scanned.get("errors") or {}, scanned.get("libraries", []) if scanned.get("active") else []
        return {"libraries": [{"id": one["id"], "name": one["name"], "folder": one["folder"], "comics": one["comics"],
                               "upload": not uploads.problem(one),
                               "books": one["books"], "left_out": left.get(one["id"], 0),
                               "missing": one["missing"], "skipped": store.get(f"skipped:{one['id']}", 0),
                               "chapters": finder.state(one["id"]), "columns": columns.get(one["id"], []),
                               "scanning": one["id"] in going or scanner.waits(one["id"]), "error": errors.get(one["id"])} for one in added],
                "available": folders.available([one["folder"] for one in added]),
                "writable": folders.writable(), "scan_hours": store.get("scan_hours", SCAN_HOURS)}


    def column(library, name, ticked=False):
        if not any(c["name"] == name and (c["yes"] is not None or not ticked) for c in store.columns().get(library, [])):
            raise HTTPException(404, "There is no such column in this library")

    @app.put("/api/libraries/{library_id}/columns", status_code=204, dependencies=admins)
    def open_column(body: Opened, key=Depends(shelf)):
        column(key, body.name)
        store.open_column(key, body.name, body.open)

    @app.post("/api/libraries/{library_id}/read", dependencies=admins)
    def finish_marked(body: Column, key=Depends(shelf)):
        """The titles that are ticked in this column of Calibre become finished for the admin, once."""
        column(key, body.name, ticked=True)
        return {"marked": store.finish_marked(ADMIN, key, body.name)}

    @app.post("/api/libraries", dependencies=admins)
    def add_library(body: NewLibrary):
        made = None
        if body.new:
            if not folders.writable():
                raise HTTPException(409, "The app may only read the comics folder, so it cannot make a folder in it")
            if not body.name.strip() or any(one["name"].casefold() == body.name.strip().casefold() for one in store.libraries()):
                raise HTTPException(409, "There is already a library with that name")
            try:
                made = folders.make(body.folder)
            except NameTooLong:
                raise HTTPException(409, "That folder name is too long")
            except ValueError:
                raise HTTPException(409, "A folder cannot have that name: no / \\ or :, and not starting with a dot")
            except FileExistsError:
                raise HTTPException(409, "There is already something with that name in the comics folder")
            except OSError as e:
                raise HTTPException(409, f"The folder could not be made: {e.strerror or e}")
        try:
            if body.folder not in folders.available([one["folder"] for one in store.libraries()]):
                raise HTTPException(409, "That folder cannot be added")
            key = saved(store.name_library(body.name, folder=body.folder), "library")
        except BaseException:
            if made:        # not left behind, so that it can be tried again
                (made / ".panelglide").unlink(missing_ok=True)
                with contextlib.suppress(OSError):
                    made.rmdir()
            raise
        scanner.start()
        return {"id": key}

    @app.put("/api/libraries/{library_id}", status_code=204, dependencies=admins)
    def rename_library(body: Named, key=Depends(shelf)):
        saved(store.name_library(body.name, key), "library")

    @app.put("/api/libraries/{library_id}/finding", status_code=204, dependencies=admins)
    def find_panels(body: Running, key=Depends(shelf)):
        """Start or pause looking for panels in this library."""
        store.set_finding(body.running, key)

    @app.put("/api/libraries/{library_id}/splitting", status_code=204, dependencies=admins)
    def set_sureness(body: Splitting, key=Depends(shelf)):
        """How sure the finder must be of a page in this library to split it, in percent."""
        store.set_sureness(key, body.sure)

    @app.get("/api/libraries/{library_id}/left-out", dependencies=admins)
    def left_out(q: str = Query("", max_length=500), key=Depends(shelf)):
        """The EPUBs that are not in this library, and why. There can be thousands, so only the first ones with these words."""
        words, every = folded(q).split(), store.left_out(key)
        found = [r for r in every if all(w in folded(r["path"]) for w in words)]
        return {"counts": dict(Counter(r["reason"] for r in every)), "found": len(found), "files": [{k: r[k] for k in ("path", "reason", "size")} for r in found[:SHOWN]]}

    @app.put("/api/libraries/{library_id}/left-out", status_code=204, dependencies=admins)
    def forget_left_out(body: Forget, key=Depends(shelf)):
        store.forget_left_out(key, body.path)

    @app.put("/api/comics/{comic_id}/kind", status_code=204, dependencies=admins)
    def set_kind(body: Kind, comic=Depends(wanted)):
        if not comic["path"].lower().endswith(".epub"):
            raise HTTPException(409, "Only an EPUB can be a comic or a book")
        try:
            reclassify(store, folders, comic, body.kind)
        except (ArchiveError, OSError) as e:
            raise HTTPException(409, f"Cannot read this file: {e}") from e

    @app.post("/api/libraries/{library_id}/scan", status_code=202, dependencies=admins)
    def scan_library(key=Depends(shelf)):
        scanner.start(key)

    @app.post("/api/libraries/{library_id}/contents", status_code=202, dependencies=admins)
    def find_chapters(key=Depends(shelf)):
        """Looks for the chapters of all its books without a good contents table, in the background."""
        finder.start(key)

    @app.delete("/api/libraries/{library_id}/contents", status_code=204, dependencies=admins)
    def stop_finding_chapters(key=Depends(shelf)):
        finder.stop(key)

    @app.delete("/api/libraries/{library_id}", status_code=204, dependencies=admins)
    def remove_library(key=Depends(shelf)):
        finder.stop(key)
        store.remove_library(key)
        scanner.start()     # files moved out of it can now come over

    @app.get("/api/status")
    def status(me=Depends(admin)):
        shown, values = rule(me)
        with store.db() as db:
            counts, missing = {}, {}
            for r in db.execute(f"SELECT c.library, c.state, c.missing, count(*) FROM comics c WHERE c.missing<2 AND (c.missing OR c.kind='comic') AND {shown} "
                                "GROUP BY c.library, c.state, c.missing", values):
                if r[2]:
                    missing[r[0]] = missing.get(r[0], 0) + r[3]
                else:
                    counts.setdefault(r[0], {})[r[1]] = r[3]
            older = dict(db.execute(f"SELECT c.library, count(*) FROM comics c WHERE c.kind='comic' AND c.state='done' AND c.missing=0 AND c.splits IS NULL AND c.error='' AND {shown} "
                                    "GROUP BY c.library", values).fetchall())
            current = db.execute(f"SELECT * FROM comics c WHERE c.state='processing' AND {shown} LIMIT 1", values).fetchone()
        scanned = store.get("scan") or {}
        going = scanned.get("libraries", []) if scanned.get("active") else []
        return {"libraries": [{"id": one["id"], "name": one["name"], "running": bool(one["finding"]), "sure": store.sureness(one["id"]), "older": older.get(one["id"], 0), "counts": counts.get(one["id"], {}),
                               "missing": missing.get(one["id"], 0), "scanning": one["id"] in going or scanner.waits(one["id"]),
                               "error": (scanned.get("errors") or {}).get(one["id"])} for one in store.libraries()],
                "current": {k: current[k] for k in (*PUBLIC, "library")} if current else None,
                "pages_per_minute": store.get("speed"), "worker": store.get("worker")}

    @app.post("/api/scan", status_code=202, dependencies=admins)
    def start_scan():
        scanner.start()

    @app.put("/api/scan", status_code=204, dependencies=admins)
    def scan_every(body: Often):
        scanner.every(body.hours)

    @app.get("/api/comics")
    def comics(request: Request, library: str | None = None, me=Depends(user)):
        return listing(request, entries(store.library(me, library)))

    @app.get("/api/home")
    def home_shelves(request: Request, library: str | None = None, me=Depends(user)):
        shelves = home(entries(store.library(me, library)), date.today())
        return listing(request, [{"name": name, "comics": [{**c, "stop": stop(c)} for c in found] if name == "Continue reading" else found}
                                 for name, found in shelves])

    def stop(entry, spot=None):
        """The page and panel where reading stopped, or of this other spot, to show them."""
        spot = spot or entry["place"]
        page, panel = spot["page"], spot["panel"]
        found = {"page": page, "width": None, "height": None, "box": None}
        pages = store.ready_pages(entry["id"])
        if pages and page < len(pages):
            saved = pages[page]
            found.update(width=saved["width"], height=saved["height"])
            if saved["mode"] == "panels" and panel < len(saved["panels"]):
                found["box"] = {k: saved["panels"][panel][k] for k in "xywh"}
        return found

    @app.get("/api/comics/{comic_id}/like")
    def more_like_it(request: Request, comic=Depends(readable), me=Depends(user)):
        return listing(request, like(store, me, comic))

    @app.get("/api/comics/{comic_id}")
    def open_comic(comic=Depends(readable), me=Depends(user)):
        """Opening a comic that is still waiting moves it to the front of the queue."""
        store.bump(comic["id"])
        found = store.ready_pages(comic["id"])
        if comic["kind"] == "book":
            found = [{"name": str(n + 1)} for n in range(comic["page_count"])]
        try:
            pages = found if found is not None else [{"name": n} for n in page_names(folders.path(comic), comic)]
        except (ArchiveError, OSError) as e:
            if comic["state"] != "failed":
                raise HTTPException(422, f"Cannot read this comic: {why(e, folders.path(comic))}") from e
            pages = []  # its own page still shows why it failed
        everything = entries(store.library(me, comic["library"], beside=comic))
        entry = next((e for e in everything if e["id"] == comic["id"]), None)
        if not entry:       # hidden a moment ago
            raise HTTPException(404, "No such comic")
        roles = {}
        with store.db() as db:
            pairs = db.execute("SELECT name, role FROM comic_roles WHERE comic_id=?", (comic["id"],)).fetchall()
        for name, role in with_authors(entry["authors"], pairs):
            roles.setdefault(name, []).append(role)
        roles = {name: sorted(roles[name], key=CREATORS.index) for name in entry["authors"] if name in roles}
        finder = store.get("worker") or {}
        stopped = finder.get("warning") if not finder.get("device") else None
        if me["id"] != ADMIN:       # it can name folders of the server
            stopped = "the admin can see why" if stopped and me["fix"] else None
        more = json.loads(comic["more"]) if comic["more"] else {}
        return {**entry, **more, "isbn": comic["isbn"], "finding": bool(store.finding(comic["library"]) or store.asked(comic["id"])),
                "finder_problem": stopped, "roles": roles, "description": comic["description"], "version": comic["fingerprint"], "uploaded": bool(comic["uploaded"]), "pages": pages,
                "bookmarks": store.bookmarks(me["id"], comic["id"]), "highlights": store.highlights(me["id"], comic["id"]),
                "next": following(everything, comic["id"])}

    @app.get("/api/comics/{comic_id}/pages/{number}", dependencies=private)
    def page(number: int, width: int = 1600, comic=Depends(readable)):
        if comic["kind"] == "book":
            raise HTTPException(404, "A book has no such pages")
        try:
            data = cache.get(folders.path(comic), comic, number, width)
        except IndexError:
            raise HTTPException(404, "No such page") from None
        except (ArchiveError, OSError) as e:
            raise HTTPException(422, f"Cannot read this page: {why(e, folders.path(comic))}") from e
        return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})

    def text_of_book(comic=Depends(readable)):
        if comic["kind"] != "book":
            raise HTTPException(404, "This is not a book")
        return comic

    @contextlib.contextmanager
    def reading_book(comic):
        try:
            yield
        except IndexError:
            raise HTTPException(404, "There is no such part in this book") from None
        except (ArchiveError, OSError) as e:
            raise HTTPException(422, f"Cannot read this book: {why(e, folders.path(comic))}") from e

    @app.get("/api/comics/{comic_id}/contents", dependencies=private)
    def contents(comic=Depends(text_of_book)):
        with reading_book(comic):
            return chapters.contents(folders.path(comic), store.made_contents(comic["fingerprint"]))

    @app.get("/api/comics/{comic_id}/progress")
    def progress(comic=Depends(text_of_book), me=Depends(user)):
        """Where this user is in a book, and their bookmarks, as its contents table has it."""
        marks = store.bookmarks(me["id"], comic["id"])
        now = next((r for r in store.library(me, comic["library"], beside=comic) if r["id"] == comic["id"] and r["page"] is not None), None)
        spots = [(m["page"], m["panel"], m["panel"]) for m in marks]
        if now:
            spots.append((now["page"], now["panel"], now["panel"] if now["upto"] is None else now["upto"]))
        with reading_book(comic):
            found = whereabouts(folders.path(comic), store.made_contents(comic["fingerprint"]), spots)
        at = found["places"].pop() if now else None
        if at and now["share"] is not None:
            at["share"] = now["share"]
        elif at:
            store.learn_share(me["id"], comic["id"], now["page"], now["panel"], at["share"])
        return {"entries": found["entries"], "now": at, "marks": {f"{m['page']}/{m['panel']}": place for m, place in zip(marks, found["places"]) if place}}

    @app.post("/api/comics/{comic_id}/contents", dependencies=editors)
    def find_contents(comic=Depends(text_of_book)):
        """Looks for the chapters of a book without a good table of its own. The file stays as it is."""
        with reading_book(comic):
            path = folders.path(comic)
            found = look(store, path, comic["fingerprint"])
            if found is None:
                raise HTTPException(409, "This book has a contents table of its own")
            return chapters.contents(path, found)

    @app.delete("/api/comics/{comic_id}/contents", status_code=204, dependencies=editors)
    def remove_contents(comic=Depends(text_of_book)):
        """Takes away the table that was made. The book's own comes back."""
        store.keep_contents(comic["fingerprint"], [])

    @app.get("/api/comics/{comic_id}/chapters/{number}", dependencies=private)
    def chapter(request: Request, number: int, comic=Depends(text_of_book)):
        """The cleaned HTML of a chapter."""
        with reading_book(comic):
            return listing(request, {"html": chapters.chapter(folders.path(comic), number, f"/api/comics/{comic['id']}/pictures?v={comic['fingerprint'][:8]}&name=")})

    @app.get("/api/comics/{comic_id}/pictures", dependencies=private)
    def book_picture(name: str = Query(max_length=1000), comic=Depends(text_of_book)):
        with reading_book(comic):
            data, kind = chapters.picture(folders.path(comic), name)
        return Response(data, media_type=kind, headers={"Cache-Control": "private, max-age=2592000"})

    @app.get("/api/comics/{comic_id}/cover", dependencies=private)
    def cover(width: int = 400, found: bool = False, comic=Depends(readable)):
        try:
            data = cache.cover(folders.path(comic), comic, width, found, store.own_cover(comic))
        except (ArchiveError, OSError) as e:
            raise HTTPException(422, f"Cannot read this cover: {why(e, folders.path(comic))}") from e
        # The address includes the cover's version, so a replaced cover has a new address
        return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=2592000"})

    def pages_of(comic):
        if comic["kind"] == "book":     # none of which can be its cover
            return 0
        try:
            return len(page_names(folders.path(comic), comic))
        except (ArchiveError, OSError):
            return 0

    def named(values):
        return {**values, "series": series_name(values["series"])} if "series" in values else values

    @app.get("/api/comics/{comic_id}/details", dependencies=editors)
    def details(comic=Depends(wanted)):
        values, found = store.details(comic["id"])
        return {"kind": comic["kind"], "epub": comic["path"].lower().endswith(".epub"), "values": named(values), "found": named(found), "cover_page": comic["cover_page"], "own_cover": bool(comic["own_cover"]),
                "pages": pages_of(comic), "version": comic["fingerprint"]}

    @app.put("/api/comics/{comic_id}/details", status_code=204, dependencies=editors)
    def edit(body: Details, comic=Depends(wanted), me=Depends(user)):
        changes = body.model_dump(exclude_unset=True, exclude={"version", "back"})
        if "roles" in changes:
            changes["roles"] = [list(p) for p in dict.fromkeys(changes["roles"])]
        if body.cover_page is not None:
            if body.version != comic["fingerprint"]:
                raise HTTPException(409, FILE_CHANGED)
            if not 0 <= body.cover_page < pages_of(comic):
                raise HTTPException(422, "There is no such page")
        try:
            if not store.edit(me, [comic["id"]], lambda i, now: changes, body.back, body.version if body.cover_page is not None else None):
                raise HTTPException(404, "No such comic")
        except Replaced as e:
            raise HTTPException(409, FILE_CHANGED) from e
        if "cover_page" in changes:
            store.set_own_cover(comic["id"])

    @app.put("/api/comics/{comic_id}/cover", status_code=204, dependencies=editors)
    async def own_cover(request: Request, comic=Depends(wanted)):
        data = await received(request, 20 * 1024 ** 2, "This picture is larger than 20 MB")
        try:
            data = await run_in_threadpool(picture, data)
        except ArchiveError as e:
            raise HTTPException(422, str(e)) from e
        await run_in_threadpool(store.set_own_cover, comic["id"], data)

    providers = match or Providers()
    lookup = app.state.lookup = Lookup(store, providers)
    lookup.open()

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

    def matched(call):
        try:
            return call()
        except NotReady as e:
            raise HTTPException(409, str(e)) from e
        except MatchError as e:
            raise HTTPException(502, str(e)) from e

    @app.get("/api/comics/{comic_id}/match", dependencies=editors)
    def match_comic(provider: str, q: str = Query("", max_length=500), series: str = Query("", max_length=500),
                    number: str = Query("", max_length=20), isbn: str = Query("", max_length=20), comic=Depends(wanted)):
        return matched(lambda: providers.search(store, provider, q, series, number, isbn))

    @app.get("/api/comics/{comic_id}/match/{provider}/{key}", dependencies=editors)
    def match_one(provider: str, key: str, comic=Depends(wanted)):
        return matched(lambda: providers.one(store, provider, key))

    @app.get("/api/match/search", dependencies=editors)
    def match_new(provider: str, q: str = Query("", max_length=500), series: str = Query("", max_length=500), number: str = Query("", max_length=20)):
        """For a comic that is not uploaded yet."""
        return matched(lambda: providers.search(store, provider, q, series, number))

    @app.get("/api/match/results/{provider}/{key}", dependencies=editors)
    def match_new_one(provider: str, key: str):
        return matched(lambda: providers.one(store, provider, key))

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
    def accept(body: Acceptance, me=Depends(editor)):
        """Save what was found. `no_cover`: the titles whose picture did not come."""
        covers = matched(lambda: lookup.accept(me, [t.model_dump() for t in body.titles], body.sure))
        if covers is None:
            raise HTTPException(404, "One of these suggestions is not there any more, so nothing was saved")
        failed = []
        for comic_id, address in covers:
            try:
                store.set_own_cover(comic_id, picture(fetch.picture(address)))
            except (fetch.FetchError, ArchiveError):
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
    def about_author(name=Depends(known)):
        return {**people.one(name), "lookup": people.on}

    @app.get("/api/author/photo", dependencies=private)
    def photo_of_author(name=Depends(known)):
        if not (file := people.photo(name)):
            raise HTTPException(404, "There is no photo")
        return FileResponse(file, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=2592000"})

    @app.get("/api/author/search", dependencies=editors)
    def look_up_author(name=Depends(known), q: str = Query("", max_length=200), me=Depends(user)):
        return matched(lambda: people.search(me, name, q.strip()))

    @app.put("/api/author", status_code=204, dependencies=editors)
    def write_author(body: AboutAuthor, name=Depends(known)):
        words, found = ((who.provider, who.id) if who else None for who in (body.words, body.found))
        matched(lambda: people.save(name, body.text.strip(), body.years.strip(), words, found, body.photo))

    @app.put("/api/author/photo", status_code=204, dependencies=editors)
    async def own_photo(request: Request, name=Depends(known)):
        data = await received(request, 20 * 1024 ** 2, "This picture is larger than 20 MB")
        try:
            data = await run_in_threadpool(picture, data)
        except ArchiveError as e:
            raise HTTPException(422, str(e)) from e
        await run_in_threadpool(people.set_photo, name, data)

    @app.post("/api/pictures", dependencies=editors)
    def internet_picture(body: Link):
        """A picture from the internet, for the browser to show and maybe upload as a cover."""
        try:
            return Response(fetch.picture(body.url), media_type="image/jpeg")
        except fetch.FetchError as e:
            raise HTTPException(422, str(e)) from e

    @app.get("/api/checkup", dependencies=admins)
    def look_over(request: Request, library: str | None = None):
        """What in one library, or in all, needs a look."""
        return listing(request, checkup(store, library and shelf(library)))

    @app.put("/api/checkup/kept", status_code=204, dependencies=admins)
    def keep_copies(body: Comics):
        keep(store, body.comics)

    @app.put("/api/checkup/apart", status_code=204, dependencies=admins)
    def names_apart(body: Apart):
        keep_apart(store, body.kind, body.library, body.names)

    @app.get("/api/trash", dependencies=admins)
    def in_trash():
        return trash.all()

    @app.post("/api/trash/look", dependencies=admins)
    def before_trash(body: Doomed, me=Depends(user)):
        """Which files would go with these titles, and why some cannot. Changes nothing."""
        return trash.look(body.comics, me, [f.model_dump() for f in body.left_out])

    @app.post("/api/trash", dependencies=admins)
    def to_trash(body: Doomed, me=Depends(user)):
        moved, refused = trash.move(body.comics, me, [f.model_dump() for f in body.left_out])
        return {"moved": moved, "refused": refused}

    @app.post("/api/trash/back", dependencies=admins)
    def from_trash(body: InTrash):
        return trash.back(body.keys)

    @app.post("/api/trash/empty", dependencies=admins)
    def empty_trash(body: InTrash):
        """Deletes the files of these for good."""
        return trash.empty(body.keys)

    @app.get("/api/comics/{comic_id}/files", dependencies=editors)
    def comic_files(comic=Depends(wanted), me=Depends(user)):
        """To others than the admin, not that the folder has more comics: they could be hidden from them."""
        found = files.files(store, folders, comic)
        return {**found, "shared": found["shared"] and me["id"] == ADMIN}

    @app.get("/api/comics/{comic_id}/files/{name}/picture", dependencies=editors)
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

    @app.get("/api/uploads")
    def about_uploads(library: str, me=Depends(uploader)):
        """`problem` says why this library takes none. `paused` while panels are not being looked for, `hidden` if they may not see what they add."""
        return {"problem": uploads.says(me, uploads.library(me, library)), "paused": not store.finding(library),
                "hidden": me["id"] != ADMIN and (me["tag_access"] == "only" or me["age_limit"] is not None and not me["unrated"])}

    @app.post("/api/uploads")
    def start_upload(body: NewUpload, me=Depends(uploader)):
        details = body.details and {"values": body.details.model_dump(exclude={"guessed"}), "guessed": body.details.guessed}
        return {"id": uploads.start(me, body.library, body.name, body.size, details)}

    @app.put("/api/uploads/{upload_id}/files/{name}", status_code=204)
    async def upload_beside(upload_id: str, name: str, request: Request, me=Depends(uploader)):
        """A cover.jpg or metadata.opf for the folder of this comic."""
        data = await received(request, BESIDE[name][1] if name in BESIDE else 1024, "This file is too large")
        await run_in_threadpool(uploads.beside, me, upload_id, name, data)

    @app.put("/api/uploads/{upload_id}")
    async def upload_piece(upload_id: str, at: int, request: Request, me=Depends(uploader)):
        data = await received(request, MAX_PIECE, "This piece is too large")
        return {"received": await run_in_threadpool(uploads.piece, me, upload_id, at, data)}

    @app.post("/api/uploads/{upload_id}/finish")
    def finish_upload(upload_id: str, me=Depends(uploader)):
        return uploads.finish(me, upload_id)

    @app.delete("/api/uploads/{upload_id}", status_code=204)
    def cancel_upload(upload_id: str, me=Depends(uploader)):
        uploads.cancel(me, upload_id)

    @app.put("/api/details", status_code=204)
    def edit_several(body: SeveralDetails, me=Depends(editor)):
        if body.number_from is not None and body.number_from + len(body.comics) - 1 > 100_000:
            raise HTTPException(422, "The last number would be over 100000")
        same = body.model_dump(include={"series", "publisher", "year", "language"}, exclude_unset=True)

        def changes(i, now):
            lists = {name: change.on(now[name]) for name in ("authors", "genres", *NAMED) if (change := getattr(body, name))}
            numbered = body.number_from is not None and same.get("series", now["series"])      # a number is one in a series
            return {**same, **lists, **({"series_index": body.number_from + i} if numbered else {})}
        if not store.edit(me, body.comics, changes):
            raise HTTPException(404, "One of these comics is not available any more, so nothing was saved")

    @app.put("/api/details/rows", status_code=204)
    def edit_rows(body: Rows, me=Depends(editor)):
        """Each comic its own changes: all of them, or none."""
        rows = []
        for row in body.rows:
            changes = row.model_dump(exclude_unset=True, exclude={"id", "version", "back", "cover_page"})
            if "roles" in changes:
                changes["roles"] = [list(p) for p in dict.fromkeys(changes["roles"])]
            rows.append(changes)
        if len({r.id for r in body.rows}) != len(body.rows):
            raise HTTPException(422, "A comic is in more than one row")
        if not store.edit(me, [r.id for r in body.rows], lambda i, now: rows[i]):
            raise HTTPException(404, "One of these comics is not available any more, so nothing was saved")

    @app.put("/api/comics/{comic_id}/place", status_code=204)
    def place(body: Place, comic=Depends(wanted), me=Depends(user)):
        apps.keep_place(store, folders, me, comic, **body.model_dump())

    @app.put("/api/comics/{comic_id}/finished", status_code=204)
    def finished(body: Finished, comic=Depends(wanted), me=Depends(user)):
        store.set_finished(me["id"], comic["id"], body.finished, body.age)

    @app.get("/api/comics/{comic_id}/file", dependencies=[Depends(downloader)])
    def download(details: bool = False, look: bool = False, comic=Depends(readable), me=Depends(user)):
        """The file itself, as it is in the library, or with `details` a copy that has the details in it. With `look` only whether that works."""
        if not (path := folders.real(comic)):
            raise HTTPException(404, "The comic's file is missing from the library")
        if details:
            try:
                if comic["kind"] == "book":
                    with opened(path):
                        pass
                else:
                    page_names(path, comic)
            except (ArchiveError, OSError) as e:
                raise HTTPException(422, f"Cannot read this file: {why(e, path)}") from e
            if look:
                return Response(status_code=204)
            cover = store.own_cover(comic)
            name, size, pieces = carry.copy(Path(path), now_of(store.library(me, only=[comic["id"]])[0]), cover if cover and cover.is_file() else None, me["id"] == ADMIN)
            return streamed(pieces, name, "application/octet-stream", size)
        return FileResponse(path, filename=Path(comic["path"]).name, media_type="application/octet-stream", headers={"Cache-Control": "private, no-store"})

    @app.put("/api/comics/{comic_id}/hidden", status_code=204)
    def hide(body: Hidden, comic=Depends(wanted), me=Depends(user)):
        store.hide(me["id"], body.hidden, comic_id=comic["id"])

    @app.post("/api/comics/{comic_id}/reading", status_code=204)
    def reading(body: Reading, comic=Depends(wanted), me=Depends(user)):
        store.add_reading(me["id"], comic["id"], body.seconds, body.pages, body.day and body.day.isoformat(), body.id)

    @app.put("/api/comics/{comic_id}/bookmarks/{page}/{panel}", status_code=204)
    def bookmark(body: Bookmark, page: Page, panel: PanelNumber, comic=Depends(wanted), me=Depends(user)):
        store.bookmark(me["id"], comic["id"], page, panel, body.note)

    @app.delete("/api/comics/{comic_id}/bookmarks/{page}/{panel}", status_code=204)
    def unmark(page: Page, panel: PanelNumber, comic=Depends(wanted), me=Depends(user)):
        store.unmark(me["id"], comic["id"], page, panel)

    def attached(text, name, kind):
        return Response(text, media_type=f"{kind}; charset=utf-8", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(re.sub(UNSAFE, '-', name), safe='')}",
                                                                            "Cache-Control": "private, no-store"})

    def now_of(row):
        """The details of a title to take along, with those that are only shown."""
        return {**store.details(row["id"])[0], **{k: row[k] for k in ("published", "own", "stars")}}

    def streamed(pieces, name, kind, size=None):
        return StreamingResponse(pieces, media_type=kind, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name, safe='')}", "Cache-Control": "private, no-store",
                                                                   **({"Content-Length": str(size)} if size is not None else {})})

    @app.post("/api/details/export", dependencies=admins)
    def export_details(body: Comics, me=Depends(user)):
        """A metadata.opf for each of these titles, in the folders of the library, as a ZIP."""
        rows = {r["id"]: r for r in store.library(me)}
        wanted = [rows[key] for key in dict.fromkeys(body.comics) if key in rows]
        names = {one["id"]: re.sub(UNSAFE, "-", one["name"]) for one in store.libraries()}
        several = len({r["library"] for r in wanted}) > 1
        titles = [(f"{names[r['library']]}/{r['path']}" if several else r["path"], folders.path(store.comic(r["id"])), partial(now_of, r), store.own_cover(r)) for r in wanted]
        return streamed(carry.library(titles), "Details.zip", "application/zip")

    @app.get("/api/notes")
    def all_notes(library: str | None = None, me=Depends(user)):
        """This user's highlights and notes, as a file."""
        return attached(notes(store, folders, me, library), "Highlights and notes.md", "text/markdown")

    @app.get("/api/comics/{comic_id}/notes")
    def notes_of(comic=Depends(wanted), me=Depends(user)):
        return attached(notes(store, folders, me, comic=comic), f"{comic['title']}.md", "text/markdown")

    @app.post("/api/list")
    def list_of(body: Comics, me=Depends(user)):
        """These titles as a file for a spreadsheet."""
        return attached(catalog(store, me, body.comics), "Library.csv", "text/csv")

    @app.get("/api/bookmarks")
    def bookmarks(library: str | None = None, me=Depends(user)):
        """All of this user's, of the comics they see, each with the panel to show for it."""
        seen = {e["id"]: e for e in entries(store.library(me, library))}
        return [{**{k: m[k] for k in ("page", "panel", "note", "created")}, "comic": seen[m["comic_id"]], "stop": stop(seen[m["comic_id"]], m)}
                for m in store.bookmarks(me["id"]) if m["comic_id"] in seen]

    @app.put("/api/comics/{comic_id}/highlights/{key}", status_code=204)
    def highlight(body: Highlight, key: HighlightId, comic=Depends(wanted), me=Depends(user)):
        """Keeps a highlight under the id the web app gave it, so that it can be sent again. One that is there changes its color and note.

        Also while the file is missing, as it can have been made without a connection."""
        if comic["kind"] != "book":
            raise HTTPException(404, "This is not a book")
        if not store.highlight(me["id"], comic["id"], key, **body.model_dump()):
            raise HTTPException(422, "There are too many highlights in this book")

    @app.delete("/api/comics/{comic_id}/highlights/{key}", status_code=204)
    def remove_highlight(key: HighlightId, comic=Depends(wanted), me=Depends(user)):
        store.remove_highlight(me["id"], comic["id"], key)

    @app.get("/api/highlights")
    def highlights(library: str | None = None, me=Depends(user)):
        """All of this user's, of the books they see."""
        seen = {e["id"]: e for e in entries(store.library(me, library))}
        return [{**{k: v for k, v in h.items() if k != "comic_id"}, "comic": seen[h["comic_id"]]} for h in store.highlights(me["id"]) if h["comic_id"] in seen]

    def correctable(number: int, version: str, comic=Depends(wanted)):
        """`version` is of the file as it was opened: the same number can be another page since then."""
        result = store.read_panels(comic["id"]) if comic["state"] == "done" else None
        if not result:
            raise HTTPException(409, "The panels of this comic have not been found yet")
        if version != comic["fingerprint"]:
            raise HTTPException(409, "The file of this comic has changed. Close it and open it again")
        if not 0 <= number < len(result["pages"]):
            raise HTTPException(404, "No such page")
        return comic["id"]

    @app.put("/api/comics/{comic_id}/pages/{number}/panels", status_code=204, dependencies=fixers)
    def correct(body: Panels, number: int, comic_id=Depends(correctable)):
        store.correct(comic_id, number, body.model_dump())

    @app.delete("/api/comics/{comic_id}/pages/{number}/panels", status_code=204, dependencies=fixers)
    def reset(number: int, comic_id=Depends(correctable)):
        store.correct(comic_id, number, None)

    def collection(collection_id: str, me=Depends(user)):
        if not store.has_collection(me["id"], collection_id):
            raise HTTPException(404, "No such collection")
        return collection_id

    @app.get("/api/collections")
    def collections(me=Depends(user)):
        """This user's own, then those that others share."""
        return store.collections(me, others=True)

    @app.post("/api/collections/read")
    async def read_list(request: Request, me=Depends(user)):
        """What is in this .cbl file, and which titles that is. Nothing is saved."""
        data = await received(request, lists.MAX_FILE, "This file is larger than 5 MB")

        def found():
            name, entries = lists.read(data)
            with store.db() as db:
                titles = lists.Titles(db, me)
            return {"name": name, "entries": [{**e, "state": state, "comics": ids} for e in entries for state, ids in [titles.find(e)]]}
        try:
            return await run_in_threadpool(found)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e

    @app.post("/api/collections/import")
    def import_list(body: Imported, me=Depends(user)):
        key = store.import_collection(me, body.name, [e.model_dump() for e in body.entries])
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
    def add_collection(body: Named, me=Depends(user)):
        return {"id": saved(store.name_collection(me["id"], body.name), "collection")}

    @app.put("/api/collections/{collection_id}", status_code=204)
    def change_collection(body: Collection, key=Depends(collection), me=Depends(user)):
        if body.shared and me["id"] != ADMIN and not me["share"]:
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
        store.collect(key, comic["id"], True)

    @app.delete("/api/collections/{collection_id}/comics/{comic_id}", status_code=204, dependencies=private)
    def uncollect(key=Depends(collection), comic=Depends(wanted)):
        store.collect(key, comic["id"], False)

    @app.get("/api/stats")
    def statistics(library: str | None = None, me=Depends(user)):
        with store.db() as db:
            return stats(db, me, library, date.today(), series_key)

    @app.get("/api/tongues/{code}", dependencies=[Depends(user)])
    def added_language(code: str):
        try:
            texts = tongues.read(code)
        except ValueError as e:
            raise HTTPException(409, str(e))
        if texts is None:
            raise HTTPException(404, "There is no such language")
        return texts

    @app.put("/api/tongues/{code}", status_code=204, dependencies=[Depends(admin)])
    async def add_language(code: str, request: Request):
        data = await received(request, TONGUE_SIZE, "This language file is too large")
        try:
            saved = await run_in_threadpool(tongues.save, code, data)
        except ValueError as e:
            raise HTTPException(422, str(e))
        if not saved:
            raise HTTPException(422, "This language cannot be added")

    @app.delete("/api/tongues/{code}", status_code=204, dependencies=[Depends(admin)])
    def delete_language(code: str):
        if not tongues.delete(code):
            raise HTTPException(404, "There is no such language")

    @app.get("/api/words", dependencies=[Depends(user)])
    def meanings(word: str = Query(max_length=words.LONGEST)):
        """What a word of a book means, in English. `found` is null when this copy has no dictionary."""
        return {"found": words.look(word)}

    @app.get("/api/history")
    def reading_history(before: Annotated[str | None, Query(pattern=r"^\d{4}-\d\d-\d\d$")] = None, me=Depends(user)):
        """What this user read, day by day, in all libraries."""
        with store.db() as db:
            return history(db, me, before)

    @app.get("/api/comics/{comic_id}/history")
    def history_of(comic=Depends(wanted), me=Depends(user)):
        with store.db() as db:
            return of_title(db, me, comic["id"])

    @app.get("/api/stats/year")
    def year_of(year: Annotated[int | None, Query(ge=1970, le=9999)] = None, me=Depends(user)):
        today = date.today()
        with store.db() as db:
            found = in_year(db, me, year or today.year, today)
        seen = {e["id"]: e for e in entries(store.library(me)) if not e["missing"]}
        shown = lambda c: {k: seen[c][k] for k in ("id", "title", "cover_version")}
        return {**found, "covers": [shown(c) for c in found["covers"] if c in seen],
                "rated": [{**shown(c), "stars": stars} for c, stars in found["rated"] if c in seen][:RATED]}

    def volumes(me, library, key):
        """The ids of the volumes of a series that this user may see."""
        shown, values = rule(me, library)
        with store.db() as db:
            rows = db.execute(f"SELECT c.id, c.series FROM comics c WHERE {shown}", values).fetchall()
        ids = [r["id"] for r in rows if key and series_key(r["series"]) == key]
        if not ids:
            raise HTTPException(404, "No such series")
        return ids

    @app.put("/api/series/direction", status_code=204)
    def series_direction(body: SeriesDirection, me=Depends(fixer)):
        for comic_id in volumes(me, body.library, body.key):
            store.set_direction(comic_id, body.direction)

    @app.put("/api/series/hidden", status_code=204)
    def hide_series(body: SeriesHidden, me=Depends(user)):
        volumes(me, body.library, body.key)
        store.hide(me["id"], body.hidden, library=body.library, series=body.key)

    @app.put("/api/comics/{comic_id}/direction", status_code=204, dependencies=fixers)
    def direction(body: Direction, comic=Depends(wanted)):
        store.set_direction(comic["id"], body.direction)

    @app.put("/api/comics/{comic_id}/view", status_code=204)
    def view_of_series(body: SeriesView, comic=Depends(wanted), me=Depends(user)):
        """How its series opens for this user."""
        store.set_view(me["id"], comic, body.view)

    @app.post("/api/comics/{comic_id}/process", status_code=204, dependencies=fixers)
    def process(comic=Depends(readable)):
        store.ask(comic["id"])

    apps.add(app, store, folders, cache)

    @app.get("/")
    def index():
        page = static / "index.html"
        if not page.is_file():
            return PlainTextResponse("The web app is not built. Run npm ci and npm run build in the web folder.", 503)
        return FileResponse(page, headers={"Cache-Control": "no-cache"})

    @app.get("/sw.js")
    def offline_worker():
        """What keeps comics on a device. Always asked for anew, as it names the files of this build."""
        if not (static / "sw.js").is_file():
            raise HTTPException(404, "No such file")
        return FileResponse(static / "sw.js", headers={"Cache-Control": "no-cache"}, media_type="text/javascript")

    @app.get("/assets/{name}")
    def asset(name: str):
        # Built files have a hash in their name, so a name never gets new contents
        file = static / "assets" / name
        if not ASSET.fullmatch(name) or not file.is_file():
            raise HTTPException(404, "No such file")
        return FileResponse(file, headers={"Cache-Control": "public, max-age=31536000, immutable"})

    return app
