"""Reading lists in files of other apps (.cbl), and which titles of the library they name.

Nobody has written down what is in such a file. This reads what ComicRack, Kavita and the lists people share have in common:
a name, and for each issue its series, number, volume (the year the series began) and year."""
import re
from collections import defaultdict
from itertools import groupby
from xml.etree import ElementTree as ET

from .access import rule
from .checkup import bare
from .shelves import series_name
from .xmls import legal, parsed

MOST, MAX_FILE, MAX_OPTIONS, LONGEST = 5000, 5 * 1024 ** 2, 8, 300
PARTS = ("series", "number", "volume", "year")
YEAR = re.compile(r"\s*\((\d{4})\)\s*$")


def read(data):
    """The name of the list and its entries, each with texts for `PARTS`. ValueError, for people to read, if it is not one."""
    try:
        root = parsed(data)
    except ValueError:
        root = None
    if root is None or root.tag.rsplit("}", 1)[-1] != "ReadingList":
        raise ValueError("This is not a reading list (.cbl)")
    named = lambda e, name: e.tag.rsplit("}", 1)[-1] == name
    books = [b for box in root if named(box, "Books") for b in box if named(b, "Book")]
    if len(books) > MOST:
        raise ValueError(f"This list has more than {MOST:,} entries")
    text = lambda value: " ".join((value or "").split())[:LONGEST]
    entries = [{part: text(b.get(part.capitalize())) for part in PARTS} for b in books]
    entries = [e for e in entries if e["series"]]
    if not entries:
        raise ValueError("This list names no titles. A list that fills itself by a rule cannot be read")
    return text(next((e.text for e in root if named(e, "Name")), "")), entries


def written(name, entries):
    root = ET.Element("ReadingList")
    ET.SubElement(root, "Name").text = legal(name)
    ET.SubElement(root, "NumIssues").text = str(len(entries))
    books = ET.SubElement(root, "Books")
    for e in entries:
        ET.SubElement(books, "Book", {part.capitalize(): legal(e[part]) for part in PARTS})
    ET.indent(root)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _number(text):
    try:
        found = float(text.replace("½", ".5"))
    except ValueError:
        return None
    return found if abs(found) < 1e9 else None


def _year(text):
    return int(text) if re.fullmatch(r"[12]\d{3}", text or "") else None


def _key(name):
    """A series whatever its spelling, without the year it began and an article."""
    name = " ".join(name.split())       # the pattern is slow for a long gap
    return bare(re.sub(r"^the\s+", "", YEAR.sub("", name), flags=re.I) or name)


class Titles:
    """What a user can see, by series and number. With a library, only its titles."""

    def __init__(self, db, user, library=None):
        allowed, values = rule(user, library)
        self.issues, self.alone, keys = defaultdict(list), defaultdict(list), {}
        self.known = {}     # a list can name the same one thousands of times
        for r in db.execute(f"SELECT c.id, c.title, c.series, c.series_index, c.year FROM comics c WHERE c.missing=0 AND {allowed} ORDER BY c.path", values):
            if not r["series"]:
                self.alone[_key(r["title"])].append(r["id"])
                continue
            if r["series"] not in keys:
                name = series_name(r["series"])
                began = YEAR.search(name)
                keys[r["series"]] = _key(name), began and int(began[1])
            key, began = keys[r["series"]]
            self.issues[key, r["series_index"]].append((r["id"], r["year"], began))

    def find(self, entry):
        """`sure`, `unsure` or `missing`, and the titles it can be, the most likely first."""
        which = tuple(entry[part] for part in PARTS)
        if which not in self.known:
            self.known[which] = self._find(entry)
        return self.known[which]

    def _find(self, entry):
        key, number, year, volume = _key(entry["series"]), _number(entry["number"]), _year(entry["year"]), _year(entry["volume"])
        found = self.issues.get((key, number), []) if number is not None or not entry["number"] else []
        if not entry["number"] and (alone := self.alone.get(key)):
            alone = alone + [one[0] for one in found]
            return "sure" if len(alone) == 1 else "unsure", alone[:MAX_OPTIONS]

        def fits(one):
            _, at, began = one
            return (not year or not at or abs(year - at) <= 1) and (not volume or not began or volume == began)

        if good := [one for one in found if fits(one)]:
            if len(good) > 1:       # one that says so itself comes before those that say nothing
                exact = [one for one in good if (year and one[1] == year) or (volume and one[2] == volume)]
                good = exact if len(exact) == 1 else good
            if len(good) == 1:
                return "sure", [good[0][0]]
        found = sorted(found, key=lambda one: not fits(one))
        options = [one[0] for one in found] + self.alone.get(key, [])
        return "unsure" if options else "missing", options[:MAX_OPTIONS]


