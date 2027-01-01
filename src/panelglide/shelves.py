"""How the library is presented: series names, volume order and the Home shelves."""
import hashlib
import re
import unicodedata
from collections import Counter
from datetime import datetime, timedelta
from functools import lru_cache

from .archive import natural_key

NEW_FOR = timedelta(days=30)
SHELF = 20


@lru_cache(20_000)
def series_name(raw):
    """The name to show. Calibre turns a colon into two spaces, and some names lead with the Japanese one."""
    name = re.sub(r"\s{2,}", ": ", raw.strip())
    if found := re.match(r"[^\x00-\x7f][^A-Za-z\[]*/\s*([A-Za-z].*)$", name) \
            or re.match(r"[^\x00-\x7f][^A-Za-z\[]*\[([A-Za-z][^\]]*)\]$", name):
        return found[1].strip()
    return name


def cover_version(r):
    """Changes with the cover, so that a browser can keep it."""
    return f"{r['cover']}-{r['fingerprint'][:8]}" + ("" if r["cover_page"] is None else f"-{r['cover_page']}")


# Japanese names can need these, and the common form would make other characters of them
MANY, MARKS = 1000, 30      # letters of a text that is looked at, and marks on one letter in it
KEPT = re.compile("[^\uf900-\ufaff\U0002f800-\U0002fa1f]+")


def alike(name):
    """The same for all names that look the same, but for capitals: how names of users, tags and the like are compared."""
    return " ".join(composed(name).split()).casefold()


def steady(text):
    """This text without the marks that no letter has: some versions of Python are slow at putting very many in order."""
    if len(text) <= MANY or text.isascii():
        return text
    kept, run = [], 0
    for c in text:
        run = run + 1 if unicodedata.combining(c) or c in "\u0f73\u0f75\u0f81\uff9e\uff9f" else 0       # these become marks
        if run <= MARKS:
            kept.append(c)
    return "".join(kept)


def composed(value):
    """This text, or all text in this list, in the one form that is stored. "é" can also be an "e" and an accent, which looks the same."""
    if isinstance(value, str):
        return KEPT.sub(lambda m: unicodedata.normalize("NFC", m[0]), steady(value))
    if isinstance(value, list):
        now = [composed(v) for v in value]
        if now == value:
            return now
        once = {}
        for v in now:
            once.setdefault(tuple(v) if isinstance(v, list) else v, v)
        return list(once.values())
    return value


def folded(name):
    """For finding a name whatever its capitals, and however its letters are stored."""
    return composed(composed(name).casefold())


def as_one(rows):
    """From (name, title, amount) rows: each name with the sum of its titles, the most first. Capitals make no other name, and it is spelled as in most titles."""
    keys, found = {}, {}
    for name, title, amount in rows:
        if (key := keys.get(name)) is None:
            key = keys[name] = folded(name)
        spelled, titles = found.setdefault(key, ({}, {}))
        spelled[name] = spelled.get(name, 0) + 1
        titles[title] = amount
    names = [(min(spelled, key=lambda n: (-spelled[n], n)), sum(titles.values()), key) for key, (spelled, titles) in found.items()]
    return [(name, n) for name, n, _ in sorted(names, key=lambda x: (-x[1], x[2]))]


@lru_cache(20_000)     # every list asks for each of them
def series_key(raw):
    return folded(series_name(raw))


def entries(rows):
    """Comics as the web app sees them, from rows that include their place, tags and authors."""
    found, groups = [], {}
    for r in rows:
        key = series_key(r["series"])
        entry = {k: r[k] for k in ("id", "title", "authors", "series_index", "direction", "state", "error", "page_count",
                                   "pages_done", "unsure_pages", "publisher", "year", "library", "genres", "tags", "added", "started",
                                   "finished", "updated", "size", "kind")}
        entry["lacks"] = [name for name, value in (("series", key), ("number", not key or r["series_index"] is not None), ("author", r["authors"]),
                                                   ("year", r["year"]), ("publisher", r["publisher"]), ("genre", r["genres"] or r.get("labels")),
                                                   ("description", r["description"]),
                                                   ("cover", r.get("cover") or r.get("own_cover") or r.get("cover_page") is not None)) if not value]
        entry.update(series="", series_spelled=series_name(r["series"]), series_key=key, position=0, missing=bool(r["missing"]),
                     cover_version=cover_version(r)
                     + (f"-{r['own_cover']}" if r["own_cover"] else ""),
                     place=None if r["page"] is None else {"page": r["page"], "panel": r["panel"], **({"share": r["share"]} if r["kind"] == "book" else {})})
        entry.update(age=r.get("age") if r.get("age_set") is None else r["age_set"], age_file=r.get("age"), rated=r.get("age_set") is not None,
                     stars=r.get("own_stars"), stars_file=r.get("stars"))
        if r.get("magazine"):       # it has nothing to do with panels, however far the finder had come
            entry.update(magazine=True, state="done", error="", unsure_pages=0)
        # Only what there is, as a long list has these for each comic. A date of another year than the one in use is not about it
        entry.update({name: value for name in ("labels", "characters", "teams", "arcs", "language", "sorts", "own", "opens") if (value := r.get(name))})
        if (day := r.get("published")) and day[:4] == str(r["year"]):
            entry["published"] = day
        entry.update(first_finished=r.get("first_finished"), hidden=put_aside(r), series_hidden=False)
        found.append(entry)
        _grouped(groups, r, entry)
    _in_order(groups)
    return found


