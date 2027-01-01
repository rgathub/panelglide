"""Keep the index in step with the library folder, which is only ever read."""
import hashlib
import json
import logging
import math
import os
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from html.parser import HTMLParser
from pathlib import Path

from . import __version__
from .access import rule
from .accounts import runs
from .archive import ArchiveError, read_comicinfo, there
from .codes import isbn, language
from .details import ABLE, CREATORS, FIELDS, NAMED, SCANNED, change, found as corrected, keep, look_again, no_author, write
from .epub import closed, is_one, look
from .libraries import MAIN, MARKER, Folders, is_text
from .lists import fill
from .shelves import composed
from .xmls import parsed

log = logging.getLogger(__name__)

DC = "{http://purl.org/dc/elements/1.1/}"
OPF = "{http://www.idpf.org/2007/opf}"
EDGE = 64 * 1024
COMICS = (".cbz", ".cbr")
EPUB = ".epub"
READERS = 4         # EPUBs that are looked at together
TOGETHER = 500      # and saved together
MAX_OPF = 5_000_000


def fingerprint(path, size):
    digest = hashlib.sha256(str(size).encode())
    with open(path, "rb") as f:
        digest.update(f.read(EDGE))
        f.seek(max(0, size - EDGE))
        digest.update(f.read(EDGE))
    return digest.hexdigest()


class _Text(HTMLParser):
    """Plain text of an HTML description, with blank lines between paragraphs."""
    BREAKS = {"p", "div", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "tr"}
    SKIP = {"script", "style"}

    def __init__(self):
        super().__init__()
        self.parts, self.skipping = [], 0

    def handle_starttag(self, tag, attrs):
        self.skipping += tag in self.SKIP
        if tag in self.BREAKS:
            self.parts.append("\0")

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skipping = max(0, self.skipping - 1)
        if tag in self.BREAKS:
            self.parts.append("\0")

    def handle_data(self, data):
        if not self.skipping:
            self.parts.append(data.replace("\0", ""))


MAX_HTML = 200_000      # of a description


def plain(html):
    html, parser = closed(html[:MAX_HTML]), _Text()
    try:
        parser.feed(html)
        parser.close()
    except AssertionError:  # Python before 3.13 stops at some malformed declarations
        return re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", html)).strip()
    blocks = (re.sub(r"\s+", " ", b).strip() for b in "".join(parser.parts).split("\0"))
    return "\n\n".join(filter(None, blocks))


def _timestamp(text):
    try:
        moment = datetime.fromisoformat(text)
        return moment.timestamp() if moment.year > 1970 else None
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def from_names(relative):
    """Title, series and number from 'Author/Title (12)/Series v03 - Author.cbz' style names."""
    path = Path(relative)
    title = re.sub(r"\s+", " ", path.stem.replace("_", " ")).strip()
    authors = path.parts[0] if len(path.parts) > 1 else ""
    if authors and title.endswith(f" - {authors}"):
        title = title[:-len(authors) - 3]
    # Calibre shortens file names but keeps more of the title in the folder
    folder = re.match(r"(.+) \(\d+\)$", path.parts[-2]) if len(path.parts) > 2 else None
    if folder:
        title = folder[1].replace("_", " ").strip()
    number = re.match(r"(.+?)[\s,:-]+(?:v|vol\.?|volume|#)\s*(\d+(?:\.\d+)?)\b", title, re.I)
    return {"title": title, "authors": authors, "series": number[1].strip() if number else "",
            "series_index": float(number[2]) if number else None, "direction": "ltr"}


AGES = {"everyone": 0, "g": 0, "earlychildhood": 0, "kidstoadults": 0, "everyone10": 10, "pg": 10, "teen": 13,
        "m": 17, "ma15": 17, "mature17": 17, "r18": 18, "x18": 18, "adultsonly18": 18}      # to the stricter side


def _stars(text, most):
    """A rating as stars, of 5. Nothing for 0, which files have for comics that nobody rated."""
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    return round(value * 5 / most, 1) or None if 0 < value <= most else None


COLUMN = "calibre:user_metadata"
MOST_COLUMNS, LONGEST = 30, 200
MOST_NAMES = 1000       # authors, tags and such of one title
MOST_LETTERS = 500      # of a title or a name, as in Edit details
MOST_EXACT = 2 ** 53        # beyond this a browser rounds
EXTRAS = ("published", "sorts", "own", "more")      # what is only shown, and never corrected


def _day(year, month, day):
    """The date as far as it is known, if that is more than the year."""
    if not re.fullmatch("0?[1-9]|1[0-2]", month or ""):
        return None
    try:
        return date(year, int(month), int(day)).isoformat()
    except (ValueError, OverflowError):
        return f"{year}-{int(month):02}"


def _guessed(name):
    """How a name sorts if nobody says it: by its last word."""
    words = name.split()
    return name if "," in name or len(words) < 2 else f"{words[-1]}, {' '.join(words[:-1])}"


def _text(value):
    """Short, and without halves of letters, which JSON can hold and nothing can store."""
    return value.strip()[:LONGEST].encode("utf-8", "replace").decode()


def _own(columns):
    """One's own columns of Calibre that a list can be filtered by, as {name: value}, from {its key: what Calibre notes}."""
    def told(value):
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            if not abs(value) <= MOST_EXACT:       # also not a number at all
                return None
            return int(value) if value == int(value) else value
        if isinstance(value, str):
            return _text(value)
        if isinstance(value, list):
            return list(dict.fromkeys(filter(None, (_text(v) for v in value[:100] if isinstance(v, str)))))
        return None

    found = {}
    for key, column in list(columns.items())[:MOST_COLUMNS]:
        if isinstance(column, dict) and column.get("datatype") in ("bool", "text", "enumeration", "int", "float"):
            value, name = told(column.get("#value#")), column.get("name")
            if value not in (None, "", []) or value is False:
                found[_text(name) if isinstance(name, str) and name.strip() else _text(key.lstrip("#"))] = value
    return found


def _json(text):
    try:
        return json.loads(text)
    except (TypeError, ValueError, RecursionError):
        return None


def _cut(name):
    return name.strip()[:MOST_LETTERS].strip()