def follow(store):
    """A collection goes along when all its titles are in one other library now, or when its own was removed and they are found elsewhere."""
    with store.db() as db:
        db.execute("BEGIN IMMEDIATE")
        store.leave_removed(db)
        db.execute("UPDATE collections AS o SET library=(SELECT min(c.library) FROM collection_comics l JOIN comics c ON c.id=l.comic_id WHERE l.collection_id=o.id AND c.missing<2) "
                   "WHERE o.library IS NOT NULL AND (SELECT count(DISTINCT c.library)=1 AND min(c.library)<>o.library AND min(c.library) IN (SELECT id FROM libraries WHERE removed=0) "
                   "FROM collection_comics l JOIN comics c ON c.id=l.comic_id WHERE l.collection_id=o.id AND c.missing<2)")


def fill(store):
    """Puts titles that came since into the gaps of the lists that wait for them, each from the library of its list."""
    follow(store)
    with store.db() as db:
        waiting = db.execute("SELECT DISTINCT o.id, o.user_id, o.library FROM collections o JOIN collection_gaps g ON g.collection_id=o.id ORDER BY o.user_id").fetchall()
    for owner, theirs in groupby(waiting, key=lambda one: one["user_id"]):
        if user := store.user(owner):
            _fill(store, user, theirs)


def _fill(store, user, waiting):
    known = {}

    def titles(library):
        if library not in known:
            with store.db() as db:
                known[library] = Titles(db, user, library)
        return known[library]

    for one in waiting:
        with store.db() as db:
            gaps = db.execute("SELECT * FROM collection_gaps WHERE collection_id=? ORDER BY position, id", (one["id"],)).fetchall()
            library = one["library"]
            if library is None:     # the first that is surely found decides
                first = next((ids[0] for g in gaps for state, ids in [titles(None).find(g)] if state == "sure"), None)
                library = first and db.execute("SELECT library FROM comics WHERE id=?", (first,)).fetchone()[0]
                if not library:
                    continue
        found = [(g["id"], ids[0]) for g in gaps for state, ids in [titles(library).find(g)] if state == "sure"]
        if not found:
            continue
        with store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE collections SET library=? WHERE id=? AND library IS NULL", (library, one["id"]))
            if not db.execute("SELECT 1 FROM collections WHERE id=? AND library=?", (one["id"], library)).fetchone():      # it was decided otherwise meanwhile
                continue
            for gap, comic_id in found:
                if not (gap := db.execute("SELECT * FROM collection_gaps WHERE id=?", (gap,)).fetchone()):      # the list can have been changed meanwhile
                    continue
                db.execute("DELETE FROM collection_gaps WHERE id=?", (gap["id"],))
                db.execute("INSERT OR IGNORE INTO collection_comics VALUES (?,?,?)", (gap["collection_id"], comic_id, gap["position"]))


def export(store, user, one):
    """This list, as `Store.collections` gives it to this user, as a file."""
    rows = {r["id"]: r for r in store.library(user, only=one["comics"])} if one["comics"] else {}
    entries = []
    for key in one["comics"]:
        if r := rows.get(key):
            number, name = r["series_index"], series_name(r["series"])
            entries.append({"series": name or r["title"], "number": f"{number:g}" if name and number is not None else "",
                            "volume": began[1] if (began := YEAR.search(name)) else "", "year": str(r["year"] or "")})
    for gap in reversed(one["gaps"]):
        entries.insert(gap["at"], {part: gap[part] for part in PARTS})
    return written(one["name"], entries)
