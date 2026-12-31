"""The text of a book, cleaned so that the web app can show it as its own. Only what is listed here gets through."""
import re
from functools import lru_cache
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote

from .archive import ArchiveError, _is_page
from .epub import MAX_DOCUMENT, markup, opened, text_of, within

BLOCKS = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "dt", "dd", "pre", "blockquote", "figure", "figcaption", "div", "table", "hr"}
KEPT = BLOCKS | {"span", "br", "em", "i", "b", "strong", "small", "sub", "sup", "u", "s", "del", "ins", "q", "cite", "code", "kbd", "samp", "var", "abbr", "dfn",
                 "ul", "ol", "dl", "thead", "tbody", "tfoot", "tr", "td", "th", "caption", "section", "article", "aside", "header", "footer", "ruby", "rt",
                 "rp", "bdi", "bdo", "wbr", "a", "img"}
EMPTY = {"br", "hr", "img", "wbr"}
# With all that is in them. The text in other unknown elements stays
DROPPED = {"script", "style", "title", "template", "noscript", "iframe", "object", "audio", "video", "canvas", "form", "select", "textarea", "button"}
RENAMED = {"center": "div", "tt": "code", "strike": "s", "big": "span", "font": "span", "nav": "div", "main": "div"}
DEEPEST = 100
MOST_BLOCKS = 10_000        # what a place can hold
MOST_PICTURES = 10_000
MOST_TAGS = 300_000         # in one chapter
MOST_SHEETS = 200
MAX_CSS = 1_000_000         # of all style sheets together
LOOKS = (("i", "font-style", ("italic", "oblique")), ("b", "font-weight", ("bold", "600", "700", "800", "900")), ("c", "text-align", ("center",)),
         ("r", "text-align", ("right",)), ("caps", "font-variant", ("small-caps",)), ("u", "text-decoration", ("underline",)),
         ("up", "vertical-align", ("super",)))


def looks(css):
    """What a rule makes of text, of the few things that are kept."""
    made = set()
    for rule in css.lower().split(";"):
        name, _, value = rule.partition(":")
        name = name.strip()
        made |= {look for look, about, values in LOOKS if name == about and any(v in value[:200] for v in values)}
    return made


def sheet(css):
    """The looks of each class, from the simple rules such as `.x` and `p.x`, which are the ones that converters write.

    Without patterns that look further and further ahead: a hostile one would hold the server up."""
    found = {}
    first, *others = css.split("/*")
    css = first + "".join(other.partition("*/")[2] for other in others)
    for rule in css.split("}")[:-1]:
        selectors, _, rules = rule.rpartition("{")
        if made := looks(rules):
            for selector in selectors.rpartition("{")[2].split(","):
                if simple := re.fullmatch(r"[a-zA-Z0-9]*\.([\w-]+)", selector.strip()):
                    found.setdefault(simple[1], set()).update(made)
    return found


