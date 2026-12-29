"""The lists that other apps ask for, in parts. Each reads only what it shows, as there can be tens of thousands of titles."""
import hashlib
import json
import unicodedata
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from .access import file_name, rule
from .accounts import runs
from .archive import ArchiveError, natural_key
from .pages import page_names
from .shelves import folded, series_key, series_name

PART = 50
LONG = 200      # from here on a list asks for a letter first
RECENT = 500
LETTERS = {**{c: c.upper() for c in "abcdefghijklmnopqrstuvwxyz"}, "0": "0–9", "other": "Other"}


def letter(name):
    """Under which one a name is, whatever its accents."""
    first = next((c for c in unicodedata.normalize("NFKD", name) if c.isalnum()), "").lower()
    return "0" if first.isdigit() else first if first in LETTERS else "other"


def may_download(user):
    return runs(user) or bool(user["download"])


class Catalog:
    """What one user finds. Without the right to download there are no books, as other apps cannot open them in any other way."""

    def __init__(self, store, folders, user, books=None):
        self.store, self.folders, self.user = store, folders, user
        self.books = may_download(user) if books is None else books

    def _rule(self, library=None):
        shown, values = rule(self.user, library)
        return f"{shown} AND c.missing=0" + ("" if self.books else " AND c.kind='comic'"), values

    def _rows(self, columns, library=None, more="", values=(), join="", joined=()):
        shown, allowed = self._rule(library)
        with self.store.db() as db:
            return db.execute(f"SELECT {columns} FROM comics c {join} WHERE {shown} {more}", (*joined, *allowed, *values)).fetchall()

    def libraries(self):
        """Those with something in them for this user."""
        there = {r[0] for r in self._rows("DISTINCT c.library")}
        return [one for one in self.store.libraries(self.user) if one["id"] in there]

    def counts(self):
        return {(r["library"], r["kind"]): r["n"] for r in self._rows("c.library, c.kind, count(*) AS n", None, "GROUP BY c.library, c.kind")}

    def titles(self, library=None):
        """The ids and titles, in the order of the titles."""
        return sorted(((r["id"], r["title"]) for r in self._rows("c.id, c.title", library)), key=lambda t: (natural_key(folded(t[1])), t[0]))

    def recent(self, library=None):
        return [r["id"] for r in self._rows("c.id", library, "ORDER BY c.added DESC, c.id LIMIT ?", [RECENT])]

    def reading(self):
        """What Home has on Continue reading."""
        return [r["id"] for r in self._rows(
            "c.id", None, "AND p.finished IS NULL AND NOT EXISTS (SELECT 1 FROM hidden h WHERE h.user_id=? AND h.comic_id=c.id AND h.since>=p.updated) ORDER BY p.updated DESC",
            [self.user["id"]], "JOIN progress p ON p.comic_id=c.id AND p.user_id=?", [self.user["id"]])]

    def lists(self, library):
        """Whether anything has a series, and an author."""
        return bool(self._rows("1", library, "AND c.series<>'' LIMIT 1")), bool(self._rows("1", library, "LIMIT 1", join="JOIN comic_authors a ON a.comic_id=c.id"))

    def series(self, library=None):
        """The key, the name as most volumes have it, and how many there are."""
        groups = {}
        for r in self._rows("c.series", library, "AND c.series<>''"):
            if key := series_key(r[0]):
                groups.setdefault(key, Counter())[series_name(r[0])] += 1
        found = [(key, max(sorted(names), key=names.get), names.total()) for key, names in groups.items()]
        return sorted(found, key=lambda s: (natural_key(folded(s[1])), s[0]))

    def volumes(self, library, key):
        found = [r for r in self._rows("c.id, c.title, c.series, c.series_index", library, "AND c.series<>''") if key and series_key(r["series"]) == key]
        name = Counter(series_name(r["series"]) for r in sorted(found, key=lambda r: r["series"])).most_common(1)
        return name[0][0] if name else "", [r["id"] for r in sorted(found, key=lambda r: (r["series_index"] is None, r["series_index"] or 0, natural_key(r["title"]), r["id"]))]

    def groups(self, library=None):
        """The series of each library, with what is first in it."""
        groups = {}
        for r in self._rows("c.id, c.library, c.title, c.series, c.series_index", library, "AND c.series<>''"):
            if key := series_key(r["series"]):
                groups.setdefault((r["library"], key), []).append(r)
        found = []
        for (at, key), rows in groups.items():
            names = Counter(series_name(r["series"]) for r in rows)
            first = min(rows, key=lambda r: (r["series_index"] is None, r["series_index"] or 0, natural_key(r["title"]), r["id"]))
            found.append({"library": at, "key": key, "name": max(sorted(names), key=names.get), "comics": len(rows), "cover_of": first["id"]})
        return sorted(found, key=lambda s: (natural_key(folded(s["name"])), s["library"], s["key"]))

    def marks(self):
        """A mark for each title, which changes with anything that `details` has of it."""
        rows = self._rows(
            "c.id, c.kind, c.library, c.title, c.series, c.series_index, c.authors, c.publisher, c.year, c.direction, c.size, c.added, c.fingerprint, c.cover, c.cover_page, c.own_cover, "
            "c.description, c.state='done', c.processed, p.page, p.panel, p.share, p.updated, p.finished, s.stars, h.since", join="LEFT JOIN progress p ON p.comic_id=c.id AND p.user_id=? "
            "LEFT JOIN ratings s ON s.comic_id=c.id AND s.user_id=? LEFT JOIN hidden h ON h.comic_id=c.id AND h.user_id=?", joined=[self.user["id"]] * 3)
        lists = {}
        with self.store.db() as db:
            for table, column in (("comic_tags", "tag"), ("comic_labels", "name"), ("comic_authors", "name")):
                for r in db.execute(f"SELECT comic_id, {column} FROM {table} ORDER BY comic_id, position"):
                    lists.setdefault(r[0], []).append((table, r[1]))
        return {r[0]: hashlib.blake2b(repr((tuple(r), lists.get(r[0]))).encode("utf-8", "replace"), digest_size=8).hexdigest() for r in rows}

    def authors(self, library=None):
        """The names, and how many titles each has."""
        rows = self._rows("a.name, count(*) AS n", library, "GROUP BY a.name", join="JOIN comic_authors a ON a.comic_id=c.id")
        return sorted(((r["name"], r["n"]) for r in rows), key=lambda a: natural_key(folded(a[0])))

    def by(self, library, author):
        rows = self._rows("c.id, c.title", library, "AND a.name=?", [author], "JOIN comic_authors a ON a.comic_id=c.id")
        return [r["id"] for r in sorted(rows, key=lambda r: (natural_key(folded(r["title"])), r["id"]))]

    def search(self, words, library=None, kind=None, sort="title"):
        """Titles with all these words in their title, series or authors."""
        words = folded(words).split()
        rows = self._rows("c.id, c.title, c.series, c.kind, c.added, (SELECT group_concat(a.name, ' ') FROM comic_authors a WHERE a.comic_id=c.id) AS names", library)
        found = [r for r in rows if kind in (None, r["kind"]) and all(w in folded(f"{r['title']} {series_name(r['series'])} {r['names'] or ''}") for w in words)]
        if sort == "added":
            return [r["id"] for r in sorted(found, key=lambda r: (-r["added"], r["id"]))]
        return [r["id"] for r in sorted(found, key=lambda r: (natural_key(folded(r["title"])), r["id"]))]

    def collections(self):
        """With only those comics that this catalog has."""
        there = {r[0] for r in self._rows("c.id", None, "AND c.id IN (SELECT l.comic_id FROM collection_comics l JOIN collections o ON o.id=l.collection_id WHERE o.user_id=?)", [self.user["id"]])}
        return [{**c, "comics": [i for i in c["comics"] if i in there]} for c in self.store.collections(self.user)]

    def present(self, ids):
        """Those of these ids that this user sees."""
        return {r[0] for r in self._rows("c.id", None, "AND c.id IN (SELECT value FROM json_each(?))", [json.dumps(list(ids))])} if ids else set()

    def details(self, ids):
        """All that is shown of these, in this order."""
        if not ids:
            return []
        marks = ",".join("?" * len(ids))
        rows = {r["id"]: dict(r) for r in self._rows(
            "c.*, l.folder, p.page, p.panel, p.share, p.updated, p.finished, f.pages AS counted, s.stars AS own_stars, h.since AS hidden_at", None, f"AND c.id IN ({marks})", ids,
            "JOIN libraries l ON l.id=c.library LEFT JOIN files f ON f.fingerprint=c.fingerprint LEFT JOIN progress p ON p.comic_id=c.id AND p.user_id=? "
            "LEFT JOIN ratings s ON s.comic_id=c.id AND s.user_id=? LEFT JOIN hidden h ON h.comic_id=c.id AND h.user_id=?", [self.user["id"]] * 3)}
        with self.store.db() as db:
            for name, table, column in (("genres", "comic_tags", "tag"), ("labels", "comic_labels", "name"), ("names", "comic_authors", "name")):
                for r in db.execute(f"SELECT comic_id, {column} FROM {table} WHERE comic_id IN ({marks}) ORDER BY comic_id, position", ids):
                    if r[0] in rows:
                        rows[r[0]].setdefault(name, []).append(r[1])
        found = [rows[i] for i in ids if i in rows]
        for r in found:
            r["genres"], r["labels"], r["authors"] = r.get("genres", []), r.get("labels", []), r.get("names") or ([r["authors"]] if r["authors"] else [])
            r["file"] = file_name(r, self.user)
            r["series_key"], r["series"] = series_key(r["series"]), series_name(r["series"])
        self._count(found)
        return found

    def _count(self, rows):
        """How many pages each comic has. Those whose panels were not found yet are counted once, and it is kept."""
        def count(r):
            try:
                return len(page_names(self.folders.path(r), r))
            except (ArchiveError, OSError):
                return 0
        new = [r for r in rows if r["kind"] == "comic" and r["state"] != "done" and not r["counted"]]
        if new:
            with ThreadPoolExecutor(8) as pool:
                for r, pages in zip(new, list(pool.map(count, new))):
                    r["counted"] = pages
                    if pages:
                        self.store.know_file(r["fingerprint"], pages=pages)
        for r in rows:
            r["pages"] = r["page_count"] if r["kind"] == "book" or r["state"] == "done" else r["counted"] or 0
