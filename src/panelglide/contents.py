"""Finds the chapters of books that have no contents table, or a poor one. What it finds is kept in the database, never in the file."""
import contextlib
import logging
import math
import re
import threading
import time
from bisect import bisect_left, bisect_right
from collections import Counter
from html.parser import HTMLParser
from itertools import accumulate
from typing import NamedTuple

from .archive import ArchiveError
from .chapters import EMPTY, MOST_ENTRIES, cleaned, contents
from .epub import opened

log = logging.getLogger(__name__)

FEWEST = 3                  # with fewer finds there is no table
FEW = 2                     # a table of its own with no more entries than this may be replaced
LONGEST, LABEL_LONGEST = 120, 80      # letters in a heading, and in a line that begins a chapter
NEAR = 200                  # letters between two entries of a list
APART = 4000                # letters between plain numbers, or they are those of pages
MAX_BOOK = 60_000_000

ONES = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
ROMAN = re.compile(r"(?=[IVXLC])(C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})", re.I)
VALUES = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}
WORDS = "|".join((*(f"(?:{ten})(?:[ -](?:{'|'.join(ONES[:9])}))?" for ten in TENS), *reversed(ONES)))
NUMBER = rf"\d{{1,3}}|[ivxlc]{{1,9}}|{WORDS}"
PARTS = "part|book|volume|act|partie|teil|parte|deel|часть"
UNITS = "chapter|section|canto|letter|stave|lesson|episode|chapitre|kapitel|capítulo|capitulo|capitolo|hoofdstuk|kapittel|rozdział|глава"
LABEL = re.compile(rf"({PARTS}|{UNITS})\s+({NUMBER})(?![\w'’])\s*([.:)—–-]*)\s*(.*)", re.I)
NAMED = re.compile(r"(?:prologue|epilogue|introduction|preface|foreword|afterword|acknowledge?ments|appendix(?: [a-z0-9])?|conclusion|interlude|about the authors?"
                   r"|author['’]s note|prolog|epilog|vorwort|nachwort|prólogo|epílogo|introducción)(?:\s*[:.—–-]\s*\S.*)?", re.I)
PLAIN = re.compile(rf"({NUMBER})[.)]?", re.I)
NUMBERED = (re.compile(rf"({NUMBER})[.:)]\s*([^\W\d_].*)", re.I), re.compile(r"([IVXLC]{2,9}|\d{1,3})\s+([^\W\d_].*)"))      # "IV. The hill", "IV The hill"
QUOTES = "\"'“”‘’«»„-—–"


def number(said):
    """The value of a number in digits, Roman numerals or English words, or None."""
    said = said.lower()
    if said.isdecimal():
        return int(said)
    if said in ONES:
        return ONES.index(said) + 1
    ten, _, one = said.replace("-", " ").partition(" ")
    if ten in TENS and (not one or one in ONES[:9]):
        return 10 * (TENS.index(ten) + 2) + (ONES.index(one) + 1 if one else 0)
    if said and ROMAN.fullmatch(said):
        values = [VALUES[c] for c in said]
        return sum(-v if v < max(values[i + 1:], default=0) else v for i, v in enumerate(values))
    return None


class Block(NamedTuple):
    panel: int
    tag: str
    text: str
    start: int      # how many letters come before it
    first: bool = False


class _Blocks(HTMLParser):
    """Reads what `chapters` cleaned, in which every element is closed."""

    def __init__(self):
        super().__init__()
        self.found, self.open, self.letters = [], [], 0

    def handle_starttag(self, tag, attrs):
        if tag == "br":
            self._add(" ")
        inside = self.open[-1] if self.open else None
        if panel := dict(attrs).get("data-p"):
            inside = [int(panel), tag, [], self.letters]
            self.found.append(inside)
        if tag not in EMPTY:
            self.open.append(inside)

    def handle_endtag(self, tag):
        if self.open:
            self.open.pop()

    def handle_data(self, data):
        self._add(data)
        self.letters += len(data)

    def _add(self, data):
        if self.open and self.open[-1]:
            self.open[-1][2].append(data)


