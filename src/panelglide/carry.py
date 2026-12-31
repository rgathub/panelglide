"""Details to take along: a copy of a title with them inside, or as metadata.opf files for other apps. Nothing in the library changes.

What the file says already stays as it says it: only the details that differ are replaced."""
import html
import io
import json
import lzma
import re
import struct
import zipfile
import zlib
from pathlib import PurePosixPath
from xml.dom import minidom

from .archive import MAX_DIRECTORY, ArchiveError, _member, _zip
from .details import CREATORS
from .epub import opened
from .scan import COLUMN, MAX_OPF, _package, comicinfo
from .shelves import series_name
from .xmls import TooMuch, legal, parsed

DC, OPF = "http://purl.org/dc/elements/1.1/", "http://www.idpf.org/2007/opf"
EMPTY = f'<?xml version="1.0" encoding="utf-8"?>\n<package xmlns="{OPF}" version="2.0">\n  <metadata xmlns:dc="{DC}" xmlns:opf="{OPF}"/>\n</package>'.encode()
ROLES = {"Writer": "aut", "Penciller": "ill", "Inker": "ink", "Colorist": "clr", "Letterer": "ltr", "CoverArtist": "cov", "Editor": "edt"}
PIECE = 1024 * 1024
MOST_ELEMENTS = 20_000      # of details in one file
MOST_PARTS = 100_000        # elements and attributes in all of it, as a document to write in takes much more memory than one to read
SMALL = 0xFFFF_FFFF - 64 * PIECE       # beyond this a ZIP needs its larger form


def _root(data, name):
    """The document to write in, or None if this cannot be read. TooMuch if it is too large to be changed."""
    try:
        if data and parsed(data, doctype=True, most=MOST_PARTS).tag.rsplit("}", 1)[-1] == name:       # which refuses what could be an attack
            return minidom.parseString(data)
    except TooMuch:
        raise
    except (ValueError, LookupError):
        pass
    return None


# metadata.opf, and the package of an EPUB