def comicinfo(data):
    """The details in a ComicInfo.xml, only those it has. Empty when it is broken, or could be an attack."""
    try:
        root = parsed(data or b"")
    except ValueError:
        return {}
    if root.tag.rsplit("}", 1)[-1] != "ComicInfo":
        return {}
    values = {e.tag.rsplit("}", 1)[-1]: (e.text or "").strip() for e in root}

    def split(*names):
        return list(dict.fromkeys(_cut(p) for n in names for p in values.get(n, "").split(",") if p.strip()))[:MOST_NAMES]

    found = {}
    for key, name in (("title", "Title"), ("series", "Series"), ("publisher", "Publisher")):
        if values.get(name):
            found[key] = _cut(values[name])
    if "publisher" not in found and values.get("Imprint"):
        found["publisher"] = _cut(values["Imprint"])
    try:
        number = float(values.get("Number", ""))
        if math.isfinite(number):
            found["series_index"] = number
    except ValueError:
        pass
    if values.get("Summary"):
        found["description"] = plain(values["Summary"])
    if re.fullmatch(r"\d{4}", values.get("Year", "")) and int(values["Year"]) >= 1000:
        found["year"] = int(values["Year"])
        if day := _day(found["year"], values.get("Month"), values.get("Day") or "0"):
            found["published"] = day
    for key, name in zip(NAMED, ("Characters", "Teams", "StoryArc")):
        if names := split(name):
            found[key] = names
    numbers = [n.strip()[:20] for n in values.get("StoryArcNumber", "").split(",")]
    if any(numbers) and len(numbers) == len(values.get("StoryArc", "").split(",")):
        found["arc_numbers"] = {_cut(arc): n for arc, n in zip(values["StoryArc"].split(","), numbers) if arc.strip() and n}
    if code := language(values.get("LanguageISO")):
        found["language"] = code
    if number := isbn(values.get("GTIN")):
        found["isbn"] = number
    if re.fullmatch("[1-9][0-9]{0,4}", values.get("Count", "")):
        found["count"] = int(values["Count"])
    if web := next((a for a in values.get("Web", "").split() if re.match(r"https?://[^/\s]", a, re.I) and len(a) <= 2000), None):
        found["web"] = web
    if creators := split(*CREATORS):
        found["creators"] = creators
        found["roles"] = [[name, role] for role in CREATORS for name in split(role)]
    for key, name in (("genres", "Genre"), ("labels", "Tags")):
        if names := split(name):
            found[key] = names
    if (age := AGES.get(re.sub(r"[^a-z0-9]", "", values.get("AgeRating", "").lower()))) is not None:
        found["age"] = age
    if stars := _stars(values.get("CommunityRating"), 5):
        found["stars"] = stars
    if values.get("Manga") == "YesAndRightToLeft":
        found["direction"] = "rtl"
    for page in root.iter():
        if page.tag.rsplit("}", 1)[-1] == "Page" and "FrontCover" in (page.get("Type") or "").split():
            if re.fullmatch("[0-9]{1,6}", page.get("Image") or ""):
                found["cover_page"] = int(page.get("Image"))
            break
    return found


def metadata(path, relative, info=None, opf=True, inside=None):
    """What is known about a comic: from its ComicInfo.xml `info`, then the files Calibre wrote beside it, then what is `inside` an EPUB, then its name."""
    found, there = _calibre(path, relative, opf, inside or {})
    own, info = found["stars"], dict(info or {})
    unread = info.pop("unread", False) or found.pop("unread", False)
    found.update(info)
    if own:
        found["stars"] = own        # one's own in Calibre says more than that of a community
    found = {name: composed(value) for name, value in found.items()}
    found["from_folder"] = found["from_folder"] and "creators" not in info
    found["authors"] = ", ".join(found["creators"])
    found.setdefault("roles", [])
    # Without a metadata.opf, what it said before stays: None
    creators = set(found["creators"])
    sorts = {name: how for name, how in ((composed(name), how) for name, how in found.pop("sorted", {}).items()) if name in creators and how != _guessed(name)}
    more = {name: found.pop(name) for name in ("ids", "web", "count", "arc_numbers") if name in found}
    for name, value in (("sorts", sorts), ("own", found.pop("own", None)), ("more", more)):
        found[name] = composed(json.dumps(value, ensure_ascii=False)) if value else "" if there else None
    found["published"] = found["published"] or ("" if there else None)
    found["unread"] = unread
    return found


def _calibre(path, relative, opf, inside):
    found = from_names(relative)
    found.update(creators=[found["authors"]] if found["authors"] else [], genres=[], labels=[], description="", publisher="",
                 year=None, added=None, cover=0, cover_page=None, age=None, stars=None, language="", isbn="", published="", **{name: [] for name in NAMED})
    try:
        found["cover"] = path.with_name("cover.jpg").stat().st_mtime_ns // 1_000_000
    except (FileNotFoundError, NotADirectoryError):
        pass
    except OSError:
        found["unread"] = True
    beside = _opf(path.with_name("metadata.opf")) if opf else {}
    unread = beside.pop("unread", False) or found.pop("unread", False)
    known = _over(inside, beside)
    found["from_folder"] = bool(found["creators"]) and "creators" not in known
    found.update(known, unread=unread)
    return found, bool(beside)


def _over(inside, found):
    """What was `found`, and from `inside` the file what that does not say."""
    return {**inside, **{name: value for name, value in found.items() if value not in (None, "", []) or name not in inside}}


def described(store, path, relative, mark, opf=True):
    """The details of this file, what `kind` it is, and the number of chapters of a book."""
    epub = _epub(store, path, mark)
    book = epub["kind"] == "book"
    info = _info(store, path, mark)
    if book:        # its ComicInfo.xml is about a comic, but who may see it stays
        info = {name: value for name, value in info.items() if name in ("age", "unread")}
    found = metadata(path, relative, info, opf, epub["details"])
    return {**found, "kind": epub["kind"], "chapters": epub["chapters"] if book else 0}


def without_opf(store, path, comic):
    """What a scan will find about this comic once its metadata.opf is gone."""
    return described(store, path, comic["path"], comic["fingerprint"], opf=False)


