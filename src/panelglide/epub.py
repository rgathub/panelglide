"""What is in an EPUB: its documents in order, its pictures, and whether it is a comic or a book."""
import codecs
import posixpath
import re
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit

from .archive import MAX_PAGE_BYTES, ArchiveError, _is_page, _member, _zip, natural_key
from .xmls import parsed

CONTAINER = "META-INF/container.xml"
OPF = "{http://www.idpf.org/2007/opf}"
FONTS = ("http://www.idpf.org/2008/embedding", "http://ns.adobe.com/pdf/enc#RC")      # only obfuscated, which hides no text
MAX_XML = 5_000_000
MAX_DOCUMENT = 10_000_000
PAGE = 1000          # bytes. A smaller picture is a line or a dot in a text, and no page of a comic
PICTURES, TIMES, LETTERS = 8, 5, 60     # a comic has this many pictures, that much larger than its text, with fewer letters for each
TEXTS = (".xhtml", ".html", ".htm", ".xml")
MOST_DOCUMENTS = 20_000      # in the reading order
MAX_TEXT = 20_000_000       # of all documents of a comic, which only show its pages
MOST_SHOWN = 10_000         # pictures in one document
MAX_NAME = 1000     # of a file in the archive. A document can repeat a long one without end
ENCODINGS = re.compile(r"utf-(8|16|32)|ascii$|iso8859|cp\d|koi8|mac-|big5|gb|shift_jis|euc_|iso2022_|johab$|tis-620$")      # not punycode, which takes hours
LOCKED = "This EPUB is copy-protected, so it cannot be opened"


