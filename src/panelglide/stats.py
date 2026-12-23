"""Figures about the library and the reading."""
from datetime import date, timedelta

from .access import rule

COUNTED = 60    # seconds of reading that make a day count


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
    comics, pages, counted, size, books = db.execute(f"SELECT count(*), total(iif(kind='comic', page_count, 0)), total(kind='comic' AND page_count>0), total(size), total(kind='book') {here}", values).fetchone()
    series = len({series_key(r[0]) for r in db.execute(f"SELECT DISTINCT series {here}", values)} - {""})
    here = f"SELECT c.id {here}"

    def top(table, column):
        return [list(r) for r in db.execute(
            f"SELECT {column}, count(DISTINCT comic_id) AS n FROM {table} WHERE comic_id IN ({here}) "
            f"GROUP BY {column} ORDER BY n DESC, {column} COLLATE NOCASE LIMIT 10", values)]

    by_day = [dict(r) for r in db.execute(
        "SELECT day, sum(seconds) AS seconds, sum(pages) AS pages FROM reading "
        f"WHERE {allowed} GROUP BY day ORDER BY day", mine)]
    now, longest = runs([d["day"] for d in by_day if d["seconds"] >= COUNTED], today)
    finished, this_year = db.execute(
        "SELECT count(*), total(strftime('%Y', last, 'unixepoch', 'localtime')=?) FROM "
        f"(SELECT max(finished) AS last FROM finishes WHERE {allowed} GROUP BY comic_id)",
        (str(today.year), *mine)).fetchone()
    since = (today - timedelta(days=365)).isoformat()
    return {
        "comics": comics, "books": int(books), "pages": int(pages), "counted": int(counted), "bytes": int(size), "series": series,
        "authors": db.execute(f"SELECT count(DISTINCT name) FROM comic_authors WHERE comic_id IN ({here})", values).fetchone()[0],
        "top_genres": top("comic_tags", "tag"), "top_authors": top("comic_authors", "name"),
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
        | {int(r[0]) for r in db.execute(f"SELECT DISTINCT {when} FROM finishes WHERE {mine}", own)} \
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

    finished = [r[0] for r in db.execute(
        f"SELECT comic_id FROM finishes WHERE {mine} AND {when}=? GROUP BY comic_id ORDER BY max(finished)", own)]
    rated = [tuple(r) for r in db.execute(f"SELECT comic_id, stars FROM ratings WHERE {mine} AND {rated_when}=? ORDER BY stars DESC, at DESC, comic_id", own)]
    return {"year": year, "rated": rated, "years": sorted(years, reverse=True), "seconds": sum(d["seconds"] for d in days), "pages": sum(d["pages"] for d in days),
            "days": sum(d["seconds"] >= COUNTED for d in days), "run": runs([d["day"] for d in days if d["seconds"] >= COUNTED], today)[1],
            "months": months, "finished": len(finished), "covers": finished,
            "top_series": top("c.series", "comics c ON c.id=r.comic_id"), "top_authors": top("a.name", "comic_authors a ON a.comic_id=r.comic_id"),
            "top_genres": top("g.tag", "comic_tags g ON g.comic_id=r.comic_id")}