def with_package(data, now):
    """This metadata.opf with these details, or a new one. `now` can have only some of them."""
    doc = _root(data, "package")
    if not doc:
        data, doc = None, minidom.parseString(EMPTY)
    if not doc.getElementsByTagNameNS("*", "metadata"):       # what else it says stays, as that is all of an EPUB
        root = doc.documentElement
        root.insertBefore(doc.createElementNS(OPF, f"{root.prefix}:metadata" if root.prefix else "metadata"), root.firstChild)
    said = _package(parsed(data or EMPTY, doctype=True))
    meta = doc.getElementsByTagNameNS("*", "metadata")[0]
    if len(meta.getElementsByTagNameNS("*", "*")) > MOST_ELEMENTS:
        raise ValueError("too many details")
    about = {}      # what is said about another one, by the id of that
    for m in meta.getElementsByTagNameNS("*", "meta"):
        if of := m.getAttribute("refines"):
            about.setdefault(of, []).append(m)
    changed = data is None

    def tags(name):
        return [e for e in meta.getElementsByTagNameNS(DC, name)]

    def metas(*names, **having):
        return [e for e in meta.getElementsByTagNameNS("*", "meta") if e.getAttribute("name") in names or having and all(e.getAttribute(k) == v for k, v in having.items())]

    def drop(some):
        some = list(some)
        while some:
            e = some.pop()
            if key := e.getAttribute("id"):
                some += about.pop(f"#{key}", ())
            if e.parentNode:
                e.parentNode.removeChild(e)

    def put(name, text, first=False, **attributes):
        e = doc.createElementNS(DC, f"dc:{name}")
        if not meta.hasAttribute("xmlns:dc"):
            e.setAttribute("xmlns:dc", DC)
        for key, value in attributes.items():
            e.setAttribute("xmlns:opf", OPF)
            e.setAttribute(f"opf:{key}", value)
        e.appendChild(doc.createTextNode(text))
        meta.insertBefore(e, meta.firstChild) if first else meta.appendChild(e)

    def note(name, content):
        e = doc.createElementNS(OPF, f"{meta.prefix}:meta" if meta.prefix else "meta")
        e.setAttribute("name", name)
        e.setAttribute("content", content)
        meta.appendChild(e)

    differs = lambda field, before: field in now and (now[field] or None) != (before or None)
    if differs("title", said.get("title")):
        changed = True
        drop(tags("title")[:1])
        put("title", now["title"], first=True)
    if differs("authors", said.get("creators")):
        changed = True
        drop(tags("creator"))
        role = {name: ROLES.get(what, "aut") for name, what in reversed(now.get("roles") or [])}
        for name in now["authors"]:
            put("creator", name, role=role.get(name, "aut"))
    for field, tag in (("publisher", "publisher"), ("language", "language")):
        if differs(field, said.get(field)):
            changed = True
            drop(tags(tag))
            if now[field]:
                put(tag, now[field])
    if differs("year", said.get("year")):
        changed = True
        drop(tags("date"))
        if now["year"]:
            day = now.get("published") or ""
            day = day if day.startswith(f"{now['year']:04}-") else f"{now['year']:04}"
            put("date", f"{day}{'-01-01'[len(day) - 4:]}T00:00:00+00:00")
    if differs("description", said.get("description")):
        changed = True
        drop(tags("description"))
        if now["description"]:
            put("description", "".join(f"<p>{html.escape(part, quote=False)}</p>" for part in now["description"].split("\n\n")))
    if "labels" in now or "genres" in now:      # there is one place for both here
        subjects = list(dict.fromkeys([*now.get("labels", []), *now.get("genres", [])]))
        if subjects != said.get("labels", []):
            changed = True
            drop(tags("subject"))
            for name in subjects:
                put("subject", name)
    if differs("isbn", said.get("isbn")):
        changed = True
        drop([e for e in tags("identifier") if "isbn" in (e.getAttributeNS(OPF, "scheme") + "".join(c.data for c in e.childNodes if c.nodeType == c.TEXT_NODE)).lower()
              and e.getAttribute("id") != doc.documentElement.getAttribute("unique-identifier")])
        if now["isbn"]:
            put("identifier", now["isbn"], first=True, scheme="ISBN")
    if "series" in now and (now["series"], now.get("series_index") if now["series"] else None) != (said.get("series", ""), said.get("series_index")):
        changed = True
        drop(metas("calibre:series", "calibre:series_index"))
        drop(metas(property="belongs-to-collection"))
        if now["series"]:
            note("calibre:series", now["series"])
            if now.get("series_index") is not None:
                note("calibre:series_index", f"{now['series_index']:g}")
    if now.get("stars") and now["stars"] != said.get("stars"):
        changed = True
        drop(metas("calibre:rating"))
        note("calibre:rating", f"{now['stars'] * 2:g}")
    for name, value in (now.get("own") or {}).items():
        if name not in said.get("own", {}):
            changed = True
            label = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "column"
            kind = "bool" if isinstance(value, bool) else "int" if isinstance(value, int) else "float" if isinstance(value, float) else "text"
            many = {"cache_to_list": "|", "ui_to_list": ",", "list_to_ui": ", "} if isinstance(value, list) else {}
            note(f"{COLUMN}:#{label}", json.dumps({"name": name, "label": label, "datatype": kind, "is_multiple": many, "is_custom": True, "kind": "field", "#value#": value}, ensure_ascii=False))
    return doc.toxml(encoding="utf-8") if changed else data


# ComicInfo.xml