def text_of(data):
    """The text of a document, in the encoding it says it has."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", "replace")
    said = re.match(rb"\s*<\?xml[^>]*encoding=[\"']([\w.:-]{1,40})[\"']", data)
    try:
        encoding = codecs.lookup(said[1].decode() if said else "utf-8-sig").name
        if not ENCODINGS.match(encoding):
            raise LookupError(encoding)
        return data.decode(encoding, "replace").removeprefix("\ufeff")
    except LookupError:
        return data.decode("utf-8", "replace")


# A "<" without its ">". One in quotes does not close it. "(?>" keeps this from trying again and again
OPEN = re.compile(r"""<(?!(?>[^<>"']*(?:"[^"<]*"[^<>"']*|'[^'<]*'[^<>"']*)*)>)""")


def closed(text):
    """This HTML for HTMLParser, without comments, and with each "<" that no ">" closes as a character."""
    for start, end in (("<!--", "-->"), ("<![CDATA[", "]]>")):      # the parser shows neither
        first, *others = text.split(start)
        text = first + "".join(other.partition(end)[2] for other in others)
    return OPEN.sub("&lt;", text.replace("<!--", "&lt;!--").replace("<![", "&lt;!["))       # what is left came together just now


def markup(data):
    """The text of a document for HTMLParser.

    A document of nothing but "<" would keep the parser busy for hours. In a sound one each is closed."""
    return closed(text_of(data))


def within(base, href):
    """The name in the archive that `href` in the file `base` leads to, and the place in it. None if that is outside the archive."""
    try:
        parts = urlsplit(href.strip())
    except ValueError:
        return None
    if parts.scheme or parts.netloc or parts.path.startswith("/"):
        return None
    name = posixpath.normpath(posixpath.join(posixpath.dirname(base), unquote(parts.path))) if parts.path else base
    return None if name.startswith("..") else (name, unquote(parts.fragment))


class _Seen(HTMLParser):
    """The pictures of a document, and how many letters of text it shows."""
    SKIP = {"script", "style", "title"}

    def __init__(self):
        super().__init__()
        self.pictures, self.letters, self.skipping = [], 0, 0

    def handle_startendtag(self, tag, attrs):       # an empty element, which hides nothing after it
        self._picture(tag, attrs)

    def handle_starttag(self, tag, attrs):
        self.skipping += tag in self.SKIP
        self._picture(tag, attrs)

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skipping = max(0, self.skipping - 1)

    def handle_data(self, data):
        if not self.skipping:
            self.letters += sum(map(str.isalnum, data))

    def _picture(self, tag, attrs):
        attrs = dict(attrs)
        if source := attrs.get("src") if tag == "img" else (attrs.get("xlink:href") or attrs.get("href")) if tag == "image" else None:
            if len(self.pictures) < MOST_SHOWN:
                self.pictures.append(source)


class Epub:
    """An open EPUB. Use `opened`, which turns what a broken file leads to into an ArchiveError."""

    def __init__(self, z):
        self.z = z
        self.names = {i.filename: i for i in z.infolist() if not i.is_dir() and len(i.filename) <= MAX_NAME}
        container = self.xml(CONTAINER)
        root = next((e.get("full-path") for e in container.iter() if e.tag.rsplit("}", 1)[-1] == "rootfile" and e.get("full-path")), None)
        if not root:
            raise ArchiveError("this EPUB does not say what is in it")
        self.opf, self.package = root, self.xml(root)
        self.items = {}     # by id: name in the archive, type, properties
        for item in self.package.iter(OPF + "item"):
            if (found := within(root, item.get("href") or "")) and found[0] in self.names:
                self.items[item.get("id")] = found[0], (item.get("media-type") or "").lower(), (item.get("properties") or "").split()
        spine = next(self.package.iter(OPF + "spine"), None)
        order = [self.items[r.get("idref")][0] for r in spine.iter(OPF + "itemref") if r.get("idref") in self.items] if spine is not None else []
        if len(order) > MOST_DOCUMENTS:
            raise ArchiveError("this EPUB has too many parts")
        self.spine = list(dict.fromkeys(order))
        documents = {name for name, kind, _ in self.items.values() if kind in ("application/xhtml+xml", "text/html", "text/x-oeb1-document")}
        self.chapters = [name for name in self.spine if name in documents or name.lower().endswith(TEXTS)]
        self.number = {name: i for i, name in enumerate(self.chapters)}
        self.toc = spine.get("toc") if spine is not None else None
        self.direction = "rtl" if spine is not None and spine.get("page-progression-direction") == "rtl" else "ltr"

    def read(self, name, most):
        info = self.names.get(name)
        if not info:
            raise ArchiveError(f"not in this EPUB: {name}")
        if info.file_size > most:
            raise ArchiveError(f"too large: {name}")
        return _member(self.z, info, most)

    def xml(self, name):
        try:
            return parsed(self.read(name, MAX_XML), doctype=True)
        except ValueError as e:
            raise ArchiveError(f"cannot read {name}: {e}") from e

    def locked(self):
        """Whether more than its fonts is encrypted."""
        if "META-INF/encryption.xml" not in self.names:
            return False
        for data in self.xml("META-INF/encryption.xml").iter():
            if data.tag.endswith("}EncryptedData"):
                method = next((e.get("Algorithm") for e in data if e.tag.endswith("}EncryptionMethod")), None)
                if method not in FONTS:
                    return True
        return False

    def seen(self, name):
        found = _Seen()
        try:
            found.feed(markup(self.read(name, MAX_DOCUMENT)))
            found.close()
        except AssertionError:      # Python before 3.13 stops at some malformed declarations
            pass
        return found

    def pictures(self):
        """The pages of a comic: each picture once, in the order they are shown. Where the documents show none, by name."""
        if self.long():
            raise ArchiveError("this EPUB has too much text for a comic")
        shown = {}
        for name in self.spine:
            if _is_page(name):
                shown[name] = True
            elif name in self.number:
                for source in dict.fromkeys(self.seen(name).pictures):
                    if (found := within(name, source)) and found[0] in self.names and _is_page(found[0]):
                        shown[found[0]] = True
        return list(shown) or sorted(filter(_is_page, self.names), key=natural_key)

    def cover(self):
        """The name of its cover picture, or of the first one it shows."""
        named = next((name for name, _, marks in self.items.values() if "cover-image" in marks), None)
        if not named:
            key = next((m.get("content") for m in self.package.iter(OPF + "meta") if m.get("name") == "cover"), None)
            named = self.items[key][0] if key in self.items else None
        if named and _is_page(named):
            return named
        left = MAX_DOCUMENT
        for name in self.chapters[:5]:
            left -= self.names[name].file_size
            if left < 0:
                break
            for source in self.seen(name).pictures:
                if (found := within(name, source)) and found[0] in self.names and _is_page(found[0]):
                    return found[0]
        return None

    def long(self):
        """Whether its documents are more than those of a comic can be, and would take long to read."""
        return sum(self.names[name].file_size for name in self.chapters) > MAX_TEXT

    def is_comic(self):
        pictures = [i for name, i in self.names.items() if _is_page(name) and i.file_size >= PAGE]
        texts = sum(i.file_size for name, i in self.names.items() if name.lower().endswith(TEXTS))
        if len(pictures) < PICTURES or sum(i.file_size for i in pictures) < TIMES * texts or self.long():
            return False
        letters, most = 0, LETTERS * len(pictures)
        for name in self.chapters:
            letters += self.seen(name).letters
            if letters >= most:
                return False
        return True


class opened:
    """`with opened(path) as book:`"""

    def __init__(self, path):
        self.zip = _zip(path)

    def __enter__(self):
        z = self.zip.__enter__()
        try:
            return Epub(z)
        except BaseException as e:
            if not self.zip.__exit__(type(e), e, e.__traceback__):
                raise
            raise ArchiveError(str(e)) from e

    def __exit__(self, *error):
        return self.zip.__exit__(*error)


def is_epub(z):
    return CONTAINER in z.namelist()


def cover(path):
    """The cover picture of a book, as it is in the file."""
    with opened(path) as book:
        name = book.cover()
        if not name:
            raise ArchiveError("this book has no cover")
        return book.read(name, MAX_PAGE_BYTES)


def is_one(path):
    """Whether this file is an EPUB, whatever its name."""
    try:
        with _zip(path) as z:
            return is_epub(z)
    except ArchiveError:
        return False


def look(path, details=lambda package: {}):
    """What this EPUB is: a "comic", a "book", or "locked". Also its reading direction, its number of chapters, and what `details` finds in its package."""
    with opened(path) as book:
        kind = "locked" if book.locked() else "comic" if book.is_comic() else "book"
        return {"kind": kind, "direction": book.direction, "chapters": len(book.chapters), "details": details(book.package)}
