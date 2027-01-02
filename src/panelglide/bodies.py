"""What requests send, and what of it is refused."""
import unicodedata
from datetime import date
from typing import Annotated, Literal

from fastapi import Path as PathParameter
from pydantic import AfterValidator, BaseModel, BeforeValidator, Field, StringConstraints, WithJsonSchema, model_validator

from . import lists
from .accounts import STANDARD
from .codes import isbn, language
from .details import CREATORS, FIELDS
from .finders import LEAST, MOST
from .lookup import FIELDS as LOOKED_FOR, TAKEN
from .people import LONGEST as LONGEST_TEXT
from .shelves import composed

Page = Annotated[int, PathParameter(ge=0, le=100_000)]
PanelNumber = Annotated[int, PathParameter(ge=0, le=10_000)]
HighlightId = Annotated[str, PathParameter(pattern="^[0-9a-f]{32}$")]
def _whole(text):
    try:
        text.encode()
    except UnicodeEncodeError:
        raise ValueError("The text has a broken character") from None
    return composed(text)
# Letters and marks that show nothing, though Unicode does not count them as spaces
BLANK = frozenset("\u034f\u115f\u1160\u17b4\u17b5\u2800\u3164\uffa0" + "".join(map(chr, (*range(0x180b, 0x1810), *range(0xfe00, 0xfe10), *range(0xe0100, 0xe01f0)))))
def _unseen(letter):
    """Whether it shows nothing by itself, such as a space without width. Some languages and emoji need these between other letters."""
    return letter == " " or unicodedata.category(letter) in ("Cc", "Cf") or letter in BLANK
def user_name(name):
    """ValueError for a space in it, or what cannot be seen: two users could seem to have one name."""
    if any(_unseen(c) for c in name):
        raise ValueError("A user name cannot have spaces or invisible characters")
    return name
def _line(what, longest, needed=False):
    """One line of text, without needless spaces."""
    def check(text):
        if len(text) > 100 * longest:       # before anything is done with it
            raise ValueError(f"The {what} can have at most {longest} characters")
        text = " ".join(_whole(text).split())
        if needed and all(_unseen(c) for c in text):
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
    if len(text) > 200_000 or len(text := _whole(text).replace("\r\n", "\n").strip()) > 20_000:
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
    sure: int = Field(ge=min(LEAST.values()), le=MOST)
    finder: Literal["own", "pair"] | None = None       # else the chosen one
class ChosenFinder(BaseModel):
    finder: Literal["own", "pair"]
class Direction(BaseModel):
    direction: Literal["ltr", "rtl"]
class Preferences(BaseModel):
    """Only what was sent changes."""
    whole_page: bool = Field(None)      # shown after the last panel of a page
    near_end: bool = Field(None)        # closing a comic on its last pages finishes it
Opening = Literal["panels", "full", "two", "scroll", "width", "columns"]       # the last two are for magazines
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
    view: Literal["panels", "full", "two", "scroll"] = Field(None)
    magazines: Literal["width", "full", "two", "scroll"] = Field(None)
    columns: bool = Field(None)     # magazines that would open in page width go down their columns, where these were found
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
Name = Annotated[str, _line("name", 100, needed=True), WithJsonSchema({"type": "string", "minLength": 1, "maxLength": 100})]
UserName = Annotated[Name, AfterValidator(user_name)]
class Collection(BaseModel):
    name: Name | None = None
    shared: bool | None = None
    comics: list[str] | None = Field(None, max_length=100_000)
class Named(BaseModel):
    name: Name
class NewCollection(Named):
    library: str | None = Field(None, max_length=100)
ListText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=lists.LONGEST)]
class ListEntry(BaseModel):
    comic: str | None = Field(None, max_length=100)
    series: ListText = ""
    number: ListText = ""
    volume: ListText = ""
    year: ListText = ""
class Imported(NewCollection):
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
    keys: list[Annotated[str, AfterValidator(_whole)]] = Field(max_length=100_000)
class Genre(BaseModel):
    genre: str = Field(max_length=1000)
