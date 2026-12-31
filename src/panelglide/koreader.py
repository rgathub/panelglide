"""KOReader's sync: what it calls a file, and its positions in a book."""
import contextlib
import hashlib
import re
import threading
from collections import Counter

from .access import file_name, limited, rule
from .archive import ArchiveError
from .busy import READING, Busy
from .chapters import EMPTY, MAX_DOCUMENT, _Cleaner
from .contents import whereabouts
from .epub import OPF, _Seen, is_one, markup, opened, within
from .pages import page_names

HERE = "PanelGlide"
MOST = 5000     # files of one user whose last place is kept
DEEPEST = 200       # elements in each other
VOID = EMPTY | {"area", "base", "col", "embed", "input", "link", "meta", "param", "source", "track"}
POINTER = re.compile(r"/body/DocFragment(?:\[(\d{1,6})\])?(?:/body(.*?))?(?:\.\d+)?", re.S)


def name_of(path):
    """An MD5 of twelve samples, as its util.partialMD5 makes it."""
    found = hashlib.md5(usedforsecurity=False)
    with open(path, "rb") as f:
        for at in (0, *(1024 << 2 * i for i in range(11))):
            f.seek(at)
            if not (sample := f.read(1024)):
                break
            found.update(sample)
    return found.hexdigest()


def learn(store, folders, tried=None):
    """Find out what KOReader calls each file. It reads little of them, but there can be tens of thousands."""
    with store.db() as db:
        new = [dict(r) for r in db.execute("SELECT c.path, c.fingerprint, l.folder FROM comics c JOIN libraries l ON l.id=c.library WHERE c.missing=0 AND l.removed=0 "
                                           "AND c.fingerprint NOT IN (SELECT fingerprint FROM files WHERE sum IS NOT NULL)")]
    for one in new:
        if tried is not None:
            if one["fingerprint"] in tried:
                continue
            tried.add(one["fingerprint"])
        try:
            store.know_file(one["fingerprint"], sum=name_of(folders.path(one)))
        except OSError:
            pass


class Learner:
    """Learns in the background, one time at once. What cannot be read is not tried again until the app starts anew."""

    def __init__(self, store, folders):
        self.store, self.folders, self.lock, self.tried = store, folders, threading.Lock(), set()

    def start(self):
        if self.lock.acquire(blocking=False):
            threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        try:
            learn(self.store, self.folders, self.tried)
        finally:
            self.lock.release()


def comic_of(store, user, document):
    """The comic or book that KOReader means, if the user may see it. Of several copies, the one read last."""
    shown, values = rule(user)
    look = f"SELECT c.id, c.path, c.uploaded FROM comics c LEFT JOIN progress p ON p.comic_id=c.id AND p.user_id=? WHERE {shown} AND c.missing=0"
    last = " ORDER BY p.updated DESC, c.added, c.id"
    with store.db() as db:
        found = db.execute(f"{look} AND c.fingerprint IN (SELECT fingerprint FROM files WHERE sum=?){last}", (user["id"], *values, document)).fetchone()
        if not found:       # a setting there: by the file's name
            every = db.execute(look + last, (user["id"], *values)).fetchall()
            # As it was downloaded, or as it is there. Not that for who sees only some titles: "Name (2)" would tell them that there is another
            for name in (lambda r: file_name(r, user), *(() if limited(user) else (lambda r: r["path"].rsplit("/", 1)[-1],))):
                found = found or next((r for r in every if hashlib.md5(name(r).encode(), usedforsecurity=False).hexdigest() == document), None)
    return found and store.seen(user, found["id"])


# --- positions ---

def _below(way):
    """What is below the body."""
    return tuple(way[next((i + 1 for i, (tag, _) in enumerate(way) if tag == "body"), 0):])


class _Ways:
    """Keeps, for each thing its parser counts, the elements down to it in the document as the file has it, with their numbers."""

    def __init__(self, *args):
        super().__init__(*args)
        self.way, self.counts, self.paths = [], [Counter()], []
        self.sought, self.before = None, None       # an element below the body, and how many were counted before it

    def _enter(self, tag):
        if len(self.way) >= DEEPEST:
            raise ArchiveError("too many elements in each other")
        self.counts[-1][tag] += 1
        self.way.append((tag, self.counts[-1][tag]))
        self.counts.append(Counter())
        if self.before is None and self.sought and self.way[-1] == self.sought[-1] and _below(self.way) == self.sought:
            self.before = self.counted()

    def _leave(self):
        self.way.pop()
        self.counts.pop()

    def _note(self, before):
        if new := self.counted() - before:
            self.paths += [tuple(self.way)] * new

    def handle_starttag(self, tag, attrs):
        before = self.counted()
        self._enter(tag)
        super().handle_starttag(tag, attrs)
        self._note(before)
        if tag in VOID:
            self._leave()

    def handle_startendtag(self, tag, attrs):
        before = self.counted()
        self._enter(tag)
        super().handle_startendtag(tag, attrs)
        self._note(before)
        self._leave()

    def handle_endtag(self, tag):
        super().handle_endtag(tag)
        if any(t == tag for t, _ in self.way):
            while self.way[-1][0] != tag:
                self._leave()
            self._leave()