class _Cleaner(HTMLParser):
    def __init__(self, name, classes, chapters, picture):
        super().__init__()
        self.name, self.classes, self.chapters, self.picture = name, classes, chapters, picture
        self.out, self.open, self.dropping, self.blocks, self.pictures, self.tags = [], [], [], 0, 0, 0

    def handle_starttag(self, tag, attrs):
        self._count()
        if self.dropping or tag in DROPPED:
            if tag in DROPPED and len(self.dropping) < DEEPEST:
                self.dropping.append(tag)
            return
        self._start(tag, attrs, False)

    def handle_startendtag(self, tag, attrs):
        self._count()
        if not self.dropping and tag not in DROPPED:
            self._start(tag, attrs, True)

    def handle_endtag(self, tag):
        if self.dropping:
            if tag in self.dropping:
                del self.dropping[len(self.dropping) - 1 - self.dropping[::-1].index(tag):]
            return
        tag = RENAMED.get(tag, tag)
        if tag in self.open:
            while (last := self.open.pop()) != tag:
                self.out.append(f"</{last}>")
            self.out.append(f"</{tag}>")

    def handle_data(self, data):
        if not self.dropping:
            self.out.append(escape(data, quote=False))

    def _count(self):
        self.tags += 1
        if self.tags > MOST_TAGS:
            raise ArchiveError("this chapter has too many parts")

    def finished(self):
        self.close()
        return "".join(self.out) + "".join(f"</{tag}>" for tag in reversed(self.open))

    def _start(self, tag, attrs, ended):
        attrs = {name: value or "" for name, value in reversed(attrs)}      # the first of two counts
        if tag == "image":      # of an SVG, as many covers are
            tag, attrs = "img", {"src": attrs.get("xlink:href") or attrs.get("href") or ""}
        tag = RENAMED.get(tag, tag)
        if tag not in KEPT or len(self.open) >= DEEPEST:
            if tag not in KEPT and (key := attrs.get("id")):       # such as the body, which a contents table can lead to
                self.out.append(f'<span id="b-{escape(key)}"></span>')
            return
        kept = self._attributes(tag, attrs)
        if kept is None:
            return
        if tag in BLOCKS and self.blocks < MOST_BLOCKS:
            kept["data-p"] = str(self.blocks)
            self.blocks += 1
        self.out.append(f"<{tag}" + "".join(f' {name}="{escape(value)}"' for name, value in kept.items()) + ">")
        if tag in EMPTY:
            return
        if ended:
            self.out.append(f"</{tag}>")
        else:
            self.open.append(tag)

    def _attributes(self, tag, attrs):
        kept = {}
        if key := attrs.get("id") or (attrs.get("name") if tag == "a" else None):
            kept["id"] = f"b-{key}"     # the app has names of its own
        if re.fullmatch(r"[A-Za-z]{2,8}(-[A-Za-z0-9]{1,8}){0,4}", lang := attrs.get("lang") or attrs.get("xml:lang") or ""):
            kept["lang"] = lang
        if attrs.get("dir") in ("ltr", "rtl", "auto"):
            kept["dir"] = attrs["dir"]
        made = looks(attrs.get("style", "")).union(*(self.classes.get(c, ()) for c in attrs.get("class", "").split()))
        if made:
            kept["class"] = " ".join(f"b-{name}" for name, *_ in LOOKS if name in made)
        if tag in ("td", "th"):
            kept |= {name: attrs[name] for name in ("colspan", "rowspan") if re.fullmatch(r"[1-9]\d?", attrs.get(name, ""))}
        if tag == "ol" and re.fullmatch(r"\d{1,6}", attrs.get("start", "")):
            kept["start"] = attrs["start"]
        if tag == "img":
            found = within(self.name, attrs.get("src", ""))
            if not found or self.pictures >= MOST_PICTURES or not (address := self.picture(found[0])):
                return None
            self.pictures += 1
            kept |= {"src": address, "alt": attrs.get("alt", "")}
        if tag == "a" and "href" in attrs and (found := within(self.name, attrs["href"])) and found[0] in self.chapters:
            kept |= {"href": "#", "data-chapter": str(self.chapters[found[0]]), "data-to": found[1]}
        return kept


def cleaned(book, number, classes, picture):
    """The HTML of a chapter of an open book, whose blocks are numbered. `picture` gives the address of one, or None to leave it out."""
    name = book.chapters[number]
    cleaner = _Cleaner(name, classes, book.number, picture)
    try:
        cleaner.feed(markup(book.read(name, MAX_DOCUMENT)))
    except AssertionError as e:     # Python before 3.13 stops at some malformed declarations
        raise ArchiveError(f"cannot read {name}: {e}") from e
    return cleaner.finished()


def chapter(path, number, address):
    """The HTML of a chapter. `address` is where the pictures are, to which their name is added."""
    with opened(path) as book:
        if not 0 <= number < len(book.chapters):
            raise IndexError(number)
        classes, left = {}, MAX_CSS
        sheets = dict.fromkeys(name for name, kind, _ in book.items.values() if kind == "text/css")
        for name in list(sheets)[:MOST_SHEETS]:
            if (size := book.names[name].file_size) <= left:
                left -= size        # also when it cannot be read
                try:
                    css = book.read(name, size)
                    for key, made in sheet(text_of(css)).items():
                        classes.setdefault(key, set()).update(made)
                except ArchiveError:        # it is still readable
                    pass
        return cleaned(book, number, classes, lambda file: address + quote(file, safe="") if file in book.names and _is_page(file) else None)