GenreNow = Annotated[str, _line("name", 100)]
class GenreName(Genre):
    name: GenreNow        # nothing to leave the genre out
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
    name: Name | None = None        # one from before may keep its spaces
    password: Password | None = None
    admin: bool | None = None          # only the main admin can say
    disabled: bool | None = None
    fix: bool | None = None
    edit: bool | None = None
    upload: bool | None = None
    download: bool | None = None
    share: bool | None = None
    watch: bool | None = None          # how scans and the panel finder go
    all_libraries: bool | None = None
    libraries: list[str] | None = Field(None, max_length=10_000)
    tag_access: Literal["all", "only", "except"] | None = None
    tags: list[str] | None = Field(None, max_length=10_000)
    age_limit: Literal["none", 0, 10, 13, 17] | None = None
    unrated: bool | None = None        # comics without a rating too
class NewUser(ChangedUser):
    name: UserName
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
class Confirmed(BaseModel):
    """A comic whose pages are others, but which the admin says is the same."""
    entry: int = Field(ge=0, description="Of the file, as the preview has it")
    comic: str = Field(max_length=100)
class PanelImport(BaseModel):
    comic: str | None = Field(None, max_length=100, description="Only for this comic, as in the preview")
    confirmed: list[Confirmed] = Field([], max_length=20_000, description="Of those that are `unsure`, the ones to import")
    directions: list[Annotated[str, Field(max_length=100)]] = Field([], max_length=20_000, description="The ids of the comics that get the direction of the file")
class SeriesDirection(Direction):
    library: str = Field(max_length=100)
    key: str = Field(max_length=1000)
class Seen(BaseModel):
    """One's own column of Calibre, and who sees it."""
    name: str = Field(max_length=1000)
    seen: Literal["admins", "everyone", "nobody"]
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
Title, SeriesName, Publisher = Annotated[str, _line("title", 500, needed=True)], Annotated[str, _line("series", 500)], Annotated[str, _line("publisher", 500)]
Year = Annotated[int | None, BeforeValidator(_integer), _between(1000, 9999, "The year must be between 1000 and 9999")]
Language, Isbn = (Annotated[str, Field(max_length=100), AfterValidator(check)] for check in (_code, _isbn))
Person, Description = Annotated[str, _line("name", 200)], Annotated[str, AfterValidator(_text)]
class Shared(BaseModel):
    """Details that can be the same for several comics. Only the fields that were sent count."""
    series: SeriesName = ""
    publisher: Publisher = ""
    year: Year = None
    language: Language = ""
class Source(BaseModel):
    """What was found for a title, where."""
    provider: Literal["google", "comicvine", "metron"]
    id: str = Field(min_length=1, max_length=200)
class Details(Shared):
    title: Title = ""
    authors: Names = []
    series_index: Annotated[float | None, Number] = None
    genres: Names = []
    labels: Names = []
    characters: Names = []
    teams: Names = []
    arcs: Names = []
    isbn: Isbn = ""
    roles: Annotated[list[tuple[Person, Literal[CREATORS]]], Field(max_length=10_000)] = []
    description: Description = ""
    cover_page: int | None = None
    version: str = ""       # of the file the cover page was chosen from
    back: list[Literal[FIELDS]] = []        # to what was found
    matched: Source | None = None       # where these details are from, if they were looked up now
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
    matched: None = None
class Rows(BaseModel):
    rows: list[Row] = Field(min_length=1, max_length=100_000)
class Switch(BaseModel):
    on: bool
class Kind(BaseModel):
    kind: Literal["comic", "book", "magazine"]
class Magazines(BaseModel):
    comics: list[str] = Field(max_length=100_000)
    magazine: bool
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
    labels: NamesChange | None = None
    characters: NamesChange | None = None
    teams: NamesChange | None = None
    arcs: NamesChange | None = None
    number_from: Annotated[float | None, Number] = None     # in the order of the comics
class Forget(BaseModel):
    path: str | None        # without, all
class NewKey(BaseModel):
    name: Name
    admin: bool = False     # also manages the library, through the API
    days: Literal[30, 90, 365] | None = None        # without, never
    password: str = Field(max_length=1000)
class Often(BaseModel):
    hours: Literal[0, 1, 6, 12, 24, 168]
class LargestPage(BaseModel):
    megapixels: int = Field(ge=10, le=10_000)
