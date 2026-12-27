"""Lists as OPDS 1.2, the catalog format of e-readers and comic apps, with its extension for reading comics page by page."""
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import PurePosixPath
from urllib.parse import quote, urlencode

from .shelves import folded

ATOM, DC, SEARCH, PSE = "http://www.w3.org/2005/Atom", "http://purl.org/dc/terms/", "http://a9.com/-/spec/opensearch/1.1/", "http://vaemendis.net/opds-pse/ns"
for prefix, space in (("", ATOM), ("dcterms", DC), ("opensearch", SEARCH), ("pse", PSE), ("opds", "http://opds-spec.org/2010/catalog")):
    ET.register_namespace(prefix, space)
FEED = "application/atom+xml;profile=opds-catalog;kind="
DESCRIPTION = "application/opensearchdescription+xml"
TYPES = {".cbz": "application/vnd.comicbook+zip", ".cbr": "application/vnd.comicbook-rar", ".epub": "application/epub+zip"}
# XML has no way to write these
NOT_XML = dict.fromkeys([*(n for n in range(0x20) if chr(n) not in "\t\n\r"), *range(0xD800, 0xE000), 0xFFFE, 0xFFFF])


def file_type(name):
    return TYPES.get(PurePosixPath(name).suffix.lower(), "application/octet-stream")


def address(path, **values):
    """An address in the catalog. It has no server name, so that it works behind any proxy."""
    values = {k: v for k, v in values.items() if v is not None}
    return f"/opds{path}" + (f"?{urlencode(values)}" if values else "")


def _time(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _add(parent, name, text=None, space=ATOM, **attributes):
    made = ET.SubElement(parent, f"{{{space}}}{name}", {k: str(v).translate(NOT_XML) for k, v in attributes.items()})
    if text is not None:
        made.text = str(text).translate(NOT_XML)
    return made


def _written(root):
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _feed(kind, title, here, now, up="/opds"):
    root = ET.Element(f"{{{ATOM}}}feed")
    _add(root, "id", f"urn:panelglide:{here}")
    _add(root, "title", title)
    _add(root, "updated", _time(now))
    _add(_add(root, "author"), "name", "PanelGlide")
    _add(root, "link", rel="self", type=FEED + kind, href=here)
    _add(root, "link", rel="start", type=FEED + "navigation", href="/opds")
    if here != "/opds":
        _add(root, "link", rel="up", type=FEED + "navigation", href=up)
    _add(root, "link", rel="search", type=DESCRIPTION, href=address("/search.xml"))
    _add(root, "link", rel="search", type="application/atom+xml", href="/opds/search?q={searchTerms}")
    return root


def _parts(root, kind, part, total, size, at):
    """`at` gives the address of a part."""
    for name, value in (("totalResults", total), ("itemsPerPage", size), ("startIndex", (part - 1) * size + 1)):
        _add(root, name, value, SEARCH)
    if part > 1:
        _add(root, "link", rel="first", type=FEED + kind, href=at(1))
        _add(root, "link", rel="previous", type=FEED + kind, href=at(part - 1))
    if part * size < total:
        _add(root, "link", rel="next", type=FEED + kind, href=at(part + 1))


def places(title, here, now, entries, parts=None, up="/opds"):
    """A list that leads to others: (name, address, a line about it, whether titles are there)."""
    root = _feed("navigation", title, here, now, up)
    if parts:
        _parts(root, "navigation", *parts)
    for name, href, about, titles in entries:
        entry = _add(root, "entry")
        _add(entry, "title", name.translate(NOT_XML).strip() or "Unnamed")
        _add(entry, "link", rel="subsection", type=FEED + ("acquisition" if titles else "navigation"), href=href)
        _add(entry, "id", f"urn:panelglide:{href}")
        _add(entry, "updated", _time(now))
        _add(entry, "content", about, type="text")
    return _written(root)


def titles(title, here, now, comics, download, parts=None, up="/opds"):
    """A list of comics and books, from `Catalog.details`."""
    root = _feed("acquisition", title, here, now, up)
    if parts:
        _parts(root, "acquisition", *parts)
    for c in comics:
        _title(_add(root, "entry"), c, download)
    return _written(root)


def _title(entry, c, download):
    _add(entry, "title", c["title"].translate(NOT_XML).strip() or "Unnamed")
    _add(entry, "id", f"urn:panelglide:comic:{c['id']}")
    _add(entry, "updated", _time(c["added"]))
    for name in c["authors"]:
        _add(_add(entry, "author"), "name", name)
    if c["publisher"]:
        _add(entry, "publisher", c["publisher"], DC)
    if c["year"]:
        _add(entry, "issued", c["year"], DC)
    genres = {}
    for name in (*c["genres"], *c["labels"]):
        genres.setdefault(folded(name), name)
    for genre in genres.values():
        _add(entry, "category", term=genre, label=genre)
    number = f", number {c['series_index']:g}" if c["series_index"] is not None else ""
    _add(entry, "content", "\n\n".join(filter(None, (c["series"] and f"{c['series']}{number}", c["description"]))), type="text")
    here = f"/comics/{c['id']}"
    for rel, width in (("image", 800), ("image/thumbnail", 200)):
        _add(entry, "link", rel=f"http://opds-spec.org/{rel}", type="image/jpeg", href=address(f"{here}/cover", width=width, v=f"{c['fingerprint'][:8]}-{c['cover']}-{c['cover_page']}-{c['own_cover']}"))
    if download:
        name = PurePosixPath(c["path"]).name        # some apps take the file's name from the address
        _add(entry, "link", rel="http://opds-spec.org/acquisition/open-access", type=file_type(name), href=address(f"{here}/file/{quote(name, safe='')}"), length=c["size"])
    if c["kind"] == "comic" and c["pages"]:
        read = {f"{{{PSE}}}lastRead": min(c["page"] + 1, c["pages"]), f"{{{PSE}}}lastReadDate": _time(c["updated"])} if c["page"] is not None and not c["finished"] else {}
        _add(entry, "link", rel="http://vaemendis.net/opds-pse/stream", type="image/jpeg", href=f"/opds{here}/pages/{{pageNumber}}?width={{maxWidth}}", **{f"{{{PSE}}}count": c["pages"], **read})


def search_description():
    """Its names have no prefix, as KOReader does not know them otherwise."""
    root = ET.Element("OpenSearchDescription", xmlns=SEARCH)
    for name, text in (("ShortName", "PanelGlide"), ("Description", "Titles, series and authors"), ("InputEncoding", "UTF-8")):
        ET.SubElement(root, name).text = text
    ET.SubElement(root, "Url", type="application/atom+xml;profile=opds-catalog;kind=acquisition", template="/opds/search?q={searchTerms}")
    return _written(root)
