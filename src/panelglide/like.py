"""More like this: other titles that share authors, characters, teams, genres or tags with one. What few titles have says more than what most have."""
import math
from collections import Counter
from zlib import crc32

from .access import rule
from .checkup import bare
from .details import LISTS
from .shelves import entries

WORTH = {"authors": 3, "characters": 3, "teams": 2, "genres": 1.5, "labels": 1.5}
ENOUGH = .75        # together, or there is no telling whether they are alike
MOST, BY_ONE = 12, 4
FIRST = 300         # of the best, before those of the same series and author are left out


def like(store, me, comic):
    """Up to 12 entries, the best first. Those that were finished come last."""
    allowed, values = rule(me, comic["library"])
    scores = Counter()
    with store.db() as db:
        total = db.execute(f"SELECT count(*) FROM comics c WHERE c.missing=0 AND {allowed}", values).fetchone()[0]
        for kind, worth in WORTH.items():
            table, column = LISTS[kind]
            having = {}
            for key, name in db.execute(f"SELECT DISTINCT x.comic_id, x.{column} FROM {table} x JOIN comics c ON c.id=x.comic_id WHERE x.{column} IN "
                                        f"(SELECT {column} FROM {table} WHERE comic_id=?) AND c.missing=0 AND {allowed}", (comic["id"], *values)):
                having.setdefault(name, []).append(key)
            for keys in having.values():
                rare = 1 - math.log(len(keys)) / math.log(total) if total > 1 else 0
                for key in keys:
                    scores[key] += worth * (rare if kind in ("genres", "labels") else max(rare, .4))      # in a small library a name is never rare
    del scores[comic["id"]]
    best = [key for key, score in scores.most_common(FIRST) if score >= ENOUGH]
    if not best:
        return []
    found = {e["id"]: e for e in entries(store.library(me, comic["library"], only=[comic["id"], *best]))}
    own = found.pop(comic["id"])
    # Equal ones in an order that is another for each title, but stays. Volumes of a series beside each other, the first one first
    order = sorted(found.values(), key=lambda e: (e["finished"] is not None, -round(scores[e["id"]], 6), crc32(f"{own['id']} {e['series_key'] or e['id']}".encode()),
                                                  e["series_index"] is None, e["series_index"] or 0, e["title"]))
    picked, series, names, by = [], {own["series_key"]}, {bare(own["title"])}, Counter()
    for e in order:
        if e["series_key"] and e["series_key"] in series or bare(e["title"]) in names or any(by[name] >= BY_ONE for name in e["authors"]):
            continue
        series.add(e["series_key"])
        names.add(bare(e["title"]))
        by.update(e["authors"])
        picked.append(e)
        if len(picked) == MOST:
            break
    return picked