class _Placed(_Ways, _Cleaner):
    """Where each numbered paragraph is."""

    def __init__(self, name, chapters):
        super().__init__(name, {}, chapters, lambda file: None)

    def counted(self):
        return self.blocks


class _Drawn(_Ways, _Seen):
    """Where each picture is."""

    def counted(self):
        return len(self.pictures)


def _fragments(book):
    """The file of each of KOReader's fragments. It has one for everything in the reading order, even what it cannot show."""
    known = {i.get("id") for i in book.package.iter(OPF + "item") if i.get("id") and i.get("href")}
    return [book.items.get(r.get("idref"), (None,))[0] for r in book.package.iter(OPF + "itemref") if r.get("idref") in known]


def _paths(book, name, found):
    """Where all is that the parser `found` counts in a document."""
    try:
        found.feed(markup(book.read(name, MAX_DOCUMENT)))
    except (ArchiveError, AssertionError):
        pass
    return [_below(p) for p in found.paths]


def _paragraphs(book, number):
    return _paths(book, book.chapters[number], _Placed(book.chapters[number], {}))


def _pages(book, name, numbers, way=()):
    """The pages of a comic that a fragment shows, with where in it they are. And which of them is the one at `way`, or the last one before it."""
    if name in numbers:         # a picture without a document
        return [(numbers[name], ())], 0
    if name not in book.number:
        return [], 0
    drawn = _Drawn()
    drawn.sought = way
    paths = _paths(book, name, drawn)
    files = [within(name, source) for source in drawn.pictures]
    found = [(numbers[file[0]], path, i) for i, (file, path) in enumerate(zip(files, paths)) if file and file[0] in numbers]
    if drawn.before is None:
        at = _before([path for _, path, _ in found], way) if way else 0
    else:
        inside = drawn.before < len(paths) and paths[drawn.before][:len(way)] == way       # it is the picture, or around it
        at = max(0, sum(i < drawn.before + inside for *_, i in found) - 1)
    return [(number, path) for number, path, _ in found], at


def _steps(way):
    """The elements in a position, until the text or what is no element."""
    found = []
    for step in way.split("/")[1:]:
        if not (m := re.fullmatch(r"([A-Za-z][\w:-]*)(?:\[(\d{1,6})\])?(?:\.\d+)?", step)):
            break
        found.append((m[1].lower(), int(m[2] or 1)))
    return tuple(found)


def _before(paths, way):
    """The paragraph this is in, or the last one before it."""
    if way in paths:
        return paths.index(way)
    best, longest = 0, 0
    for i, p in enumerate(paths):
        same = next((n for n, (a, b) in enumerate(zip(p, way)) if a != b), min(len(p), len(way)))
        if same == len(p) and same >= longest or same > longest:       # around it, or beside it
            best, longest = i, same
    return best


def _parsed(progress):
    """The fragment of a position, from 0, and the elements in it. -1 for what is no position."""
    found = POINTER.fullmatch(progress)
    return (int(found[1] or 1) - 1, _steps(found[2] or "")) if found else (-1, ())


def _pointer(fragment, path=()):
    return f"/body/DocFragment[{fragment + 1}]/body" + "".join(f"/{tag}[{n}]" for tag, n in path) + ".0"


def to_place(path, progress, percentage):
    """The part and paragraph of KOReader's position in a book, and how far in it that is."""
    with opened(path) as book:
        numbers, sizes = book.number, [book.names[name].file_size for name in book.chapters]
        fragments, (fragment, way) = _fragments(book), _parsed(progress)
        if 0 <= fragment < len(fragments):
            number = next((numbers[name] for name in fragments[fragment:] if name in numbers), len(numbers) - 1)      # after what is no part, the next one
            panel = _before(_paragraphs(book, number), way) if way else 0
        else:
            left, number, panel = percentage * sum(sizes), 0, 0
            while number < len(sizes) - 1 and left >= sizes[number]:
                left -= sizes[number]
                number += 1
            if sizes and (paths := _paragraphs(book, number)):
                panel = min(len(paths) - 1, int(left / (sizes[number] or 1) * len(paths)))
    at = whereabouts(path, None, [(number, panel, panel)])["places"][0]
    return number, panel, at["share"] if at else percentage


