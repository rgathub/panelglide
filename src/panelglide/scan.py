"""Keep the index in step with the library folder, which is only ever read."""
import hashlib
import json
import os
import math
import re
import time
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from xml.parsers import expat

from .access import rule
from .archive import ArchiveError, read_comicinfo
from .accounts import ADMIN
from .details import CREATORS, FIELDS, SCANNED, change, found as corrected, keep, no_author, write
from .libraries import MAIN, MARKER, Folders
from .shelves import composed

DC = "{http://purl.org/dc/elements/1.1/}"
OPF = "{http://www.idpf.org/2007/opf}"
EDGE = 64 * 1024
MAX_OPF = 5_000_000
MAX_NAMESPACE = 100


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


def plain(html):
    parser = _Text()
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


def parsed(data):
    """The root of this XML. ValueError if it is broken, or has a DOCTYPE
    or a long namespace: with these a small file can use up the memory."""
    def refuse(*_):
        raise ValueError("a DOCTYPE is not read")
    def namespace(_, uri):
        if len(uri or "") > MAX_NAMESPACE:       # repeated in the name of every element
            raise ValueError("a namespace is too long")
    check = expat.ParserCreate(namespace_separator="}")        # looking for the text is not enough: the file can be in UTF-16
    check.StartDoctypeDeclHandler = refuse
    check.StartNamespaceDeclHandler = namespace
    try:
        check.Parse(data, True)
        return ET.fromstring(data)
    except (ET.ParseError, expat.ExpatError, LookupError) as e:
        raise ValueError(str(e)) from e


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
        return list(dict.fromkeys(p.strip() for n in names for p in values.get(n, "").split(",") if p.strip()))

    found = {}
    for key, name in (("title", "Title"), ("series", "Series"), ("publisher", "Publisher")):
        if values.get(name):
            found[key] = values[name]
    if "publisher" not in found and values.get("Imprint"):
        found["publisher"] = values["Imprint"]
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
    if creators := split(*CREATORS):
        found["creators"] = creators
        found["roles"] = [[name, role] for role in CREATORS for name in split(role)]
    if tags := split("Genre", "Tags"):
        found["tags"] = tags
    if (age := AGES.get(re.sub(r"[^a-z0-9]", "", values.get("AgeRating", "").lower()))) is not None:
        found["age"] = age
    if values.get("Manga") == "YesAndRightToLeft":
        found["direction"] = "rtl"
    for page in root.iter():
        if page.tag.rsplit("}", 1)[-1] == "Page" and "FrontCover" in (page.get("Type") or "").split():
            if re.fullmatch("[0-9]{1,6}", page.get("Image") or ""):
                found["cover_page"] = int(page.get("Image"))
            break
    return found


def metadata(path, relative, info=None, opf=True):
    """What is known about a comic: from its ComicInfo.xml `info`, then the files Calibre wrote beside it, then its name."""
    found = _calibre(path, relative, opf)
    found.update(info or {})
    found = {name: composed(value) for name, value in found.items()}
    found["from_folder"] = found["from_folder"] and "creators" not in (info or {})
    found["authors"] = ", ".join(found["creators"])
    found.setdefault("roles", [])
    return found


def _calibre(path, relative, opf):
    found = from_names(relative)
    found.update(creators=[found["authors"]] if found["authors"] else [], tags=[], description="", publisher="",
                 year=None, added=None, cover=0, cover_page=None, age=None)
    try:
        found["cover"] = path.with_name("cover.jpg").stat().st_mtime_ns // 1_000_000
    except OSError:
        pass
    known = _opf(path.with_name("metadata.opf")) if opf else {}
    found["from_folder"] = bool(found["creators"]) and "creators" not in known
    found.update(known)
    return found


def without_opf(store, path, comic):
    """What a scan will find about this comic once its metadata.opf is gone."""
    return metadata(path, comic["path"], _info(store, path, comic["fingerprint"]), opf=False)


def told(store, path, mark, opf):
    """What the files say themselves: the ComicInfo.xml in the comic, then this metadata.opf."""
    return {name: composed(value) for name, value in {**_opf(opf), **_info(store, path, mark)}.items()}