def picture(path, name):
    """A picture in a book, as it is in the file, and its type."""
    with opened(path) as book:
        if name not in book.names or not _is_page(name):
            raise IndexError(name)
        kind = name.rsplit(".", 1)[-1].lower()
        return book.read(name, MAX_PICTURE), f"image/{'jpeg' if kind == 'jpg' else kind}"


MAX_PICTURE = 50_000_000
MOST_ENTRIES = 5000
MOST_LINKS = 4 * MOST_ENTRIES     # some lead nowhere


@lru_cache(maxsize=16)
def _own(path, _size, _changed):
    """What the book's own list of contents leads to, and how long each chapter is."""
    with opened(path) as book:
        chapters = book.number
        try:
            found = _nav(book) or _ncx(book)
        except ArchiveError:
            found = []
        entries = [{"title": " ".join(title.split())[:300], "chapter": chapters[at[0]], "to": at[1], "depth": min(depth, 5)}
                   for title, at, depth in found if at and at[0] in chapters and title.strip()][:MOST_ENTRIES]
        return entries, [book.names[name].file_size for name in book.chapters]


def contents(path, made=None):
    """The list of contents, as {title, chapter, to, depth}, and how long each chapter is, to tell how far one is.

    `few` tells that the book's own list is of little use. Then the one that was `made`, if any, takes its place."""
    stat = Path(path).stat()
    own, sizes = _own(str(path), stat.st_size, stat.st_mtime_ns)
    entries, few = [dict(e) for e in own], len(own) <= 2
    if few and made:
        entries = [e for e in made if e["chapter"] < len(sizes)]
    return {"few": few, "made": bool(few and made), "contents": entries or [{"title": f"Part {i + 1}", "chapter": i, "to": "", "depth": 0} for i in range(len(sizes))],
            "sizes": list(sizes)}


def _ncx(book):
    name = book.items[book.toc][0] if book.toc in book.items else next((n for n, kind, _ in book.items.values() if kind == "application/x-dtbncx+xml"), None)
    if not name:
        return []
    found, tail = [], lambda e: e.tag.rsplit("}", 1)[-1]

    def walk(parent, depth):
        for point in parent:
            if tail(point) == "navPoint":
                label = next((e for e in point if tail(e) == "navLabel"), None)
                source = next((e.get("src") for e in point if tail(e) == "content"), None)
                if label is not None and source and len(found) < MOST_LINKS:
                    found.append(("".join(label.itertext()), within(name, source), depth))
                if depth < DEEPEST:
                    walk(point, depth + 1)
    for part in book.xml(name):
        if tail(part) == "navMap":
            walk(part, 0)
    return found


class _Nav(HTMLParser):
    """The links in the list of contents of an EPUB 3."""

    def __init__(self):
        super().__init__()
        self.found, self.depth, self.inside, self.link = [], -1, False, None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "nav":
            self.inside = "toc" in (attrs.get("epub:type") or "toc").split() and not self.found
        elif self.inside and tag == "ol":
            self.depth += 1
        elif self.inside and tag == "a" and attrs.get("href"):
            self.link = [attrs["href"], []]

    def handle_endtag(self, tag):
        if tag == "nav":
            self.inside, self.depth = False, -1
        elif self.inside and tag == "ol":
            self.depth -= 1
        elif tag == "a" and self.link:
            if len(self.found) < MOST_LINKS:
                self.found.append((self.link[0], "".join(self.link[1]), max(0, self.depth)))
            self.link = None

    def handle_data(self, data):
        if self.link:
            self.link[1].append(data)


def _nav(book):
    name = next((name for name, _, marks in book.items.values() if "nav" in marks), None)
    if not name:
        return []
    parser = _Nav()
    try:
        parser.feed(markup(book.read(name, MAX_DOCUMENT)))
    except AssertionError:
        return []
    return [(title, within(name, href), depth) for href, title, depth in parser.found]