def told(store, path, mark, opf):
    """What the files say themselves: the ComicInfo.xml in the comic, then this metadata.opf."""
    return {name: composed(value) for name, value in {**_over(_epub(store, path, mark)["details"], _opf(opf)), **_info(store, path, mark)}.items() if name != "unread"}


def _opf(opf):
    """The details in a metadata.opf, only those it has. `unread` if it is there but cannot be read now."""
    found = {}
    try:
        if opf.stat().st_size > MAX_OPF:
            return found
        return _package(parsed(opf.read_bytes()))
    except (FileNotFoundError, NotADirectoryError, ValueError):
        return found
    except OSError:
        return {"unread": True}


def _package(root):
    """The details in the package of a book, which is what a metadata.opf is."""
    found = {}

    def texts(tag, cut=_cut):
        return [cut(e.text) for e in root.iter(DC + tag) if e.text and e.text.strip()][:MOST_NAMES]

    metas = {e.get("name"): e.get("content") for e in root.iter(OPF + "meta")}
    if titles := texts("title"):
        found["title"] = titles[0]
    if creators := texts("creator"):
        creators = [c for c in creators if c != "Unknown"]  # what Calibre writes when there is none
        found["authors"], found["creators"] = ", ".join(creators), creators
    found["labels"] = list(dict.fromkeys(texts("subject")))     # Calibre calls them tags
    found["description"] = "\n\n".join(filter(None, map(plain, texts("description", str.strip)[:1])))
    found["publisher"] = next(iter(texts("publisher")), "")
    # Calibre writes the year 101 for an unknown date
    if (year := re.match(r"\d{4}", next(iter(texts("date")), ""))) and int(year[0]) >= 1000:
        found["year"] = int(year[0])
        day = re.match(r"\d{4}-(\d\d)-(\d\d)", texts("date")[0])
        if day and day.groups() != ("01", "01"):        # which stands for a year alone
            found["published"] = _day(found["year"], *day.groups()) or ""
    found["language"] = next(filter(None, map(language, texts("language"))), "")
    ids, found["isbn"] = {}, ""
    for e in root.iter(DC + "identifier"):
        text, scheme = (e.text or "").strip(), (e.get(OPF + "scheme") or "").strip().lower()
        if not scheme and (parts := re.match(r"(?:urn:)?([a-z][a-z0-9_-]*):(?!//)(.+)", text, re.I)):
            scheme, text = parts[1].lower(), parts[2].strip()
        found["isbn"] = found["isbn"] or (isbn(text) if scheme in ("", "isbn") else "")
        if text and scheme not in ("", "isbn", "calibre", "uuid") and len(ids) < MOST_COLUMNS:
            ids.setdefault(scheme[:LONGEST], text[:LONGEST])
    if ids:
        found["ids"] = ids
    creators = [(_cut(e.text), (e.get(OPF + "file-as") or "").strip()) for e in root.iter(DC + "creator") if e.text and e.text.strip()]
    if creators and creators[0][1]:       # Calibre writes that of all authors together at each
        together = creators[0][1].split(" & ")
        each = together if len(together) == len(creators) else [how for _, how in creators] if len(creators) == 1 or len({how for _, how in creators}) > 1 else []
        found["sorted"] = {name: how[:LONGEST] for (name, _), how in zip(creators, each) if how}
    columns = {name[len(COLUMN) + 1:]: _json(e.get("content")) for e in root.iter(OPF + "meta") if (name := e.get("name") or "").startswith(COLUMN + ":")}
    for e in root.iter(OPF + "meta"):
        if e.get("property") == COLUMN and isinstance(newer := _json(e.text), dict):
            columns.update(newer)
    if own := _own(columns):
        found["own"] = own
    found["added"] = _timestamp(metas.get("calibre:timestamp"))
    if stars := _stars(metas.get("calibre:rating"), 10):
        found["stars"] = stars
    if series := metas.get("calibre:series"):
        found["series"] = _cut(series)
        try:
            number = float(metas.get("calibre:series_index"))
            found["series_index"] = number if math.isfinite(number) else None
        except (TypeError, ValueError):
            found["series_index"] = None
    elif (series := next((e for e in root.iter(OPF + "meta") if e.get("property") == "belongs-to-collection" and (e.text or "").strip()), None)) is not None:
        found["series"], found["series_index"] = _cut(series.text), None
        of = f"#{series.get('id')}"
        for e in root.iter(OPF + "meta"):
            if e.get("property") == "group-position" and e.get("refines") == of and re.fullmatch(r"\s*\d{1,6}(\.\d+)?\s*", e.text or ""):
                found["series_index"] = float(e.text)
    if any("manga" in s.lower() for s in texts("subject")):
        found["direction"] = "rtl"
    return found


def inside(path):
    """What an EPUB is and says itself, as it is kept."""
    found = look(path, _package)
    if found["direction"] == "rtl":
        found["details"]["direction"] = "rtl"
    return found


PLAIN = {"kind": "comic", "chapters": 0, "details": {}, "epub": False}


def what(store, path, mark):
    """What this file is: its `kind`, the number of `chapters`, and whether it is an `epub`."""
    return _epub(store, path, mark)


def _epub(store, path, mark):
    """What this file is, with what a person said. Only opened if it was not before."""
    with store.db() as db:
        row = db.execute("SELECT found FROM epubs WHERE fingerprint=?", (mark,)).fetchone()
        said = db.execute("SELECT kind FROM epub_kinds WHERE fingerprint=?", (mark,)).fetchone()
    if row:
        found = json.loads(row[0])
    elif path.suffix.lower() == EPUB or path.suffix.lower() not in COMICS and is_one(path):      # an upload has no such name yet
        found = inside(path)
        with store.db() as db:
            _keep_epub(db, mark, found)
    else:
        return PLAIN
    return {**found, "epub": True, "kind": said[0] if said and found["kind"] != "locked" else found["kind"]}


def _keep_epub(db, mark, found):
    db.execute("INSERT OR REPLACE INTO epubs VALUES (?,?,?)", (mark, found["kind"], json.dumps(found)))