def blocks(html):
    """The paragraphs and headings of a cleaned chapter, each with the text that is in no smaller one."""
    parser = _Blocks()
    parser.feed(html)
    parser.close()
    return [Block(panel, tag, " ".join("".join(text).split()), start) for panel, tag, text, start in parser.found]


class _Spots(HTMLParser):
    """Where the paragraphs and the places with a name are in a cleaned chapter, in order, and how many letters come before."""

    def __init__(self):
        super().__init__()
        self.paragraphs, self.named, self.seen, self.letters = {}, {}, 0, 0
        self.open, self.waiting = [], []       # whether each open element is in a paragraph, and names of what has no text yet

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.seen += 1
        if panel := attrs.get("data-p"):
            self.paragraphs[int(panel)] = (self.seen, self.letters)
            for name in self.waiting:       # a section begins where its heading does
                self.named[name] = self.seen
            self.waiting = []
        inside = bool(panel) or bool(self.open and self.open[-1])
        if (name := attrs.get("id", "").removeprefix("b-")) and name not in self.named:
            self.named[name] = self.seen
            if not inside:
                self.waiting.append(name)
        if tag not in EMPTY:
            self.open.append(inside)

    def handle_endtag(self, tag):
        if self.open:
            self.open.pop()

    def handle_data(self, data):
        self.letters += len(data)
        if data.strip():
            self.waiting = []


def _ends(some, named):
    """For finding the last of these entries of a chapter at a place: those that begin at a paragraph, and those at a letter.

    For each kind the places in order, and for each number of them the last entry, -1 for none. `named`: the letter where each name is, None if the chapter was not read."""
    panels = sorted((e["panel"], i) for i, e in some if e.get("panel"))
    letters = sorted((named.get(e["to"], 0) if named is not None else 0, i) for i, e in some if not e.get("panel") and (named is not None or not e["to"]))
    return [([at for at, _ in found], [-1, *accumulate((i for _, i in found), max)]) for found in (panels, letters)]


def whereabouts(path, made, spots, most=None):
    """The entry of the contents, and how far in the book, for each of these (chapter, paragraph, last paragraph on the screen).

    None for a place that is not in the book. It agrees with what the reader shows.
    `read` is how many bytes of text were read for this, which is no more than `most` and one chapter."""
    table = contents(path, made)
    entries, sizes, places, read, starts, before, total = table["contents"], table["sizes"], [], {}, {}, {}, 0
    ends = {}
    here, below, whole = {}, [0, *accumulate(sizes)], sum(sizes) or 1
    for i, e in enumerate(entries):
        here.setdefault(e["chapter"], []).append((i, e))
    with opened(path) as book:
        read_too = set()       # of a huge book not all, the last of the spots first: that is where the reader is
        for chapter in dict.fromkeys(chapter for chapter, _, _ in reversed(spots) if chapter < len(sizes)):
            size = book.names[book.chapters[chapter]].file_size
            if total + size > (MAX_BOOK if most is None else most) and read_too:
                break
            total += size
            read_too.add(chapter)
        for chapter, panel, upto in spots:
            if chapter >= len(sizes):
                places.append(None)
                continue
            if chapter not in read:
                read[chapter] = _Spots()
                if chapter in read_too:
                    with contextlib.suppress(ArchiveError):        # the others may be fine
                        read[chapter].feed(cleaned(book, chapter, {}, lambda name: None))
                        read[chapter].close()
                numbers, first = sorted(read[chapter].paragraphs), math.inf
                after = [first := min(first, read[chapter].paragraphs[p][0]) for p in reversed(numbers)][::-1]
                starts[chapter] = numbers, after
                before[chapter] = max((i for at, some in here.items() if at < chapter for i, _ in some[-1:]), default=-1)
                ends[chapter] = _ends(here.get(chapter, ()), read[chapter].named if chapter in read_too else None)
            text = read[chapter]
            numbers, firsts = starts[chapter]
            next_one = bisect_right(numbers, upto)
            after = firsts[next_one] if next_one < len(numbers) else text.seen + 1
            (panels, by_panel), (letters, by_letter) = ends[chapter]
            entry = max(before[chapter], by_panel[bisect_right(panels, upto)], by_letter[bisect_left(letters, after)])
            part = text.paragraphs.get(panel, (0, 0))[1] / text.letters if text.letters else 0
            places.append({"entry": entry, "title": entries[entry]["title"] if entry >= 0 else "",
                           "share": (below[chapter] + sizes[chapter] * part) / whole})
    return {"entries": len(entries), "places": places, "read": total}


