"""Keep the index in step with the library folder, which is only ever read."""
import hashlib
import os
import math
import re
import time
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

DC = "{http://purl.org/dc/elements/1.1/}"
OPF = "{http://www.idpf.org/2007/opf}"
EDGE = 64 * 1024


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


def metadata(path, relative):
    """What is known about a comic from its name and the files Calibre wrote beside it."""
    found = from_names(relative)
    found.update(creators=[found["authors"]] if found["authors"] else [], tags=[], description="", publisher="",
                 year=None, added=None, cover=0)
    try:
        found["cover"] = path.with_name("cover.jpg").stat().st_mtime_ns // 1_000_000
    except OSError:
        pass
    opf = path.with_name("metadata.opf")
    try:
        if opf.stat().st_size > 5_000_000:
            return found
        root = ET.parse(opf).getroot()
    except (OSError, ET.ParseError):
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


DETAILS = "title=:title, authors=:authors, series=:series, series_index=:series_index, " \
          "description=:description, publisher=:publisher, year=:year, cover=:cover, added=coalesce(:added, added)"


def _save_lists(db, comic_id, entry):
    for table, values in (("comic_tags", entry["tags"]), ("comic_authors", entry["creators"])):
        db.execute(f"DELETE FROM {table} WHERE comic_id=?", (comic_id,))
        db.executemany(f"INSERT INTO {table} VALUES (?,?,?)", [(comic_id, i, v) for i, v in enumerate(values)])


class LibraryUnavailable(Exception):
    pass


def _raise(error):
    raise LibraryUnavailable(f"Cannot read part of the library: {error}")


def _walk(root):
    for folder, names, files in os.walk(root, onerror=_raise):
        names[:] = sorted(n for n in names if not n.startswith("."))
        for name in sorted(files):
            if name.lower().endswith((".cbz", ".cbr")) and not name.startswith("."):
                yield Path(folder) / name


def scan(store, library):
    """Returns counts of what changed."""
    library = Path(library)
    if not library.is_dir():
        raise LibraryUnavailable("The library folder is not there")
    counts = dict.fromkeys(("added", "changed", "moved", "missing"), 0)
    with store.db() as db:
        known = {r["path"]: r for r in db.execute("SELECT * FROM comics")}
    found, new = set(), []
    for path in _walk(library):
        relative = path.relative_to(library).as_posix()
        try:
            stat = path.stat()
            size, mtime = stat.st_size, int(stat.st_mtime)
            old = known.get(relative)
            if old and (old["size"], old["mtime"]) == (size, mtime):
                mark = old["fingerprint"]
            else:
                mark = fingerprint(path, size)
        except OSError as e:
            if relative in known:
                found.add(relative)
            print(f"skipped {relative}: {e}", flush=True)
            continue
        found.add(relative)
        entry = {"path": relative, "size": size, "mtime": mtime, "fingerprint": mark, **metadata(path, relative)}
        if not old:
            new.append(entry)
            continue
        with store.db() as db:
            values = {k: v for k, v in entry.items() if not isinstance(v, list)}
            db.execute(f"UPDATE comics SET size=:size, mtime=:mtime, fingerprint=:fingerprint, {DETAILS}, missing=0 "
                       "WHERE path=:path", values)
            _save_lists(db, old["id"], entry)
            if old["fingerprint"] != mark:
                counts["changed"] += 1
                db.execute("UPDATE comics SET state='queued', attempts=0, error='', pages_done=0, page_count=0 "
                           "WHERE path=?", (relative,))
    if known and not found:
        raise LibraryUnavailable("The library folder is empty, so nothing was changed. Is it mounted?")
    gone = [r for p, r in known.items() if p not in found]
    for entry in new:
        before = next((r for r in gone if (r["size"], r["fingerprint"]) == (entry["size"], entry["fingerprint"])), None)
        comic_id = before["id"] if before else uuid.uuid4().hex
        values = {**{k: v for k, v in entry.items() if not isinstance(v, list)}, "id": comic_id}
        with store.db() as db:
            _save_lists(db, comic_id, entry)
            if before:
                gone.remove(before)
                counts["moved"] += 1
                db.execute(f"UPDATE comics SET path=:path, mtime=:mtime, {DETAILS}, missing=0 WHERE id=:id", values)
            else:
                counts["added"] += 1
                db.execute("INSERT INTO comics (id, path, size, mtime, fingerprint, title, authors, series, "
                           "series_index, direction, added, description, publisher, year, cover) VALUES (:id, :path, "
                           ":size, :mtime, :fingerprint, :title, :authors, :series, :series_index, :direction, "
                           ":added, :description, :publisher, :year, :cover)",
                           {**values, "added": values["added"] or time.time()})
    with store.db() as db:
        for r in gone:
            counts["missing"] += not r["missing"]
            db.execute("UPDATE comics SET missing=1 WHERE id=?", (r["id"],))
    return counts