def _look_at(store, files):
    """Look at these new and changed EPUBs, several at a time, as there can be thousands. Returns the fingerprint of each that could be read."""
    marks, looked = {}, []

    def one(file):
        path, size = file
        try:
            mark = fingerprint(path, size)
            with store.db() as db:
                known = db.execute("SELECT 1 FROM epubs WHERE fingerprint=?", (mark,)).fetchone()
            return path, mark, None if known else inside(path)
        except ArchiveError:
            return path, mark, None     # the scan says why
        except OSError:
            return path, None, None

    def save():
        with store.db() as db:
            for mark, found in looked:
                _keep_epub(db, mark, found)
        looked.clear()

    with ThreadPoolExecutor(READERS) as pool:
        for path, mark, found in pool.map(one, files):
            if mark:
                marks[path] = mark
            if found:
                looked.append((mark, found))
                if len(looked) >= TOGETHER:
                    save()
    save()
    return marks


def _set_kind(db, comic_id, entry, before):
    """A book has nothing to find, so it is done. What was a book, or a comic, `before` begins anew: a place in one means nothing in the other."""
    if before and before["kind"] != entry["kind"]:
        db.execute("UPDATE comics SET state='queued', attempts=0, error='', pages_done=0, page_count=0, unsure_pages=0, splits=NULL, finder=NULL, cover_page=NULL WHERE id=?", (comic_id,))
        db.execute("UPDATE progress SET page=0, panel=0, share=NULL, upto=NULL WHERE comic_id=?", (comic_id,))
        db.execute("DELETE FROM bookmarks WHERE comic_id=?", (comic_id,))
        db.execute("DELETE FROM highlights WHERE comic_id=?", (comic_id,))
        db.execute("DELETE FROM settings WHERE key='later:' || ?", (comic_id,))
    db.execute(f"UPDATE comics SET magazine=0 WHERE id=? AND magazine=1 AND NOT ({ABLE})", (comic_id,))
    # So is the file that took its place. Not from `before`, as the admin can have said it while the file was read
    now = db.execute("SELECT size, fingerprint, magazine FROM comics WHERE id=?", (comic_id,)).fetchone()
    if now["magazine"] and db.execute("INSERT OR IGNORE INTO magazines VALUES (?)", (now["fingerprint"],)).rowcount:
        db.execute(f"UPDATE comics SET magazine=1 WHERE {ABLE} AND size=? AND fingerprint=?", (now["size"], now["fingerprint"]))      # so are its copies, as when the admin says it
    # The file it had counts only as long as another title has it, or it would be a magazine with that one again after the admin said no
    if before and before["fingerprint"] != now["fingerprint"]:
        db.execute("DELETE FROM magazines WHERE fingerprint=?1 AND NOT EXISTS (SELECT 1 FROM comics WHERE size=?2 AND fingerprint=?1 AND magazine=1)", (before["fingerprint"], before["size"]))
    db.execute(f"UPDATE comics SET magazine=1 WHERE id=? AND {ABLE} AND fingerprint IN (SELECT fingerprint FROM magazines)", (comic_id,))
    if entry["kind"] == "book":
        db.execute("UPDATE comics SET state='done', error='', page_count=?, pages_done=0, unsure_pages=0, splits=NULL, finder=NULL WHERE id=?", (entry["chapters"], comic_id))


AGAIN = 6 * 3600       # seconds until a file whose details could not be read is opened again, as the computer can only have been busy


def _info(store, path, mark):
    """The ComicInfo.xml details of this file. The archive is only opened for a file not seen before, or changed."""
    with store.db() as db:
        row = db.execute("SELECT found FROM comic_info WHERE fingerprint=?", (mark,)).fetchone()
    if row:
        return json.loads(row[0])
    left = time.monotonic() < store.unreadable.get(mark, 0)
    try:
        if left:
            raise ArchiveError
        found = comicinfo(read_comicinfo(path))
    except (ArchiveError, OSError) as e:
        if not left:
            log.warning("no ComicInfo.xml read from %s: %s", path.name, str(e) or type(e.__cause__ or e).__name__)
            if isinstance(e, ArchiveError) and there(path):     # damaged, which can take a minute to find out. A share that is away is tried again by the next scan
                store.unreadable[mark] = time.monotonic() + AGAIN
        with store.db() as db:      # not kept, so it is tried again. Until then its age rating stays, as that decides who sees it
            age = db.execute("SELECT max(age) FROM comics WHERE fingerprint=?", (mark,)).fetchone()[0]
        return {"unread": True} if age is None else {"unread": True, "age": age}
    with store.db() as db:
        db.execute("INSERT OR REPLACE INTO comic_info VALUES (?,?)", (mark, json.dumps(found)))
    return found


DETAILS = "title=:title, authors=:authors, series=:series, series_index=:series_index, " \
          "description=:description, publisher=:publisher, year=:year, cover=:cover, age=:age, stars=:stars, added=coalesce(:added, added), kind=:kind, language=:language, isbn=:isbn, " \
          "published=coalesce(:published, published), sorts=coalesce(:sorts, sorts), own=coalesce(:own, own), more=coalesce(:more, more)"


def _values(entry):
    return {k: v for k, v in entry.items() if not isinstance(v, list)}


def _save_lists(db, comic_id, entry):
    write(db, comic_id, "genres", entry["genres"])
    write(db, comic_id, "labels", entry["labels"])
    write(db, comic_id, "authors", entry["creators"])
    write(db, comic_id, "roles", entry.get("roles", ()))
    for name in NAMED:
        write(db, comic_id, name, entry[name])


def reclassify(store, folders, comic, kind):
    """A person says that this EPUB is a comic, or a book. The list has it so at once."""
    path = folders.path(comic)
    store.say_kind([comic["fingerprint"]], kind)
    entry = described(store, path, comic["path"], comic["fingerprint"])
    with store.db() as db:
        db.execute("BEGIN IMMEDIATE")
        now = db.execute("SELECT * FROM comics WHERE id=?", (comic["id"],)).fetchone()
        if now["fingerprint"] == comic["fingerprint"]:
            db.execute("UPDATE comics SET kind=? WHERE id=?", (entry["kind"], comic["id"]))
            _set_kind(db, comic["id"], entry, now)


class LibraryUnavailable(Exception):
    pass


