"""Figures about the library and the reading."""
from datetime import date, timedelta

from .access import rule
from .shelves import as_one, cover_version

HISTORY = 30     # days of the history at a time
COUNTED = 60    # seconds of reading that make a day count
# One that a column of Calibre says was read has a 0 there, see `finish_marked`
DATED = "SELECT user_id, comic_id, finished FROM finishes WHERE finished>0"


def runs(days, today):
    """Days in a row that were read on, as (now, longest). Today may still come, so yesterday keeps a run alive."""
    read = sorted({date.fromisoformat(d) for d in days})
    longest = length = 0
    for i, day in enumerate(read):
        length = length + 1 if i and day - read[i - 1] == timedelta(days=1) else 1
        longest = max(longest, length)
    return (length if read and today - read[-1] <= timedelta(days=1) else 0), longest


def stats(db, user, library, today, series_key):
    """One user's reading in all libraries, and what the given library holds of what they may see."""
    here, values = rule(user, library)
    allowed, mine = rule(user, deleted=True)
    mine = (user["id"], *mine)
    allowed = f"user_id=? AND comic_id IN (SELECT c.id FROM comics c WHERE {allowed})"
    here = f"FROM comics c WHERE c.missing=0 AND {here}"
    # The panel finder counts the pages of comics, and not of magazines
    count = "iif(c.magazine=1 AND c.page_count=0, coalesce((SELECT f.pages FROM files f WHERE f.fingerprint=c.fingerprint), 0), c.page_count)"
    comics, pages, counted, size, books, magazines = db.execute(
        f"SELECT count(*), total(iif(kind='comic', {count}, 0)), total(kind='comic' AND {count}>0), total(size), total(kind='book'), total(magazine) {here}", values).fetchone()
    series = len({series_key(r[0]) for r in db.execute(f"SELECT DISTINCT series {here}", values)} - {""})
    here = f"SELECT c.id {here}"

    def top(table, column):
        return [list(r) for r in db.execute(
            f"SELECT {column}, count(DISTINCT comic_id) AS n FROM {table} WHERE comic_id IN ({here}) "
            f"GROUP BY {column} ORDER BY n DESC, {column} COLLATE NOCASE LIMIT 10", values)]

    def top_names(table, column):
        return as_one(db.execute(f"SELECT {column}, comic_id, 1 FROM {table} WHERE comic_id IN ({here})", values))[:10]

    by_day = [dict(r) for r in db.execute(
        "SELECT day, sum(seconds) AS seconds, sum(pages) AS pages FROM reading "
        f"WHERE {allowed} GROUP BY day ORDER BY day", mine)]
    now, longest = runs([d["day"] for d in by_day if d["seconds"] >= COUNTED], today)
    finished, this_year = db.execute(
        "SELECT count(*), total(strftime('%Y', last, 'unixepoch', 'localtime')=?) FROM "
        f"(SELECT max(finished) AS last FROM ({DATED}) WHERE {allowed} GROUP BY comic_id)",
        (str(today.year), *mine)).fetchone()
    since = (today - timedelta(days=365)).isoformat()
    return {
        "comics": comics, "books": int(books), "magazines": int(magazines), "pages": int(pages), "counted": int(counted), "bytes": int(size), "series": series,
        "authors": db.execute(f"SELECT count(DISTINCT name) FROM comic_authors WHERE comic_id IN ({here})", values).fetchone()[0],
        "top_genres": top_names("comic_tags", "tag"), "top_tags": top_names("comic_labels", "name"), "top_authors": top("comic_authors", "name"),
        "finished": {"all": finished, "year": int(this_year)}, "today": today.isoformat(),
        "days": [d for d in by_day if d["day"] >= since], "run": {"now": now, "longest": longest},
    }