def _opf(opf):
    """The details in a metadata.opf, only those it has."""
    found = {}
    try:
        if opf.stat().st_size > MAX_OPF:
            return found
        root = parsed(opf.read_bytes())
    except (OSError, ValueError):
        return found

    def texts(tag):
        return [e.text.strip() for e in root.iter(DC + tag) if e.text and e.text.strip()]

    metas = {e.get("name"): e.get("content") for e in root.iter(OPF + "meta")}
    if titles := texts("title"):
        found["title"] = titles[0]
    if creators := texts("creator"):
        creators = [c for c in creators if c != "Unknown"]  # what Calibre writes when there is none
        found["authors"], found["creators"] = ", ".join(creators), creators
    found["tags"] = list(dict.fromkeys(texts("subject")))
    found["description"] = "\n\n".join(filter(None, map(plain, texts("description")[:1])))
    found["publisher"] = next(iter(texts("publisher")), "")
    # Calibre writes the year 101 for an unknown date
    if (year := re.match(r"\d{4}", next(iter(texts("date")), ""))) and int(year[0]) >= 1000:
        found["year"] = int(year[0])
    found["added"] = _timestamp(metas.get("calibre:timestamp"))
    if series := metas.get("calibre:series"):
        found["series"] = series
        try:
            number = float(metas.get("calibre:series_index"))
            found["series_index"] = number if math.isfinite(number) else None
        except (TypeError, ValueError):
            found["series_index"] = None
    if any("manga" in s.lower() for s in texts("subject")):
        found["direction"] = "rtl"
    return found


def _info(store, path, mark):
    """The ComicInfo.xml details of this file. The archive is only opened for a file not seen before, or changed."""
    with store.db() as db:
        row = db.execute("SELECT found FROM comic_info WHERE fingerprint=?", (mark,)).fetchone()
    if row:
        return json.loads(row[0])
    try:
        found = comicinfo(read_comicinfo(path))
    except (ArchiveError, OSError) as e:
        print(f"no ComicInfo.xml read from {path.name}: {e}", flush=True)
        with store.db() as db:      # not kept, so it is tried again. Until then its age rating stays, as that decides who sees it
            age = db.execute("SELECT max(age) FROM comics WHERE fingerprint=?", (mark,)).fetchone()[0]
        return {} if age is None else {"age": age}
    with store.db() as db:
        db.execute("INSERT OR REPLACE INTO comic_info VALUES (?,?)", (mark, json.dumps(found)))
    return found


DETAILS = "title=:title, authors=:authors, series=:series, series_index=:series_index, " \
          "description=:description, publisher=:publisher, year=:year, cover=:cover, age=:age, added=coalesce(:added, added)"


def _values(entry):
    return {k: v for k, v in entry.items() if not isinstance(v, list)}


def _save_lists(db, comic_id, entry):
    write(db, comic_id, "genres", entry["tags"])
    write(db, comic_id, "authors", entry["creators"])
    write(db, comic_id, "roles", entry.get("roles", ()))


class LibraryUnavailable(Exception):
    pass


def _raise(error):
    raise LibraryUnavailable(f"Cannot read part of the library: {error}")


IGNORE = ".ignore"      # a folder with this file is skipped, with all that is in it. Not the library itself


def ignored(root, folder):
    """Whether a scan of the library in `root` skips this folder in it."""
    return any((f / IGNORE).is_file() for f in (folder, *folder.parents) if f != root and f.is_relative_to(root))


def _walk(root, skipped):
    """The comics in this folder. Notes in `skipped` the folders that were left out."""
    for folder, names, files in os.walk(root, onerror=_raise):
        if IGNORE in files and Path(folder) != root:
            names.clear()
            skipped.append(folder)
            continue
        names[:] = sorted(n for n in names if not n.startswith("."))
        for name in sorted(files):
            if name.lower().endswith((".cbz", ".cbr")) and not name.startswith("."):
                yield Path(folder) / name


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
        db.execute("INSERT INTO progress (user_id, comic_id, page, updated, panel, started, finished) "
                   "SELECT user_id, ?, page, updated, panel, started, finished FROM progress WHERE comic_id=? "
                   "AND true ON CONFLICT (user_id, comic_id) DO UPDATE SET page=excluded.page, updated=excluded.updated, "
                   "panel=excluded.panel, started=min(coalesce(started, excluded.started), coalesce(excluded.started, started)), "
                   "finished=coalesce(excluded.finished, finished) WHERE excluded.updated > progress.updated", (comic_id, twin))
        db.execute("INSERT INTO reading (user_id, comic_id, day, seconds, pages) SELECT user_id, ?, day, seconds, pages FROM reading WHERE comic_id=? AND true "
                   "ON CONFLICT (user_id, comic_id, day) DO UPDATE SET seconds=seconds+excluded.seconds, pages=pages+excluded.pages",
                   (comic_id, twin))
        # The stricter of the two
        db.execute("UPDATE comics SET age_set=max(coalesce(age_set, t.set_), coalesce(t.set_, age_set)) FROM (SELECT age_set AS set_ FROM comics WHERE id=?) t "
                   "WHERE id=?", (twin, comic_id))
        for table in ("finishes", "tagged", "collection_comics", "hidden", "bookmarks"):
            db.execute(f"UPDATE OR IGNORE {table} SET comic_id=? WHERE comic_id=?", (comic_id, twin))
        for table in ("progress", "reading", "finishes", "tagged", "collection_comics", "hidden", "bookmarks"):
            db.execute(f"DELETE FROM {table} WHERE comic_id=?", (twin,))


