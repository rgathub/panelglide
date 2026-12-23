"""The details of a comic, and the corrections to them.

The details in use are with the comic, so everything shows them. For a corrected field, `corrected` holds what the
scan found, to go back to."""
import json

from .shelves import composed, folded, series_name

COLUMNS = ("title", "series", "series_index", "publisher", "year", "description")
LISTS = {"authors": ("comic_authors", "name"), "genres": ("comic_tags", "tag")}
CREATORS = ("Writer", "Penciller", "Inker", "Colorist", "Letterer", "CoverArtist", "Editor")
FIELDS = (*COLUMNS, *LISTS, "roles")    # roles: [name, role] pairs, a role one of CREATORS
SCANNED = {"authors": "creators", "genres": "tags"}     # what the scan calls them


def with_authors(authors, pairs):
    """The [name, role] pairs of these authors, each once and with the name as the author is spelled.

    An author who is gone takes the roles along."""
    spelled = {name.lower(): name for name in reversed(authors)}
    return [list(p) for p in dict.fromkeys((spelled[n.lower()], role) for n, role in pairs if n.lower() in spelled)]


def read(db, comic_id):
    """The details in use, as they are stored."""
    row = db.execute(f"SELECT {', '.join(COLUMNS)}, authors FROM comics WHERE id=?", (comic_id,)).fetchone()
    values = {name: row[name] for name in COLUMNS}
    for name, (table, column) in LISTS.items():
        values[name] = [r[0] for r in db.execute(f"SELECT {column} FROM {table} WHERE comic_id=? ORDER BY position", (comic_id,))]
    pairs = [list(r) for r in db.execute("SELECT name, role FROM comic_roles WHERE comic_id=? ORDER BY rowid", (comic_id,))]
    if not values["authors"] and row["authors"]:    # not scanned since an old version
        values["authors"] = [row["authors"]]
    pairs = with_authors(values["authors"], pairs)
    values["roles"] = sorted(pairs, key=lambda p: CREATORS.index(p[1]) if p[1] in CREATORS else len(CREATORS))
    return values


def found(db, comic_id):
    """What the scan found, for the corrected fields only."""
    return {r[0]: json.loads(r[1]) for r in db.execute("SELECT field, found FROM corrected WHERE comic_id=?", (comic_id,))}


def write(db, comic_id, field, value):
    if field == "roles":
        db.execute("DELETE FROM comic_roles WHERE comic_id=?", (comic_id,))
        db.executemany("INSERT OR IGNORE INTO comic_roles VALUES (?,?,?)", [(comic_id, n, r) for n, r in value])
        return
    if field not in LISTS:
        db.execute(f"UPDATE comics SET {field}=? WHERE id=?", (value, comic_id))
        return
    table, _ = LISTS[field]
    db.execute(f"DELETE FROM {table} WHERE comic_id=?", (comic_id,))
    db.executemany(f"INSERT INTO {table} VALUES (?,?,?)", [(comic_id, i, v) for i, v in enumerate(value)])
    if field == "authors":
        db.execute("UPDATE comics SET authors=? WHERE id=?", (", ".join(value), comic_id))


def renamed(genres, rules):
    """These genres by the names the admin gave them: `rules` has the new one by the old one without capitals."""
    once = {}
    for genre in genres:
        if name := rules.get(folded(genre), genre):
            once.setdefault(name.casefold(), name)
    return list(once.values())


def _same(field, a, b):
    return series_name(a) == series_name(b) if field == "series" else a == b


def change(db, comic_id, values, back=()):
    """Correct these fields, and use the found value again for the ones in `back`. Needs a transaction."""
    now, scanned = read(db, comic_id), found(db, comic_id)
    for field, value in values.items():
        if field == "cover_page":
            write(db, comic_id, field, value)
        elif field in scanned and _same(field, value, scanned[field]):
            back = (*back, field)
        elif not _same(field, value, now[field]):
            write(db, comic_id, field, value)
            db.execute("INSERT OR IGNORE INTO corrected VALUES (?,?,?)", (comic_id, field, json.dumps(now[field])))
    for field in back:
        if field in scanned:
            write(db, comic_id, field, scanned[field])
            db.execute("DELETE FROM corrected WHERE comic_id=? AND field=?", (comic_id, field))


def no_author(entry):
    """For a comic in a folder that an upload made: it is no author, and "Title (2)" would tell of another comic."""
    return {**entry, "creators": [], "authors": "", "from_folder": False}


def keep(db, comic_id, entry):
    """What a scan should save: the entry it made, but with the corrections. Notes what it found beneath them."""
    row = db.execute("SELECT uploaded FROM comics WHERE id=?", (comic_id,)).fetchone()
    if row and row[0] and entry.get("from_folder"):
        entry = no_author(entry)
    if rules := {folded(r[0]): r[1] for r in db.execute("SELECT key, name FROM genre_rules")}:
        entry = {**entry, "tags": renamed(entry["tags"], rules)}
    corrected = found(db, comic_id)
    if not corrected:
        return entry
    now, entry = read(db, comic_id), dict(entry)
    for field in corrected:
        name = SCANNED.get(field, field)
        db.execute("UPDATE corrected SET found=? WHERE comic_id=? AND field=?", (json.dumps(entry[name]), comic_id, field))
        entry[name] = composed(now[field])        # an older version kept it as it came
    entry["authors"] = ", ".join(entry["creators"])
    return entry