def to_pointer(path, number, panel):
    """KOReader's position of a paragraph. -1 is the last part, and the last paragraph."""
    with opened(path) as book:
        name = book.chapters[number]
        fragment, paths = _fragments(book).index(name), _paragraphs(book, range(len(book.chapters))[number])
    panel = max(0, len(paths) - 1) if panel < 0 else panel
    return _pointer(fragment, paths[panel] if panel < len(paths) else ())


def to_page(path, progress, percentage):
    """The page of KOReader's position in a comic that is an EPUB."""
    fragment, way = _parsed(progress)
    with opened(path) as book:
        numbers, fragments = {name: n for n, name in enumerate(book.pictures())}, _fragments(book)
        if not 0 <= fragment < len(fragments):
            return max(0, min(len(numbers) - 1, int(percentage * len(numbers))))
        for name in dict.fromkeys(fragments[fragment:]):       # after what shows no page, the next one
            pages, at = _pages(book, name, numbers, way)
            if pages:
                return pages[at][0]
            way = ()
    return max(0, len(numbers) - 1)


def to_page_pointer(path, page):
    """KOReader's position of a page of such a comic."""
    with opened(path) as book:
        numbers = {name: n for n, name in enumerate(book.pictures())}
        first = {}
        for fragment, name in enumerate(_fragments(book)):
            first.setdefault(name, fragment)
        for name, fragment in first.items():
            for i, (number, way) in enumerate(_pages(book, name, numbers)[0]):
                if number == page:
                    return _pointer(fragment, way if i else ())
    raise ArchiveError("no document shows this page")


def _has_positions(path):
    """Whether this comic is an EPUB, which KOReader opens as a book."""
    try:
        return is_one(path)
    except OSError:
        return False


# --- the last place ---

def push(store, folders, user, document, progress, percentage, device, device_id):
    comic, percentage = comic_of(store, user, document), min(1, max(0, percentage))
    if comic:
        with store.db() as db:
            done = db.execute("SELECT finished FROM progress WHERE user_id=? AND comic_id=?", (user["id"], comic["id"])).fetchone()
        if percentage >= 1 and user["near_end"]:
            if not (done and done[0]):
                store.set_finished(user["id"], comic["id"], True)
        elif comic["kind"] == "book":
            try:
                with READING.turn():
                    number, panel, share = to_place(folders.path(comic), progress, percentage)
                store.save_place(user["id"], comic["id"], number, panel, 0, share, panel)
            except (ArchiveError, OSError, IndexError, Busy):
                pass
        elif _has_positions(folders.path(comic)):
            try:
                with READING.turn():
                    page = to_page(folders.path(comic), progress, percentage)
                store.save_place(user["id"], comic["id"], page, 0)
            except (ArchiveError, OSError, Busy):
                pass
        elif progress.isdecimal() and 1 <= int(progress[:7]) <= 100_000:
            store.save_place(user["id"], comic["id"], int(progress[:7]) - 1, 0)
    return store.keep_synced(user["id"], document, progress, percentage, device, device_id, MOST), bool(comic)


def pull(store, folders, user, document):
    """The last place, as KOReader sent it while that is the newest, else as the web app has it. And whether the file is known."""
    comic, kept = comic_of(store, user, document), store.synced(user["id"], document)
    if not comic:
        return kept or {}, False
    with store.db() as db:
        place = db.execute("SELECT * FROM progress WHERE user_id=? AND comic_id=?", (user["id"], comic["id"])).fetchone()
        unread = db.execute("SELECT at FROM unread WHERE user_id=? AND comic_id=?", (user["id"], comic["id"])).fetchone()
    if not place:       # such as from before the file was known
        return kept if kept and not (unread and unread["at"] >= kept["at"]) else {}, True
    if kept and place["updated"] <= kept["at"]:
        return kept, True
    path, book = folders.path(comic), comic["kind"] == "book"

    def page_at(page):
        return to_page_pointer(path, page) if _has_positions(path) else str(page + 1)
    try:
        with READING.turn() if book or _has_positions(path) else contextlib.nullcontext():
            pages = 0 if book else len(page_names(path, comic))
            if place["finished"]:
                progress, percentage = to_pointer(path, -1, -1) if book else page_at(pages - 1), 1
            elif book:
                progress, percentage = to_pointer(path, place["page"], place["panel"]), place["share"]
                if percentage is None:
                    percentage = whereabouts(path, None, [(place["page"], place["panel"], place["panel"])])["places"][0]["share"]
            else:
                progress, percentage = page_at(place["page"]), min(1, (place["page"] + 1) / pages)
    except (ArchiveError, OSError, ValueError, IndexError, TypeError, ZeroDivisionError):      # the file is another one by now
        return {}, True
    return {"document": document, "progress": progress, "percentage": percentage, "device": HERE, "device_id": HERE, "at": place["updated"]}, True