class _Line(NamedTuple):
    chapter: int
    panel: int
    text: str
    start: int
    after: str          # the next block, when it follows at once and is short
    after_panel: int
    level: int = 0      # of a heading


def _named(line):
    """Its text, with the name that stands on the next line."""
    label = LABEL.fullmatch(line.text)
    alone = (label and not label[4]) or PLAIN.fullmatch(line.text)
    then = line.after
    if alone and then and len(then) <= LABEL_LONGEST and _is_name(then) and then[-1] not in "!?…" and not _starts(then):
        return f"{line.text.rstrip('.:')}: {then}", True
    return line.text, False


def _count(text):
    """The number this line has in front, if it is only that number, or that and a name."""
    if plain := PLAIN.fullmatch(text):
        return number(plain[1])
    if len(text) <= LABEL_LONGEST and (named := NUMBERED[0].fullmatch(text) or NUMBERED[1].fullmatch(text)) and _is_name(named[2]):
        return number(named[1])
    return None


def _is_name(text):
    """Whether this can be the name of a chapter. A line of a sentence that was broken is none."""
    return any(map(str.isalpha, text)) and not text[0].islower() and text[-1] not in ".,;:" and not any(quote in text for quote in '"“”«»„') and text[0] not in QUOTES


def _starts(text):
    """Whether this line begins a chapter or a part, and not a sentence."""
    if len(text) > LABEL_LONGEST:
        return False
    if NAMED.fullmatch(text):
        return True
    label = LABEL.fullmatch(text)
    return bool(label and number(label[2]) is not None and (label[3] or not label[4] or not label[4][0].islower()))


def _without_lists(lines):
    """Without those that stand close together, as in a list of the chapters: only what is before the text itself stays."""
    kept, run = [], []
    ends = [b.start - a.start < NEAR for a, b in zip(lines, lines[1:])] + [False]
    later = Counter(line.text.casefold() for line in lines)
    for line, near in zip(lines, ends):
        later[line.text.casefold()] -= 1
        run.append(line)
        if not near:
            if len(run) > FEWEST:
                kept += [] if later[line.text.casefold()] else [line]
            else:
                kept += run
            run = []
    return kept


def _counting(lines):
    """Numbered lines, if they count up from the beginning and are too far apart to be those of pages."""
    kept, before = [], 0        # how many there were when it last began again
    for line in lines:
        value, last = _count(line.text), _count(kept[-1].text) if kept else 0
        if value in (last + 1, last + 2):
            kept.append(line)
        elif before and value in (_count(kept[before - 1].text) + 1, _count(kept[before - 1].text) + 2):        # it had not begun again
            kept[before:], before = [line], 0
        elif value == 1 and last != 1:
            before = len(kept)
            kept.append(line)
    if len(kept) < FEWEST or (kept[-1].start - kept[0].start) / (len(kept) - 1) < APART:
        return []
    return kept