IGNORE = ".ignore"      # a folder with this file is skipped, with all that is in it. Not the library itself


def ignored(root, folder):
    """Whether a scan of the library in `root` skips this folder in it."""
    return any((f / IGNORE).is_file() for f in (folder, *folder.parents) if f != root and f.is_relative_to(root))


def _is_text(folder, name):
    if is_text(name):
        return True
    log.warning("skipped %a: its name is not UTF-8. Rename it", os.path.join(folder, name))
    return False


def _walk(root, skipped, moved):
    """The comics and EPUBs in this folder, and whether each is an EPUB of a comic that is there too. Notes in `skipped` the
    folders that were left out, and in `moved` those that went away meanwhile."""
    def failed(error):
        folder = Path(error.filename or root)
        if isinstance(error, FileNotFoundError) and folder != root and root.is_dir():
            return moved.append(folder)
        name = folder.relative_to(root).as_posix() if folder.is_relative_to(root) and folder != root else "of this library"
        raise LibraryUnavailable(f"The folder {name} cannot be read: {error.strerror or error}. Nothing was changed")

    for folder, names, files in os.walk(root, onerror=failed):
        if IGNORE in files and Path(folder) != root:
            names.clear()
            skipped.append(folder)
            continue
        names[:] = sorted(n for n in names if not n.startswith(".") and _is_text(folder, n))
        files = sorted(n for n in files if n.lower().endswith((*COMICS, EPUB)) and not n.startswith(".") and _is_text(folder, n))
        comics = {Path(n).stem.lower() for n in files if n.lower().endswith(COMICS)}
        for name in files:
            yield Path(folder) / name, name.lower().endswith(EPUB) and Path(name).stem.lower() in comics


def _elsewhere(store, folders, library, same, known=lambda comic: True):
    """The comic with this size and fingerprint that was in another library, and whether its file has surely left it.

    Where that library is empty or not there, nobody can tell a moved file from a copy, until the admin removes it."""
    with store.db() as db:
        rows = db.execute("SELECT c.*, l.folder, l.removed FROM comics c JOIN libraries l ON l.id=c.library "
                          "WHERE c.library<>? AND c.size=? AND c.fingerprint=?", (library, *same)).fetchall()
    rows = [r for r in rows if known(r) and not folders.path(r).exists()]
    for r in rows:
        if r["missing"] or r["removed"] or folders.there(r["folder"]):
            return r, True
    return (rows[0], False) if rows else (None, False)


def _take_twins(db, comic_id, before):
    """What was read of the same file in other libraries that were removed comes along: before version 9, a folder could be
    a library of its own and also a folder of the whole mount, so one file could be two comics."""
    twins = [r[0] for r in db.execute(
        "SELECT c.id FROM comics c JOIN libraries l ON l.id=c.library WHERE l.removed=1 AND (l.folder='' OR l.folder LIKE '/%') "
        "AND c.id<>? AND c.size=? AND c.fingerprint=?",       # only libraries from before version 9: others are copies
        (comic_id, before["size"], before["fingerprint"]))]
    for twin in twins:
        db.execute("INSERT INTO progress (user_id, comic_id, page, updated, panel, share, upto, started, finished) "
                   "SELECT user_id, ?, page, updated, panel, share, upto, started, finished FROM progress WHERE comic_id=? "
                   "AND true ON CONFLICT (user_id, comic_id) DO UPDATE SET page=excluded.page, updated=excluded.updated, "
                   "panel=excluded.panel, share=excluded.share, upto=excluded.upto, started=min(coalesce(started, excluded.started), coalesce(excluded.started, started)), "
                   "finished=coalesce(excluded.finished, finished) WHERE excluded.updated > progress.updated", (comic_id, twin))
        db.execute("INSERT INTO reading (user_id, comic_id, day, seconds, pages) SELECT user_id, ?, day, seconds, pages FROM reading WHERE comic_id=? AND true "
                   "ON CONFLICT (user_id, comic_id, day) DO UPDATE SET seconds=seconds+excluded.seconds, pages=pages+excluded.pages",
                   (comic_id, twin))
        # The stricter of the two
        db.execute("UPDATE comics SET age_set=max(coalesce(age_set, t.set_), coalesce(t.set_, age_set)) FROM (SELECT age_set AS set_ FROM comics WHERE id=?) t "
                   "WHERE id=?", (twin, comic_id))
        for table in ("finishes", "tagged", "collection_comics", "hidden", "bookmarks", "highlights", "ratings", "made_contents"):
            db.execute(f"UPDATE OR IGNORE {table} SET comic_id=? WHERE comic_id=?", (comic_id, twin))
        for table in ("progress", "reading", "finishes", "tagged", "collection_comics", "hidden", "bookmarks", "highlights", "ratings", "made_contents"):
            db.execute(f"DELETE FROM {table} WHERE comic_id=?", (twin,))


def _place(store, library, entry, before, stale=None, after=lambda db, comic_id: None):
    """Add a file that is not known yet, or move the comic `before` to it. Returns its id, and whether that was needed.

    With `stale`, this file was uploaded and just took its name, so any other comic there is gone. So are those with these ids, even if
    they are the same file. `after` is called before all this is saved, so that it is saved with it or not at all."""
    with store.db() as db:
        db.execute("BEGIN IMMEDIATE")
        return _put(db, library, entry, before, stale, after)


