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
    comics, pages, size = db.execute(f"SELECT count(*), total(page_count), total(size) {here}", values).fetchone()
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
        "comics": comics, "pages": int(pages), "bytes": int(size), "series": series,
        "authors": db.execute(f"SELECT count(DISTINCT name) FROM comic_authors WHERE comic_id IN ({here})", values).fetchone()[0],
        "top_genres": top("comic_tags", "tag"), "top_authors": top("comic_authors", "name"),
        "finished": {"all": finished, "year": int(this_year)}, "today": today.isoformat(),
        "days": [d for d in by_day if d["day"] >= since], "run": {"now": now, "longest": longest},
    }
