"""Keep the index in step with the library folder, which is only ever read."""
import hashlib
import os
import re
import time
import uuid
import xml.etree.ElementTree as ET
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
    found = from_names(relative)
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
        found["authors"] = ", ".join(creators)
    if series := metas.get("calibre:series"):
        found["series"] = series
        try:
            found["series_index"] = float(metas.get("calibre:series_index"))
        except (TypeError, ValueError):
            found["series_index"] = None
    if any("manga" in s.lower() for s in texts("subject")):
        found["direction"] = "rtl"
    return found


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
            db.execute("UPDATE comics SET size=:size, mtime=:mtime, fingerprint=:fingerprint, title=:title, "
                       "authors=:authors, series=:series, series_index=:series_index, missing=0 "
                       "WHERE path=:path", entry)
            if old["fingerprint"] != mark:
                counts["changed"] += 1
                db.execute("UPDATE comics SET state='queued', attempts=0, error='', pages_done=0, page_count=0 "
                           "WHERE path=?", (relative,))
    if known and not found:
        raise LibraryUnavailable("The library folder is empty, so nothing was changed. Is it mounted?")
    gone = [r for p, r in known.items() if p not in found]
    for entry in new:
        before = next((r for r in gone if (r["size"], r["fingerprint"]) == (entry["size"], entry["fingerprint"])), None)
        with store.db() as db:
            if before:
                gone.remove(before)
                counts["moved"] += 1
                db.execute("UPDATE comics SET path=:path, mtime=:mtime, title=:title, authors=:authors, "
                           "series=:series, series_index=:series_index, missing=0 WHERE id=:id",
                           {**entry, "id": before["id"]})
            else:
                counts["added"] += 1
                db.execute("INSERT INTO comics (id, path, size, mtime, fingerprint, title, authors, series, "
                           "series_index, direction, added) VALUES (:id, :path, :size, :mtime, :fingerprint, :title, "
                           ":authors, :series, :series_index, :direction, :added)",
                           {**entry, "id": uuid.uuid4().hex, "added": time.time()})
    with store.db() as db:
        for r in gone:
            counts["missing"] += not r["missing"]
            db.execute("UPDATE comics SET missing=1 WHERE id=?", (r["id"],))
    return counts