def _put(db, library, entry, before, stale=None, after=lambda db, comic_id: None):
    """What `_place` does, in a transaction that can have more of them."""
    comic_id = before["id"] if before else uuid.uuid4().hex
    there = db.execute("SELECT id, missing, size, fingerprint FROM comics WHERE library=? AND path=?", (library, entry["path"])).fetchone()
    other = stale is not None and there and there["id"] != comic_id and (
        there["id"] in stale or (there["size"], there["fingerprint"]) != (entry["size"], entry["fingerprint"]))
    if there and not there["missing"] and not other:    # an upload or another scan was faster
        if stale is not None:
            db.execute("UPDATE comics SET uploaded=1 WHERE id=?", (there["id"],))
            after(db, there["id"])
        return there["id"], False
    if there and there["id"] != comic_id:   # one that is gone leaves its name to this one
        db.execute("UPDATE comics SET path='.gone/' || id || '/' || path, missing=max(missing, 1) WHERE id=?", (there["id"],))
    entry = keep(db, comic_id, entry, library)
    values = {**_values(entry), "id": comic_id, "library": library, "uploaded": stale is not None}
    if before and before["library"] != library:
        # Who could see the whole mount before version 9 may see its folders. Not who had another library that was removed: this one can hold much more
        db.execute("INSERT OR IGNORE INTO user_libraries SELECT u.user_id, ? FROM user_libraries u JOIN libraries l "
                   "ON l.id=u.library_id WHERE l.id=? AND l.removed=1 AND (l.folder='' OR l.folder LIKE '/%')", (library, before["library"]))
    if before and before["library"] != library:
        _take_twins(db, comic_id, before)
    if before:
        db.execute(f"UPDATE comics SET library=:library, path=:path, mtime=:mtime, {DETAILS}, uploaded=:uploaded, missing=0 WHERE id=:id", values)
        _set_kind(db, comic_id, entry, before)
    else:
        db.execute("INSERT INTO comics (id, library, path, size, mtime, fingerprint, title, authors, series, "
                   "series_index, direction, added, description, publisher, year, cover, cover_page, age, stars, uploaded, kind, language, isbn, published, sorts, own, more) VALUES (:id, :library, "
                   ":path, :size, :mtime, :fingerprint, :title, :authors, :series, :series_index, :direction, "
                   ":added, :description, :publisher, :year, :cover, :cover_page, :age, :stars, :uploaded, :kind, :language, :isbn, coalesce(:published, ''), coalesce(:sorts, ''), coalesce(:own, ''), coalesce(:more, ''))",
                   {**values, "added": values["added"] or time.time()})
        _set_kind(db, comic_id, entry, None)
        # The admin rated this same file before, as another copy or one that was deleted
        db.execute("UPDATE comics SET age_set=(SELECT max(age_set) FROM comics WHERE size=:size AND fingerprint=:fingerprint) WHERE id=:id", values)
        if stale is None:       # nor does it lose its tags, such as one from the trash whose file was sent again. An upload would tell of a hidden copy
            db.execute("INSERT OR IGNORE INTO tagged (tag_id, comic_id) SELECT t.tag_id, :id FROM tagged t JOIN comics c ON c.id=t.comic_id "
                       "WHERE c.size=:size AND c.fingerprint=:fingerprint AND c.library=:library", values)
    _save_lists(db, comic_id, entry)
    look_again(db, comic_id)
    after(db, comic_id)
    return comic_id, True


def add(store, folders, library, relative, user, stale=(), named=None, sent=None):
    """Add one file that was just put in a library, without a scan. Returns its id.

    It can be a comic that was missing or deleted, which then comes back with all it had. Not one that is
    hidden from this user: it would give them its details, or tell them that there is something hidden.
    `named` is the name it was sent with, if it had to get another: its details come from that one.
    `sent` are details that came with it: `values`, which of them are `guessed`, and the sums of the files `beside` it."""
    allowed, values = ("1", []) if runs(user) else rule(user, deleted=True)
    with store.db() as db:
        root = folders.root(db.execute("SELECT folder FROM libraries WHERE id=?", (library,)).fetchone()[0])
        path = root / relative
        stat = path.stat()
        same = stat.st_size, fingerprint(path, stat.st_size)
        known = {r["id"] for r in db.execute(f"SELECT c.id FROM comics c WHERE c.size=? AND c.fingerprint=? AND {allowed}", (*same, *values))}
        gone = db.execute("SELECT * FROM comics WHERE library=? AND size=? AND fingerprint=? ORDER BY path<>?",
                          (library, *same, relative)).fetchall()
    entry = {"path": relative, "size": same[0], "mtime": int(stat.st_mtime), "fingerprint": same[1], **described(store, path, named or relative, same[1])}
    before = next((r for r in gone if r["id"] in known and (r["path"] == relative or not (root / r["path"]).exists())), None)
    if not before:
        before, left = _elsewhere(store, folders, library, same, lambda r: r["id"] in known)
        if not left:
            before = None       # its library is not there now, so nobody can tell whether it moved
    after = lambda db, comic_id: None
    if sent:
        if entry["from_folder"]:
            entry = no_author(entry)
        # A scan can have seen this file a moment ago. That is no comic from before
        back = before and not (before["library"] == library and before["path"] == relative and before["id"] not in stale)
        trusted = not back or runs(user) or bool(user["edit"])
        known = told(store, path, same[1], path.with_name("metadata.opf"))
        after = lambda db, comic_id: _keep_details(db, comic_id, known, sent, trusted)
    comic_id = _place(store, library, entry, before, stale, after)[0]
    if named:
        _keep_sent(store, comic_id, described(store, path, relative, same[1]), entry)
    fill(store)
    return comic_id


def _keep_details(db, comic_id, known, sent, trusted):
    """Save details that came with an upload as corrections. Guesses only where neither the files nor a correction say anything.

    All count as guesses for a comic that came back, if this user may not edit."""
    fixed, values = corrected(db, comic_id), {}
    for field, value in sent["values"].items():
        if trusted and field not in sent["guessed"] or field not in fixed and unknown(known, field):
            values[field] = value
    change(db, comic_id, values)
    db.execute("DELETE FROM beside WHERE comic_id=?", (comic_id,))
    db.executemany("INSERT INTO beside VALUES (?,?,?)", [(comic_id, *each) for each in sent["beside"].items()])


def unknown(known, field):
    return known.get(SCANNED.get(field, field)) in (None, "", [])


def _keep_sent(store, comic_id, on_disk, sent):
    """Details that came from the name it was sent with stay through scans, as corrections: the name on disk,
    such as "Name (2)", would tell that there is another file, which the uploader may not see."""
    with store.db() as db:
        for field in FIELDS:
            key = SCANNED.get(field, field)
            if on_disk[key] != sent[key]:
                db.execute("INSERT OR IGNORE INTO corrected VALUES (?,?,?)", (comic_id, field, json.dumps(on_disk[key])))