def _place(store, library, entry, before, stale=None, after=lambda db, comic_id: None):
    """Add a file that is not known yet, or move the comic `before` to it. Returns its id, and whether that was needed.

    With `stale`, this file was uploaded and just took its name, so any other comic there is gone. So are those with these ids, even if
    they are the same file. `after` is called before all this is saved, so that it is saved with it or not at all."""
    comic_id = before["id"] if before else uuid.uuid4().hex
    with store.db() as db:
        db.execute("BEGIN IMMEDIATE")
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
        entry = keep(db, comic_id, entry)
        values = {**_values(entry), "id": comic_id, "library": library, "uploaded": stale is not None}
        if before and before["library"] != library:     # who could see it in a library that was removed may see its new one
            db.execute("INSERT OR IGNORE INTO user_libraries SELECT u.user_id, ? FROM user_libraries u JOIN libraries l "
                       "ON l.id=u.library_id WHERE l.id=? AND l.removed=1", (library, before["library"]))
        if before and before["library"] != library:
            _take_twins(db, comic_id, before)
        if before:
            db.execute(f"UPDATE comics SET library=:library, path=:path, mtime=:mtime, {DETAILS}, uploaded=:uploaded, missing=0 WHERE id=:id", values)
        else:
            db.execute("INSERT INTO comics (id, library, path, size, mtime, fingerprint, title, authors, series, "
                       "series_index, direction, added, description, publisher, year, cover, cover_page, age, uploaded) VALUES (:id, :library, "
                       ":path, :size, :mtime, :fingerprint, :title, :authors, :series, :series_index, :direction, "
                       ":added, :description, :publisher, :year, :cover, :cover_page, :age, :uploaded)",
                       {**values, "added": values["added"] or time.time()})
            # The admin rated this same file before, as another copy or one that was deleted
            db.execute("UPDATE comics SET age_set=(SELECT max(age_set) FROM comics WHERE size=:size AND fingerprint=:fingerprint) WHERE id=:id", values)
        _save_lists(db, comic_id, entry)
        after(db, comic_id)
    return comic_id, True


def add(store, folders, library, relative, user, stale=(), named=None, sent=None):
    """Add one file that was just put in a library, without a scan. Returns its id.

    It can be a comic that was missing or deleted, which then comes back with all it had. Not one that is
    hidden from this user: it would give them its details, or tell them that there is something hidden.
    `named` is the name it was sent with, if it had to get another: its details come from that one.
    `sent` are details that came with it: `values`, which of them are `guessed`, and the sums of the files `beside` it."""
    allowed, values = ("1", []) if user["id"] == ADMIN else rule(user, deleted=True)
    with store.db() as db:
        root = folders.root(db.execute("SELECT folder FROM libraries WHERE id=?", (library,)).fetchone()[0])
        path = root / relative
        stat = path.stat()
        same = stat.st_size, fingerprint(path, stat.st_size)
        known = {r["id"] for r in db.execute(f"SELECT c.id FROM comics c WHERE c.size=? AND c.fingerprint=? AND {allowed}", (*same, *values))}
        gone = db.execute("SELECT * FROM comics WHERE library=? AND size=? AND fingerprint=? ORDER BY path<>?",
                          (library, *same, relative)).fetchall()
    info = _info(store, path, same[1])
    entry = {"path": relative, "size": same[0], "mtime": int(stat.st_mtime), "fingerprint": same[1], **metadata(path, named or relative, info)}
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
        trusted = not back or user["id"] == ADMIN or bool(user["edit"])
        known = {**_opf(path.with_name("metadata.opf")), **info}
        after = lambda db, comic_id: _keep_details(db, comic_id, known, sent, trusted)
    comic_id = _place(store, library, entry, before, stale, after)[0]
    if named:
        _keep_sent(store, comic_id, metadata(path, relative, info), entry)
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