def in_year(db, user, year, today):
    """One user's reading of a year, in all libraries, of what they may see."""
    allowed, values = rule(user, deleted=True)
    mine = f"user_id=? AND comic_id IN (SELECT c.id FROM comics c WHERE {allowed})"
    own = (user["id"], *values)
    when = "strftime('%Y', finished, 'unixepoch', 'localtime')"
    rated_when = "strftime('%Y', at, 'unixepoch', 'localtime')"
    named = f"{year:04d}"
    years = {today.year} | {int(r[0]) for r in db.execute(f"SELECT DISTINCT substr(day, 1, 4) FROM reading WHERE {mine}", own)} \
        | {int(r[0]) for r in db.execute(f"SELECT DISTINCT {when} FROM ({DATED}) WHERE {mine}", own)} \
        | {int(r[0]) for r in db.execute(f"SELECT DISTINCT {rated_when} FROM ratings WHERE {mine}", own)}
    read = f"SELECT comic_id, day, seconds, pages FROM reading WHERE {mine} AND substr(day, 1, 4)=?"
    own = (*own, named)
    days = db.execute(f"SELECT day, sum(seconds) AS seconds, sum(pages) AS pages FROM ({read}) GROUP BY day", own).fetchall()
    months = [0.0] * 12
    for d in days:
        months[int(d["day"][5:7]) - 1] += d["seconds"]

    def top(name, table):
        return [list(r) for r in db.execute(
            f"SELECT {name}, sum(r.seconds) AS n FROM ({read}) r JOIN {table} WHERE {name}<>'' "
            f"GROUP BY {name} COLLATE NOCASE ORDER BY n DESC, {name} COLLATE NOCASE LIMIT 5", own)]

    def top_names(name, table):
        return as_one(db.execute(f"SELECT {name}, r.comic_id, sum(r.seconds) FROM ({read}) r JOIN {table} WHERE {name}<>'' GROUP BY {name}, r.comic_id", own))[:5]

    finished = [r[0] for r in db.execute(
        f"SELECT comic_id FROM ({DATED}) WHERE {mine} AND {when}=? GROUP BY comic_id ORDER BY max(finished)", own)]
    rated = [tuple(r) for r in db.execute(f"SELECT comic_id, stars FROM ratings WHERE {mine} AND {rated_when}=? ORDER BY stars DESC, at DESC, comic_id", own)]
    return {"year": year, "rated": rated, "years": sorted(years, reverse=True), "seconds": sum(d["seconds"] for d in days), "pages": sum(d["pages"] for d in days),
            "days": sum(d["seconds"] >= COUNTED for d in days), "run": runs([d["day"] for d in days if d["seconds"] >= COUNTED], today)[1],
            "months": months, "finished": len(finished), "covers": finished,
            "top_series": top("c.series", "comics c ON c.id=r.comic_id"), "top_authors": top("a.name", "comic_authors a ON a.comic_id=r.comic_id"),
            "top_genres": top_names("g.tag", "comic_tags g ON g.comic_id=r.comic_id"), "top_tags": top_names("g.name", "comic_labels g ON g.comic_id=r.comic_id")}


def of_title(db, user, comic_id):
    """When this user read one title, the last first. Whether they may see it is up to the caller."""
    own = (user["id"], comic_id)
    days = [dict(r) for r in db.execute("SELECT day, seconds, pages FROM reading WHERE user_id=? AND comic_id=? ORDER BY day DESC", own)]
    finishes = [r[0] for r in db.execute("SELECT finished FROM finishes WHERE user_id=? AND comic_id=? ORDER BY finished DESC", own)]
    begun = db.execute("SELECT date(started, 'unixepoch', 'localtime') FROM progress WHERE user_id=? AND comic_id=? AND finished IS NULL AND started IS NOT NULL", own).fetchone()
    return {"started": min([d["day"] for d in days[-1:]] + [r for r in begun or ()], default=None), "finishes": [f for f in finishes if f], "marked": 0 in finishes, "days": days}


def history(db, user, before=None):
    """What this user read, day by day, the last first, of what they may see. `next` is for the days before these."""
    allowed, values = rule(user, deleted=True)
    mine, own = f"user_id=? AND comic_id IN (SELECT c.id FROM comics c WHERE {allowed})", (user["id"], *values)
    read = (f"SELECT comic_id, day, seconds, pages, 0 AS finished FROM reading WHERE {mine} UNION ALL "
            f"SELECT comic_id, date(finished, 'unixepoch', 'localtime'), 0, 0, 1 FROM ({DATED}) WHERE {mine}")
    days = [r[0] for r in db.execute(f"SELECT DISTINCT day FROM ({read}) WHERE day<? ORDER BY day DESC LIMIT ?", (*own, *own, before or "9999-99-99", HISTORY + 1))]
    shown = {day: [] for day in days[:HISTORY]}
    if shown:
        for r in db.execute(f"SELECT r.day, r.comic_id, sum(r.seconds) AS seconds, sum(r.pages) AS pages, max(r.finished) AS finished, "
                            f"c.title, c.cover, c.cover_page, c.fingerprint, c.missing FROM ({read}) r JOIN comics c ON c.id=r.comic_id "
                            "WHERE r.day BETWEEN ? AND ? GROUP BY r.day, r.comic_id ORDER BY seconds DESC, c.title COLLATE NOCASE", (*own, *own, min(shown), max(shown))):
            shown[r["day"]].append({"id": r["comic_id"], "title": r["title"], "cover_version": cover_version(r), "deleted": r["missing"] == 2,
                                    "seconds": r["seconds"], "pages": r["pages"], "finished": bool(r["finished"])})
    return {"days": [{"day": day, "titles": titles} for day, titles in shown.items()], "next": min(shown) if len(days) > HISTORY else None}