def with_info(data, now):
    """This ComicInfo.xml with these details, or a new one. Commas part its names, so a name has none."""
    doc = _root(data, "ComicInfo")
    if not doc:
        data, doc = None, minidom.parseString(b"<ComicInfo/>")
    said, root = comicinfo(data or b""), doc.documentElement
    if len(root.childNodes) > MOST_ELEMENTS:
        raise ValueError("too many details")
    clean = lambda names: [" ".join(n.replace(",", " ").split()) for n in names]

    def put(name, text):
        for e in [e for e in root.childNodes if e.nodeType == e.ELEMENT_NODE and e.localName == name]:
            root.removeChild(e)
        if text not in (None, ""):
            e = doc.createElementNS(root.namespaceURI, name)
            e.appendChild(doc.createTextNode(str(text)))
            root.appendChild(e)

    for field, name in (("title", "Title"), ("series", "Series"), ("publisher", "Publisher"), ("description", "Summary"), ("language", "LanguageISO"), ("isbn", "GTIN")):
        if field in now and now[field] != said.get(field, ""):
            put(name, now[field])
            if name == "Publisher":
                put("Imprint", "")
    if "series_index" in now and now["series_index"] != said.get("series_index"):
        put("Number", None if now["series_index"] is None else f"{now['series_index']:g}")
    if "year" in now and now["year"] != said.get("year"):
        put("Year", now["year"])
        put("Month", "")
        put("Day", "")
    for field, own, names in (("genres", "genres", ("Genre",)), ("labels", "labels", ("Tags",)), ("characters", "characters", ("Characters",)), ("teams", "teams", ("Teams",)), ("arcs", "arcs", ("StoryArc", "StoryArcNumber"))):
        if field in now and clean(now[field]) != said.get(own, []):
            put(names[0], ", ".join(clean(now[field])))
            for name in names[1:]:
                put(name, "")
    if "authors" in now:
        pairs = [[clean([name])[0], role] for name, role in now.get("roles") or [] if role in CREATORS]
        known = {p[0] for p in pairs}
        pairs += [[name, "Writer"] for name in clean(now["authors"]) if name not in known]       # what is not known is most likely
        if clean(now["authors"]) != said.get("creators", []) or sorted(pairs) != sorted(said.get("roles", [])):
            for role in CREATORS:
                put(role, ", ".join(name for name, what in pairs if what == role))
    return doc.toxml(encoding="utf-8")


# Into an archive, without reading all of it