def found_in(path):
    """The chapters of this book as entries of a contents table, or none if there is too little to go on."""
    headings, starts, plain, tops, before = [], [], [], [], 0
    with opened(path) as book:
        if sum(book.names[name].file_size for name in book.chapters) > MAX_BOOK:
            return []
        for chapter in range(len(book.chapters)):
            try:
                every = blocks(cleaned(book, chapter, {}, lambda name: None))
            except ArchiveError:        # the others may be fine
                continue
            shown = [b for b in every if b.text]
            length = shown[-1].start + len(shown[-1].text) if shown else 0
            for i, block in enumerate(shown):
                if len(block.text) > LONGEST or not any(map(str.isalnum, block.text)):
                    continue
                after = shown[i + 1] if i + 1 < len(shown) and len(shown[i + 1].text) <= LONGEST else None
                line = _Line(chapter, block.panel, block.text, before + block.start, after.text if after else "", after.panel if after else -1,
                             int(block.tag[1]) if block.tag in ("h1", "h2", "h3") else 0)
                if line.level:
                    headings.append(line)
                if block.tag in ("td", "th"):
                    continue
                if _starts(block.text):
                    starts.append(line)
                    continue
                if _count(block.text) is not None:
                    plain.append(line)
                if not PLAIN.fullmatch(block.text) and i == 0 and length >= 500 and len(block.text) <= LABEL_LONGEST and _is_name(block.text):
                    tops.append(line)
            before += length + 1

    def not_everywhere(lines):      # the title of the book on every page
        times = Counter(line.text.casefold() for line in lines)
        return [line for line in lines if times[line.text.casefold()] < FEWEST or _starts(line.text)]
    headings = not_everywhere(headings)
    if len(headings) >= FEWEST:
        chosen = headings
        levels = {level: depth for depth, level in enumerate(sorted({line.level for line in chosen}))}
        depth = lambda line: levels[line.level]
    else:
        starts, tops = _without_lists(starts), not_everywhere(tops)
        counted = []
        if sum(bool(LABEL.fullmatch(line.text)) for line in starts) < FEWEST:
            plain = _without_lists(plain)       # the numbers of printed pages can stand between chapters with a name
            counted = max(_counting(plain), _counting([line for line in plain if not PLAIN.fullmatch(line.text)]), key=len)
        tops = tops if len(tops) >= FEWEST and len(counted) < len(tops) / 2 else []
        chosen = sorted({(line.chapter, line.panel): line for line in (*tops, *starts, *counted)}.values())
        if sum(not NAMED.fullmatch(line.text) for line in chosen) < FEWEST:
            return []
        inside, parted = set(), False       # chapters belong to a part once there was one
        for line in chosen:
            if label := LABEL.fullmatch(line.text):
                if re.fullmatch(PARTS, label[1], re.I):
                    parted = True
                elif parted:
                    inside.add((line.chapter, line.panel))
        depth = lambda line: int((line.chapter, line.panel) in inside)
    entries, taken = [], set()
    for line in chosen:
        if (line.chapter, line.panel) in taken:
            continue
        title, both = _named(line)
        if both:
            taken.add((line.chapter, line.after_panel))
        entries.append({"title": title, "chapter": line.chapter, "to": "", "panel": line.panel, "depth": depth(line)})
    return entries[:MOST_ENTRIES] if len(entries) >= FEWEST else []


class Finder:
    """Finds the chapters of all books of a library, in the background, one library at a time."""

    def __init__(self, store, folders):
        self.store, self.folders, self.lock, self.states = store, folders, threading.Lock(), {}
        self.turn = threading.Lock()

    def state(self, library):
        return self.states.get(library)

    def start(self, library):
        with self.lock:
            if (self.states.get(library) or {}).get("active"):
                return
            state = self.states[library] = {"active": True, "done": 0, "of": 0, "made": 0}
        threading.Thread(target=self._run, args=(library, state), daemon=True).start()

    def stop(self, library):
        if state := self.states.get(library):
            state["active"] = False

    def _run(self, library, state):
        try:
            with self.turn:
                books = self.store.books_to_look_at(library)
                state["of"] = len(books)
                for book in books:
                    if not state["active"]:
                        return
                    begun = time.monotonic()
                    try:
                        state["made"] += bool(look(self.store, self.folders.path(book), book, again=False))
                    except (ArchiveError, OSError):     # it is gone, or cannot be read
                        pass
                    except Exception:      # one odd book must not keep the others from it
                        log.exception("cannot find the chapters of %s", book["path"])
                    state["done"] += 1
                    time.sleep(min(1, (time.monotonic() - begun) / 2))        # others want to read meanwhile
        finally:
            state["active"] = False


def look(store, path, comic, again=True):
    """Finds the chapters of a book, unless it has a good table of its own, and keeps them. Returns them, or None for a good table.

    Without `again`, what a person did with this book meanwhile stays."""
    found = found_in(path) if contents(path)["few"] else None
    store.keep_contents(comic, found, again)
    return found