def scan(store, folders, library=MAIN):
    """Looks through one library. Returns counts of what changed."""
    key, folders = library, Folders.of(folders)
    with store.db() as db:
        folder = db.execute("SELECT folder FROM libraries WHERE id=?", (key,)).fetchone()[0]
    library = folders.root(folder)
    if not library.is_dir():
        raise LibraryUnavailable("The library folder is not there")
    counts = dict.fromkeys(("added", "changed", "moved", "missing"), 0)
    with store.db() as db:
        known = {r["path"]: r for r in db.execute("SELECT * FROM comics WHERE library=?", (key,))}
    found, new, skipped = set(), [], []
    for path in _walk(library, skipped):
        relative = path.relative_to(library).as_posix()
        try:
            stat = path.stat()
            size, mtime = stat.st_size, int(stat.st_mtime)
            old = known.get(relative)
            if old and old["missing"] != 2 and (old["size"], old["mtime"]) == (size, mtime):
                mark = old["fingerprint"]
            else:
                mark = fingerprint(path, size)
        except OSError as e:
            if relative in known:
                found.add(relative)
            print(f"skipped {relative}: {e}", flush=True)
            continue
        found.add(relative)
        if not size:
            continue    # an upload takes its name just before its file is there
        entry = {"path": relative, "size": size, "mtime": mtime, "fingerprint": mark, **metadata(path, relative, _info(store, path, mark))}
        if not old or (old["missing"] == 2 and old["fingerprint"] != mark):     # another file than the one that was deleted
            new.append(entry)
            continue
        with store.db() as db:
            db.execute("BEGIN IMMEDIATE")   # nobody corrects it meanwhile
            now = db.execute("SELECT path, missing FROM comics WHERE id=?", (old["id"],)).fetchone()
            if now["path"] != relative or now["missing"] == 2 != old["missing"]:
                continue    # an upload took its name, or it was deleted meanwhile
            entry = keep(db, old["id"], entry)
            # Another file, or one that came back, was put there by someone, so it is not ours to delete
            db.execute("UPDATE comics SET uploaded=0 WHERE id=? AND (missing<>0 OR fingerprint<>? OR mtime<>?)", (old["id"], mark, mtime))
            db.execute(f"UPDATE comics SET size=:size, mtime=:mtime, fingerprint=:fingerprint, {DETAILS}, missing=0 "
                       "WHERE id=:id", {**_values(entry), "id": old["id"]})
            _save_lists(db, old["id"], entry)
            if old["fingerprint"] != mark:
                counts["changed"] += 1
                db.execute("UPDATE comics SET state='queued', attempts=0, error='', pages_done=0, page_count=0, cover_page=? "
                           "WHERE id=?", (entry["cover_page"], old["id"]))
    # With the marker the folder is there. But others inside it, with files of the owner, can be mounted one by one
    # Only where every comic was in a skipped folder is it no surprise that there are none
    lost = not skipped or any(not r["missing"] and not any((library / p).is_relative_to(s) for s in skipped) for p, r in known.items())
    if known and not found and lost and not ((library / MARKER).exists() and
                                    all(r["uploaded"] for r in known.values() if not r["missing"])):
        raise LibraryUnavailable("The library folder is empty, so nothing was changed. Is it mounted?")
    gone = [r for p, r in known.items() if p not in found]
    held = []
    for entry in new:
        if not (library / entry["path"]).exists():
            continue    # deleted meanwhile
        same = (entry["size"], entry["fingerprint"])
        before = next((r for r in gone if (r["size"], r["fingerprint"]) == same), None)
        if not before:
            before, left = _elsewhere(store, folders, key, same)
            if before and not left:
                held.append(before["library"])
                continue
        if before:
            gone = [r for r in gone if r["id"] != before["id"]]
        if _place(store, key, entry, before)[1]:
            counts["moved" if before else "added"] += 1
    with store.db() as db:
        db.execute("DELETE FROM comic_info WHERE fingerprint NOT IN (SELECT fingerprint FROM comics)")
        for r in gone:
            counts["missing"] += not r["missing"]
            # Not one that was deleted, or that moved or came back since this scan began
            db.execute("UPDATE comics SET missing=1, uploaded=0 WHERE id=? AND library=? AND path=? AND missing=0 AND ?=0",
                       (r["id"], key, r["path"], r["missing"]))
        if held:
            names = " and ".join(db.execute("SELECT name FROM libraries WHERE id=?", (k,)).fetchone()[0] for k in dict.fromkeys(held))
    store.set(f"skipped:{key}", len(skipped))
    if held:
        raise LibraryUnavailable(f"{len(held)} files were not added: they belong to {names}, whose folder is empty or not there. "
                                 f"If you moved them here, remove {names} and they come over with all they had")
    return counts
