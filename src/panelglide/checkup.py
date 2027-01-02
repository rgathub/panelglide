"""What in the libraries needs a look: titles that are there twice or more, files that are gone or broken, and details that are missing.

Only reads the database, so it is as new as the last scan. It changes nothing by itself."""
import unicodedata
import uuid
from collections import Counter

from .shelves import entries, series_name, steady

APART = "names_apart"     # the setting with the names that are meant to differ: [kind, library, names]
LACKS = ("author", "publisher", "year", "genre", "description", "cover")
MARKS = range(0x300, 0x370)      # accents. The marks of other scripts make other letters


def bare(name):
    """A name without capitals, accents, spaces and punctuation, or as it is when nothing else is in it."""
    letters = unicodedata.normalize("NFKC", "".join(c for c in unicodedata.normalize("NFKD", steady(name)) if ord(c) not in MARKS)).casefold()
    return "".join(c for c in letters if unicodedata.category(c)[0] not in "PZC") or name


def _same(rows):
    """Groups of titles that are the same: by kind, title, authors and number, or as their files are alike."""
    named = {}
    for r in rows:
        named.setdefault((r["kind"], bare(r["title"]), frozenset(map(bare, r["authors"]))), []).append(r)
    group = {r["id"]: r["id"] for r in rows}

    def first(key):
        while group[key] != key:
            group[key] = key = group[group[key]]
        return key

    def join(some):
        for r in some[1:]:
            group[first(r["id"])] = first(some[0]["id"])

    for some in named.values():
        numbers = {r["series_index"] for r in some} - {None}
        if len(numbers) < 2:
            join(some)
        else:       # volumes. One without a number could be any of them
            for number in numbers:
                join([r for r in some if r["series_index"] == number])
            join([r for r in some if r["series_index"] is None])
    files = {}
    for r in rows:
        files.setdefault(r["fingerprint"], []).append(r)
    for some in files.values():
        join(some)
    found = {}
    for r in rows:
        found.setdefault(first(r["id"]), []).append(r)
    return [some for some in found.values() if len(some) > 1]


def _spelled(store, rows):
    """Names of authors, series and publishers that differ only in capitals, accents, spaces or punctuation."""
    groups, apart = {}, store.get(APART, [])
    for r in rows:
        for kind, library, some in (("authors", "", r["authors"]), ("series", r["library"], [series_name(r["series"])]), ("publishers", "", [r["publisher"]])):
            for name in filter(None, some):
                groups.setdefault((kind, library, bare(name)), Counter())[name] += 1
    return [{"kind": kind, "library": library, "names": [{"name": name, "comics": n} for name, n in sorted(names.items(), key=lambda i: (-i[1], i[0]))]}
            for (kind, library, _), names in groups.items()
            if len(names) > 1 and not any((kind, library) == (k, at) and names.keys() <= set(kept) for k, at, kept in apart)]


def keep_apart(store, kind, library, names):
    """These names are meant to differ, so they are not shown again until there is another one like them."""
    store.set(APART, [*(one for one in store.get(APART, []) if one[:2] != [kind, library] or not set(one[2]) <= set(names)), [kind, library, sorted(names)]])


def checkup(store, me, library=None):
    """`me` is the admin who asks: how far a copy was read is about them."""
    rows = store.library(me, library)
    here = [r for r in rows if not r["missing"]]
    with store.db() as db:
        kept = dict(db.execute("SELECT comic_id, mark FROM not_twice").fetchall())
    twice = []
    for group in _same(here):
        marks = {kept.get(r["id"]) for r in group}
        if len(marks) == 1 and None not in marks:
            continue
        twice.append([{**entry, **{k: r[k] for k in ("path", "isbn", "published", "language", "series_index")}} for r, entry in zip(group, entries(group))])
    place = ("id", "title", "library", "path")
    damaged, without = store.damaged(library), store.without_columns(library)
    lacks = {}
    for entry in entries(here):
        lacks.setdefault(entry["library"], Counter()).update(name for name in entry["lacks"] if name in LACKS)
    return {"twice": twice, "gone": [{k: r[k] for k in ("id", "title", "library", "path")} for r in rows if r["missing"]],
            "broken": [{k: r[k] for k in ("library", "path", "size")} for r in store.left_out(library) if r["reason"] == "broken"],
            "failed": [{k: r[k] for k in ("id", "title", "library", "path", "error")} for r in here if r["state"] == "failed" and not r["magazine"]], "lacks": lacks,
            "pages": [{**{k: r[k] for k in place}, "pages": damaged[r["id"]]} for r in here if r["id"] in damaged and (r["magazine"] or r["state"] != "failed")],
            "columns": [{**{k: r[k] for k in place}, "error": without[r["id"]]} for r in here if r["id"] in without],
            "spelled": _spelled(store, here)}


def keep(store, comics):
    """These copies of a title are meant to be there, so they are not shown again until there is another one."""
    mark = uuid.uuid4().hex
    with store.db() as db:
        db.executemany("INSERT OR REPLACE INTO not_twice (comic_id, mark) SELECT id, ? FROM comics WHERE id=?", [(mark, key) for key in comics])