def added(path, files):
    """How much of this ZIP stays as it is, and what comes after it so that it has these files. None if it is not a plain one."""
    size = path.stat().st_size
    if size > SMALL:
        return None
    with open(path, "rb") as f:
        f.seek(max(0, size - 65557))
        end = f.read()
        at = end.rfind(b"PK\x05\x06")
        if at < 0 or len(end) - at < 22:
            return None
        disk, first, here, count, length, start, comment = struct.unpack("<4H2LH", end[at + 4:at + 22])
        if disk or first or here != count or count + len(files) >= 0xFFFF or start + length != size - len(end) + at:
            return None
        if length > MAX_DIRECTORY:
            return None
        f.seek(start)
        table = f.read(length)
    kept, i, left = [], 0, count
    while left:
        if table[i:i + 4] != b"PK\x01\x02" or len(table) < i + 46:
            return None
        n, extra, note = struct.unpack("<3H", table[i + 28:i + 34])
        entry = table[i:i + 46 + n + extra + note]
        if entry[46:46 + n].decode("utf-8", "replace").replace("\\", "/") not in files:
            kept.append(entry)
        i, left = i + len(entry), left - 1
    more = io.BytesIO()
    with zipfile.ZipFile(more, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
        until = z.start_dir
    data = more.getvalue()
    n = struct.unpack("<L", data[-10:-6])[0]
    fresh, i, table = data[until:until + n], 0, []
    while i < n:
        a, b, c = struct.unpack("<3H", fresh[i + 28:i + 34])
        entry = bytearray(fresh[i:i + 46 + a + b + c])
        struct.pack_into("<L", entry, 42, struct.unpack("<L", entry[42:46])[0] + start)
        table.append(bytes(entry))
        i += len(entry)
    whole = b"".join(kept + table)
    count = len(kept) + len(table)
    return start, data[:until] + whole + b"PK\x05\x06" + struct.pack("<4H2LH", 0, 0, count, count, len(whole), start + until, comment) + end[at + 22:at + 22 + comment]


def _inside(path, now):
    """As `added`, with the details in this file, or None if there is no place for them in it."""
    try:
        if not zipfile.is_zipfile(path):
            return None
        if path.suffix.lower() == ".epub":
            with opened(path) as book:
                name, data = book.opf, book.read(book.opf, MAX_OPF)
            return added(path, {name: with_package(data, now)})
        with _zip(path) as z:
            name = next((n for n in z.namelist() if n.lower() == "comicinfo.xml"), "ComicInfo.xml")
            old = _member(z, z.getinfo(name), MAX_OPF + 1) if name in z.namelist() and z.getinfo(name).file_size <= MAX_OPF else None
        return added(path, {name: with_info(old if old and len(old) <= MAX_OPF else None, now)})
    except (lzma.LZMAError, struct.error, EOFError, ArchiveError, OSError, ValueError, zipfile.BadZipFile, NotImplementedError, RuntimeError, zlib.error):
        return None


class _Pipe(io.RawIOBase):
    """What a ZIP is written to while it is sent."""
    def __init__(self):
        self.parts = []

    def writable(self):
        return True

    def write(self, data):
        self.parts.append(bytes(data))
        return len(data)

    def taken(self):
        parts, self.parts = b"".join(self.parts), []
        return parts


def zipped(files):
    """A ZIP of (name, bytes or path) pairs, made as it is sent. A file that is on the disk is put in as it is."""
    pipe = _Pipe()
    with zipfile.ZipFile(pipe, "w", zipfile.ZIP_DEFLATED) as z:
        for name, what in files:
            if isinstance(what, bytes):
                z.writestr(name, what)
            else:
                info = zipfile.ZipInfo.from_file(what, name, strict_timestamps=False)
                with open(what, "rb") as f, z.open(info, "w", force_zip64=info.file_size > SMALL) as to:
                    while piece := f.read(PIECE):
                        to.write(piece)
                        yield pipe.taken()
            if pipe.parts:
                yield pipe.taken()
    yield pipe.taken()


def _beside(path):
    """The metadata.opf in the folder of this title."""
    try:
        file = path.with_name("metadata.opf")
        return file.read_bytes() if file.stat().st_size <= MAX_OPF else None
    except OSError:
        return None


def _clean(value):
    """Without the letters that XML cannot have."""
    if isinstance(value, str):
        return legal(value)
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    return {_clean(k): _clean(v) for k, v in value.items()} if isinstance(value, dict) else value


def _shown(now):
    return _clean({**now, "series": series_name(now["series"])})


def _opf(data, now):
    """This metadata.opf with the details, or a new one if it is not sound or too large."""
    try:
        return with_package(data, now)
    except (ValueError, RecursionError):
        return with_package(None, now)


def copy(path, now, cover=None, own=False, name=None):
    """A copy of this file with the details: its name, its size if that is known, and its pieces. `own`: for the admin, whose metadata.opf may be used.
    `name`: what this user knows the file as."""
    if parts := _inside(path, _shown(now)):
        head, tail = parts

        def pieces():
            with open(path, "rb") as f:
                left = head
                while left and (piece := f.read(min(PIECE, left))):
                    left -= len(piece)
                    yield piece
            yield tail
        return path.name, head + len(tail), pieces()
    files = [(name or path.name, path), ("metadata.opf", _opf(_beside(path) if own else None, _shown(now)))]
    if cover:
        files.append(("cover.jpg", cover))
    return f"{path.stem}.zip", None, zipped(files)


def library(titles):
    """A metadata.opf for each title, in the folders of the library. `titles`: (path in it, file, details, own cover or None).

    In a folder with several titles each has the name of its file."""
    folders = {}
    titles = list(titles)
    for path, *_ in titles:
        at = PurePosixPath(path).parent
        folders[at] = folders.get(at, 0) + 1

    def files():
        taken = set()
        for path, file, now, cover in titles:
            at = PurePosixPath(path)
            alone = folders[at.parent] == 1
            if not alone and at.with_suffix(".opf") in taken:       # the same name with another ending
                at = at.with_name(f"{at.name}.x")
            taken.add(at.with_suffix(".opf"))
            said = _shown(now() if callable(now) else now)
            data = _opf(_beside(file) if alone else None, said)      # one that is not sound must not stop the others
            yield str(at.with_name("metadata.opf") if alone else at.with_suffix(".opf")), data
            if cover and cover.is_file():
                yield str(at.with_name("cover.jpg") if alone else at.with_suffix(".jpg")), cover.read_bytes()
    return zipped(files())
