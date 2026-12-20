"""How the library is presented: series names, volume order and the Home shelves."""
import hashlib
import re
from collections import Counter

from .archive import natural_key


def series_name(raw):
    """The name to show. Calibre turns a colon into two spaces, and some names lead with the Japanese one."""
    name = re.sub(r"\s{2,}", ": ", raw.strip())
    if found := re.match(r"[^\x00-\x7f][^A-Za-z\[]*/\s*([A-Za-z].*)$", name) \
            or re.match(r"[^\x00-\x7f][^A-Za-z\[]*\[([A-Za-z][^\]]*)\]$", name):
        return found[1].strip()
    return name


def series_key(raw):
    return series_name(raw).casefold()


def entries(rows):
    """Comics as the web app sees them, from rows that include their place, tags and authors."""
    found, groups = [], {}
    for r in rows:
        key = series_key(r["series"])
        entry = {k: r[k] for k in ("id", "title", "authors", "series_index", "direction", "state", "error", "page_count",
                                   "pages_done", "unsure_pages", "publisher", "year", "library", "genres", "tags", "added", "started",
                                   "finished", "updated")}
        entry.update(series="", series_spelled=series_name(r["series"]), series_key=key, position=0, missing=bool(r["missing"]),
                     cover_version=f"{r['cover']}-{r['fingerprint'][:8]}" + ("" if r["cover_page"] is None else f"-{r['cover_page']}")
                     + (f"-{r['own_cover']}" if r["own_cover"] else ""),
                     place=None if r["page"] is None else {"page": r["page"], "panel": r["panel"]})
        found.append(entry)
        if key:
            groups.setdefault((r["library"], key), []).append((series_name(r["series"]), entry))
        else:
            entry["series_index"] = None
    for group in groups.values():
        spellings = Counter(name for name, _ in group)
        numbers = Counter(e["series_index"] for _, e in group)
        volumes = sorted((e for _, e in group), key=lambda e: (e["series_index"] is None, e["series_index"] or 0,
                                                               natural_key(e["title"]), e["id"]))
        for position, entry in enumerate(volumes):
            entry.update(series=max(sorted(spellings), key=spellings.get), position=position)
            if numbers[entry["series_index"]] > 1:
                entry["series_index"] = None
    return found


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


def _to_continue(comics):
    found = []
    for volumes in _series(comics).values():
        finished = [i for i, v in enumerate(volumes) if v["finished"]]
        if not finished or any(v["place"] and not v["finished"] for v in volumes):
            continue
        if after := volumes[finished[-1] + 1:]:
            found.append((max(volumes[i]["finished"] for i in finished), after[0]))
    return [v for _, v in sorted(found, key=lambda f: f[0], reverse=True)]


def home(comics, today):
    """The shelves with something on them, as (name, comics)."""
    comics = [c for c in comics if not c["missing"]]
    shelves = [
        ("Continue reading", sorted((c for c in comics if c["place"] and not c["finished"]),
                                    key=lambda c: c["updated"], reverse=True)),
        ("Continue series", _to_continue(comics)),
        ("Recently added", sorted(comics, key=lambda c: c["added"], reverse=True)),
        ("Discover", sorted((c for c in comics if not c["place"]),
                            key=lambda c: hashlib.sha256(f"{today}{c['id']}".encode()).digest())),
        ("Read again", sorted((c for c in comics if c["finished"]), key=lambda c: c["finished"], reverse=True)),
    ]
    return [(name, found[:20]) for name, found in shelves if found]