def _wait(db, comic_id):
    """The panels of this comic are not looked for until someone asks for it."""
    db.execute("INSERT OR REPLACE INTO settings SELECT 'later:' || id, 'true' FROM comics WHERE id=? AND kind='comic' AND state='queued'", (comic_id,))


def _seen(path, relative, mark, kind):
    """All that the details of this file come from. While that is the same, a scan does not read them again. None if it cannot be told now.

    What people change is not among it: corrections are kept as they are, and after another change `look_again` asks for a new look."""
    def stat(name):
        try:
            found = path.with_name(name).stat()
        except (FileNotFoundError, NotADirectoryError):
            return None
        return found.st_size, found.st_mtime_ns, found.st_ctime_ns     # the last one also tells of a change that kept the date
    try:
        return [__version__, relative, mark, kind, stat("metadata.opf"), stat("cover.jpg")]
    except OSError:
        return None


def _mark(seen, uploaded):
    return json.dumps([*seen, uploaded])       # an upload has no author from its folder


def _note(db, comic_id, seen, uploaded, entry):
    """Remember what the details came from, unless some of it could not be read."""
    if seen and not entry["unread"]:
        db.execute("INSERT OR REPLACE INTO looked VALUES (?,?)", (comic_id, _mark(seen, uploaded)))
    else:
        look_again(db, comic_id)


def _update(db, old, entry, seen, panels):
    """Save what a scan found of a title that it knew. Returns whether it is another file."""
    mark, mtime = entry["fingerprint"], entry["mtime"]
    now = db.execute("SELECT path, missing, state, uploaded, kind FROM comics WHERE id=?", (old["id"],)).fetchone()
    if now["path"] != entry["path"] or now["missing"] == 2 != old["missing"] or now["kind"] != old["kind"]:
        return False    # an upload took its name, it was deleted, or someone said that it is a book or a comic meanwhile
    entry = keep(db, old["id"], entry)
    if old["fingerprint"] != mark:      # what was known without a metadata.opf was about another file
        entry.update({name: entry[name] or "" for name in EXTRAS})
    elif entry["own"] is None and entry["more"]:        # nor is there one now: the numbers of other sites that it told stay
        ids = (_json(db.execute("SELECT more FROM comics WHERE id=?", (old["id"],)).fetchone()[0]) or {}).get("ids")
        if ids:
            entry["more"] = json.dumps({"ids": ids, **_json(entry["more"])}, ensure_ascii=False)
    # Another file, or one that came back, was put there by someone, so it is not ours to delete
    db.execute("UPDATE comics SET uploaded=0 WHERE id=? AND (missing<>0 OR fingerprint<>? OR mtime<>?)", (old["id"], mark, mtime))
    db.execute(f"UPDATE comics SET size=:size, mtime=:mtime, fingerprint=:fingerprint, {DETAILS}, missing=0 "
               "WHERE id=:id", {**_values(entry), "id": old["id"]})
    _save_lists(db, old["id"], entry)
    _set_kind(db, old["id"], entry, old)
    if old["fingerprint"] != mark:
        # The stricter of what the admin said about this title, and about this file at another place
        db.execute("UPDATE comics SET age_set=(SELECT max(age_set) FROM comics WHERE id=:id OR size=:size AND fingerprint=:mark) WHERE id=:id",
                   {"id": old["id"], "size": entry["size"], "mark": mark})
        db.execute("UPDATE comics SET state='queued', attempts=0, error='', pages_done=0, page_count=0, priority=max(priority, 0), cover_page=? "
                   "WHERE id=? AND kind='comic'", (entry["cover_page"], old["id"]))
    # One that was in line stays there, unless its file was gone
    if not panels and (old["missing"] or now["state"] in ("done", "failed")):
        _wait(db, old["id"])
    _note(db, old["id"], seen, now["uploaded"], entry)
    return old["fingerprint"] != mark


