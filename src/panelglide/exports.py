"""What people take with them: their highlights and notes as a text file, and a list of titles for a spreadsheet."""
import csv
import io
import logging
import re
import time

from .accounts import runs
from .archive import ArchiveError
from .contents import MAX_BOOK, whereabouts
from .shelves import entries

log = logging.getLogger(__name__)

MOST_READ = 200_000_000     # bytes of books, to name the chapters in one file

RUNS = "=+-@\t\r\n＝＋－＠"       # a spreadsheet takes what starts with one of these for a formula


def _day(seconds):
    return time.strftime("%Y-%m-%d", time.localtime(seconds)) if seconds else ""


def _quoted(text):
    return "\n".join(f"> {line}".rstrip() for line in text.splitlines())


def _of_title(store, folders, me, row, left):
    """The highlights of one title, and the bookmarks that have a note, in its order. Nothing without any.

    `left` has how many bytes of books may still be read. After that the chapters have no names."""
    lights = store.highlights(me["id"], row["id"])
    marks = [m for m in store.bookmarks(me["id"], row["id"]) if m["note"]]
    if not lights and not marks:
        return ""
    book = row["kind"] == "book"
    every = sorted([((m["page"], m["panel"], -1), m) for m in marks] + [((h["chapter"], h["panel"], h["start"]), h) for h in lights], key=lambda one: one[0])
    places = [None] * len(every)
    if book and not row["missing"] and left[0] > 0:
        try:
            path = folders.path({**row, "folder": store.comic(row["id"])["folder"]})
            found = whereabouts(path, store.made_contents(row), [(at, panel, panel) for (at, panel, _), _ in every], min(MAX_BOOK, left[0]))
            places = found["places"]
            left[0] -= found["read"]
        except (ArchiveError, OSError, IndexError) as e:        # the notes are still worth having
            log.warning("cannot read the chapters of %s: %s", row["path"], e)
    said = [f"# {row['title']}"]
    if row["authors"]:
        said.append(f"by {', '.join(row['authors'])}")
    chapter = None
    for ((at, _, _), one), place in zip(every, places):
        name = f"Page {at + 1}" if not book else (place and place["title"]) or f"Part {at + 1}"
        if name != chapter:
            said.append(f"## {name}")
            chapter = name
        light = "text" in one
        if light:
            said.append(_quoted(one["text"]))
        if one["note"]:
            said.append(f"{'Note' if light else 'Bookmark'}: {one['note']}")
        said.append(f"*{_day(one['created'])}*")
    return "\n\n".join(said) + "\n"


def notes(store, folders, me, library=None, comic=None):
    """As Markdown, which can be read as it is. Of one title, or of all that this user may see."""
    rows = store.library(me, library, only=None if comic is None else [comic["id"]])
    with store.db() as db:
        having = {r[0] for r in db.execute("SELECT comic_id FROM highlights WHERE user_id=? UNION SELECT comic_id FROM bookmarks WHERE user_id=?", (me["id"], me["id"]))}
    left = [MOST_READ]
    return "\n\n".join(text for r in rows if r["id"] in having and (text := _of_title(store, folders, me, r, left)))


def plain(value):
    """What a cell can hold without a spreadsheet running it."""
    if value is None:
        return ""
    if not isinstance(value, str):
        return value
    # Also after what may end a cell: in many countries a spreadsheet splits at the semicolon
    return re.sub(rf'(^|[;\t\r\n])([ \u00a0"]*)(?=[{re.escape(RUNS)}])', r"\1'\2", value)


def _progress(entry):
    if entry["finished"]:
        return "100%"
    place, count = entry["place"], entry["page_count"]
    if not place:
        return ""
    share = place.get("share") if entry["kind"] == "book" else (place["page"] + 1) / count if count else None
    return "" if share is None else f"{round(100 * min(1, share))}%"


def catalog(store, me, comics):
    """These titles in this order, as far as this user may see them. As CSV, with what makes Excel read all letters."""
    rows = {r["id"]: r for r in store.library(me)}
    admin, tags = runs(me), {}
    if admin:
        tags = {t["id"]: t["name"] for t in store.tags()}
    out = io.StringIO()
    names = ["Title", "Authors", "Series", "Number", "Kind", "Genres", "Tags", "Publisher", "Published", "Language", "ISBN", "Age rating", "My stars", "Progress", "Finished",
             "Pages", "Size in bytes", "Added", *(["My tags", "File"] if admin else [])]
    sheet = csv.writer(out)
    sheet.writerow(names)
    wanted = [rows[key] for key in dict.fromkeys(comics) if key in rows]
    for r, e in zip(wanted, entries(wanted)):
        number = e["series_index"]
        line = [e["title"], "; ".join(e["authors"]), e["series_spelled"], int(number) if number is not None and number == int(number) else number, "Book" if e["kind"] == "book" else "Magazine" if e.get("magazine") else "Comic",
                "; ".join(e["genres"]), "; ".join(e.get("labels", ())), e["publisher"], r["published"] or e["year"], r["language"], r["isbn"], e["age"], e["stars"], _progress(e), _day(e["finished"]),
                "" if e["kind"] == "book" else e["page_count"] or "", e["size"], _day(e["added"])]
        if admin:
            line += ["; ".join(sorted(tags[t] for t in e["tags"] if t in tags)), r["path"]]
        sheet.writerow([plain(value) for value in line])
    return ("\ufeff" + out.getvalue()).encode()