def outline(rows):
    """What `home` needs to know of all comics, from the rows of `store.outline`."""
    found, groups = [], {}
    for r in rows:
        entry = {name: r[name] for name in ("id", "library", "title", "series_index", "added", "started", "finished", "updated", "first_finished")}
        entry.update(series="", series_key=series_key(r["series"]), position=0, missing=bool(r["missing"]), place=r["page"] is not None, hidden=put_aside(r), series_hidden=False)
        found.append(entry)
        _grouped(groups, r, entry)
    _in_order(groups)
    return found


def filled(shelves, comics):
    """These shelves of an outline with the comics themselves. What a comic has from the rest of its series is in the outline only.

    One that was marked as unread, or hidden from the user, since the outline is left out."""
    known = {c["id"]: c for c in comics}
    return [(name, [{**known[c["id"]], **{k: c[k] for k in ("series", "series_index", "position", "series_hidden")}} for c in found if c["id"] in known and (known[c["id"]]["place"] or not c["place"])])
            for name, found in shelves]


def put_aside(r):
    since = r.get("hidden_at")
    return since is not None and r["page"] is not None and not r["finished"] and since >= r["updated"]


def _grouped(groups, r, entry):
    if entry["series_key"]:
        groups.setdefault((r["library"], entry["series_key"]), []).append((series_name(r["series"]), entry, r.get("series_hidden_at")))
    else:
        entry["series_index"] = None


def _in_order(groups):
    """Give each comic its place in its series, whose name is the most common spelling."""
    for group in groups.values():
        spellings = Counter(name for name, _, _ in group)
        numbers = Counter(e["series_index"] for _, e, _ in group)
        since = max((s for _, _, s in group if s is not None), default=None)
        hidden = since is not None and since >= max(e["updated"] or 0 for _, e, _ in group)
        volumes = sorted((e for _, e, _ in group), key=lambda e: (e["series_index"] is None, e["series_index"] or 0,
                                                               natural_key(e["title"]), e["id"]))
        for position, entry in enumerate(volumes):
            entry.update(series=max(sorted(spellings), key=spellings.get), position=position, series_hidden=hidden)
            if numbers[entry["series_index"]] > 1:
                entry["series_index"] = None


def _series(comics):
    groups = {}
    for c in sorted(comics, key=lambda c: c["position"]):
        if c["series_key"] and not c["missing"]:
            groups.setdefault((c["library"], c["series_key"]), []).append(c)
    return groups


def following(comics, comic_id):
    """The id of the next volume, or None."""
    for volumes in _series(comics).values():
        ids = [v["id"] for v in volumes]
        if comic_id in ids[:-1]:
            return ids[ids.index(comic_id) + 1]
    return None


def _to_continue(comics, new):
    """`new` has the volumes that are on their own shelf."""
    found = []
    for volumes in _series(comics).values():
        if volumes[0]["series_hidden"]:
            continue
        finished = [i for i, v in enumerate(volumes) if v["finished"]]
        if not finished or any(v["place"] and not v["finished"] for v in volumes):
            continue
        if (after := volumes[finished[-1] + 1:]) and after[0] not in new:
            found.append((max(volumes[i]["finished"] for i in finished), after[0]))
    return [v for _, v in sorted(found, key=lambda f: f[0], reverse=True)]


def _begun(comic):
    return bool(comic["place"] or comic["finished"])


def _new(comics, today):
    """The first volume of each series that came after the reader began it, so that adding a whole series at once is no news."""
    recent, found = (datetime.combine(today, datetime.min.time()) - NEW_FOR).timestamp(), []
    for volumes in _series(comics).values():
        times = [t for v in volumes for t in (v["started"], v["finished"], v["first_finished"]) if t]      # reading again starts anew
        if times and not volumes[0]["series_hidden"]:
            found += [v for v in volumes if not _begun(v) and v["added"] > max(min(times), recent)][:1]
    return sorted(found, key=lambda v: v["added"], reverse=True)


def home(comics, today):
    """The shelves with something on them, as (name, comics)."""
    known = {(c["library"], c["series_key"]) for c in comics if c["series_key"] and _begun(c)}
    comics = [c for c in comics if not c["missing"]]
    new = _new(comics, today)[:SHELF]      # the others are on Continue series
    first = {volumes[0]["id"] for key, volumes in _series(comics).items() if key not in known}
    recent = sorted(comics, key=lambda c: c["added"], reverse=True)
    discover = [c for c in comics if (c["id"] in first if c["series_key"] else not _begun(c))]
    if {c["id"] for c in discover} <= {c["id"] for c in recent[:SHELF]}:
        discover = []      # a small library would have the same comics twice
    shelves = [
        ("Continue reading", sorted((c for c in comics if c["place"] and not c["finished"] and not c["hidden"]),
                                    key=lambda c: c["updated"], reverse=True)),
        ("Continue series", _to_continue(comics, new)),
        ("New in series", new),
        ("Recently added", recent),
        ("Discover", sorted(discover, key=lambda c: hashlib.sha256(f"{today}{c['id']}".encode()).digest())),
        ("Read again", sorted((c for c in comics if c["finished"]), key=lambda c: c["finished"], reverse=True)),
    ]
    return [(name, found[:SHELF]) for name, found in shelves if found]