def scan(store, folders, library=MAIN, panels=True):
    """Looks through one library. Returns counts of what changed. Without `panels`, those of what is new or changed wait, see `Store.claim`."""
    key, folders = library, Folders.of(folders)
    with store.db() as db:
        folder = db.execute("SELECT folder FROM libraries WHERE id=?", (key,)).fetchone()[0]
    library = folders.root(folder)
    if not library.is_dir():
        raise LibraryUnavailable("The library folder is not there")
    counts = dict.fromkeys(("added", "changed", "moved", "missing"), 0)
    with store.db() as db:
        known = {r["path"]: r for r in db.execute("SELECT * FROM comics WHERE library=?", (key,))}
        out = {r["path"]: r for r in db.execute("SELECT * FROM left_out WHERE library=?", (key,))}
        kinds = {**dict(db.execute("SELECT fingerprint, kind FROM epubs").fetchall()), **dict(db.execute(
            "SELECT k.fingerprint, k.kind FROM epub_kinds k JOIN epubs e ON e.fingerprint=k.fingerprint WHERE e.kind<>'locked'").fetchall())}
        said = {r[0] for r in db.execute("SELECT fingerprint FROM epub_kinds")}
        looked = dict(db.execute("SELECT k.comic_id, k.mark FROM looked k JOIN comics c ON c.id=k.comic_id WHERE c.library=?", (key,)).fetchall())
    found, new, skipped, moved, left = set(), [], [], [], []

    def same_as(row, size, mtime):
        return row and (row["size"], row["mtime"]) == (size, mtime)

    files, unseen = list(_walk(library, skipped, moved)), []
    for path, _ in files:
        if path.suffix.lower() == EPUB:
            relative = path.relative_to(library).as_posix()
            try:
                stat = path.stat()
            except OSError:
                continue
            size, mtime = stat.st_size, int(stat.st_mtime)
            if size and not any(same_as(rows.get(relative), size, mtime) and rows[relative]["fingerprint"] in kinds for rows in (known, out)):
                unseen.append((path, size))
    marks, ready = _look_at(store, unseen), []

    def save():
        """Many together, as each transaction waits for the disk."""
        with store.db() as db:
            db.execute("BEGIN IMMEDIATE")   # nobody corrects them meanwhile
            counts["changed"] += sum(_update(db, *each, panels) for each in ready)
        ready.clear()

    def look(path, twin):
        relative = path.relative_to(library).as_posix()
        if (key, relative) in store.arriving:       # an upload that is being added, with what its user may do
            found.add(relative)
            return
        old = known.get(relative)
        try:
            stat = path.stat()
            size, mtime = stat.st_size, int(stat.st_mtime)
            if old and old["missing"] != 2 and same_as(old, size, mtime):
                mark = old["fingerprint"]
            elif same_as(out.get(relative), size, mtime):
                mark = out[relative]["fingerprint"]
            else:
                mark = marks.get(path) or fingerprint(path, size)
        except OSError as e:
            if isinstance(e, FileNotFoundError) and not path.is_symlink():      # a link to nothing stays one
                moved.append(path)
            elif relative in known:
                found.add(relative)
            log.warning("skipped %s: %s", relative, e)
            return
        if not size:
            found.add(relative)
            return      # an upload takes its name just before its file is there
        kind = None
        if path.suffix.lower() == EPUB:
            kind = kinds.get(mark)
            try:
                kind = kind or _epub(store, path, mark)["kind"]
            except FileNotFoundError:
                moved.append(path)
                return
            except (ArchiveError, OSError) as e:
                log.warning("cannot read %s: %s", relative, e)
                kind = "broken"
            if kind == "comic" and twin and mark not in said:      # the CBZ or CBR of it is in the list. A book of that name, whatever it is called later, is not it
                kind = "twin"
            if kind in ("locked", "broken", "twin"):
                left.append((key, relative, size, mtime, mark, kind))
                if kind == "twin" or kind == "broken" and old:
                    found.add(relative)     # as a CBZ that is damaged stays too
                if kind == "twin" and old and old["missing"] != 2:
                    with store.db() as db:
                        db.execute("UPDATE comics SET missing=2, uploaded=0 WHERE id=? AND path=?", (old["id"], relative))
                return
        found.add(relative)
        seen = _seen(path, relative, mark, kind)        # before it is read, so that a change meanwhile is seen the next time
        if seen and old and not old["missing"] and same_as(old, size, mtime) and looked.get(old["id"]) == _mark(seen, old["uploaded"]):
            return
        entry = {"path": relative, "size": size, "mtime": mtime, "fingerprint": mark, **described(store, path, relative, mark)}
        if not old or (old["missing"] == 2 and old["fingerprint"] != mark):     # another file than the one that was deleted
            new.append((entry, seen))
            return
        ready.append((old, entry, seen))

    try:
        for path, twin in files:
            look(path, twin)
            if len(ready) >= TOGETHER:
                save()
    finally:        # what was read before an error counts
        save()
    with store.db() as db:
        db.execute("DELETE FROM left_out WHERE library=?", (key,))
        db.executemany("INSERT INTO left_out VALUES (?,?,?,?,?,?)", left)
    # With the marker the folder is there. But others inside it, with files of the owner, can be mounted one by one
    # Only where every comic was in a skipped folder is it no surprise that there are none
    lost = not skipped or any(not r["missing"] and not any((library / p).is_relative_to(s) for s in skipped) for p, r in known.items())
    if known and not found and lost and not ((library / MARKER).exists() and
                                    all(r["uploaded"] for r in known.values() if not r["missing"])):
        raise LibraryUnavailable("The library folder is empty, so nothing was changed. Is it mounted?")
    gone = [r for p, r in known.items() if p not in found]
    held, taken, ready = [], set(), []

    def place():
        with store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            for entry, seen, before, waits in ready:
                now = before and db.execute("SELECT library, path, missing FROM comics WHERE id=?", (before["id"],)).fetchone()
                if now and not now["missing"] and (now["library"], now["path"]) != (before["library"], before["path"]):
                    before, waits = None, not panels        # an upload of the same file took it meanwhile
                comic_id, needed = _put(db, key, entry, before, after=_wait if waits else lambda db, comic_id: None)
                if needed:
                    counts["moved" if before else "added"] += 1
                    _note(db, comic_id, seen, before["uploaded"] if before else 0, entry)
        ready.clear()

    for entry, seen in new:
        if not (library / entry["path"]).exists():
            continue    # deleted meanwhile
        same = (entry["size"], entry["fingerprint"])
        before = next((r for r in gone if (r["size"], r["fingerprint"]) == same), None)
        if not before:
            before, left = _elsewhere(store, folders, key, same, lambda r: r["id"] not in taken)
            if before and not left:
                held.append(before["library"])
                continue
        if before:
            gone = [r for r in gone if r["id"] != before["id"]]
            taken.add(before["id"])
        # One that was in line and only moved stays there
        waits = not panels and (not before or before["missing"] or before["kind"] != entry["kind"])
        ready.append((entry, seen, before, waits))
        if len(ready) >= TOGETHER:
            place()
    place()
    with store.db() as db:
        db.execute("DELETE FROM comic_info WHERE fingerprint NOT IN (SELECT fingerprint FROM comics)")
        db.execute("DELETE FROM made_contents WHERE NOT EXISTS (SELECT 1 FROM comics c WHERE c.id=made_contents.comic_id AND c.fingerprint=made_contents.fingerprint)")
        db.execute("DELETE FROM epubs WHERE fingerprint NOT IN (SELECT fingerprint FROM comics) AND fingerprint NOT IN (SELECT fingerprint FROM left_out)")
        for r in gone if not moved else ():     # else it can be where this scan had already looked
            counts["missing"] += not r["missing"]
            # Not one that was deleted, or that moved or came back since this scan began
            db.execute("UPDATE comics SET missing=1, uploaded=0 WHERE id=? AND library=? AND path=? AND missing=0 AND ?=0",
                       (r["id"], key, r["path"], r["missing"]))
        if held:
            names = " and ".join(db.execute("SELECT name FROM libraries WHERE id=?", (k,)).fetchone()[0] for k in dict.fromkeys(held))
    store.set(f"skipped:{key}", len(skipped))
    fill(store)
    if held:
        raise LibraryUnavailable(f"{len(held)} files were not added: they belong to {names}, whose folder is empty or not there. "
                                 f"If you moved them here, remove {names} and they come over with all they had")
    if moved:
        raise LibraryUnavailable("Files were moved while this library was scanned, so some may not be found yet. Look again once the moving is done")
    return counts
