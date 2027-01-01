"""The details of a comic, and the corrections to them.

The details in use are with the comic, so everything shows them. For a corrected field, `corrected` holds what the
scan found, to go back to."""
import json

from .shelves import composed, folded, series_key, series_name

COLUMNS = ("title", "series", "series_index", "publisher", "year", "description", "language", "isbn")
NAMED = ("characters", "teams", "arcs")     # story arcs
# `labels`: the tags that the files give, such as those of Calibre. The admin's own tags, which decide what users see, are no details
LISTS = {"authors": ("comic_authors", "name"), "genres": ("comic_tags", "tag"), "labels": ("comic_labels", "name"), **{name: (f"comic_{name}", "name") for name in NAMED}}
ABLE = "kind='comic' AND path NOT LIKE '%.epub'"       # in a query: what can be a magazine
CREATORS = ("Writer", "Penciller", "Inker", "Colorist", "Letterer", "CoverArtist", "Editor")
FIELDS = (*COLUMNS, *LISTS, "roles")    # roles: [name, role] pairs, a role one of CREATORS
# The names that the admin can change in all titles, and the field with them
KINDS = {"authors": "authors", "series": "series", "publishers": "publisher"}
SCANNED = {"authors": "creators"}     # what the scan calls them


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


def mend(db):
    """Store all names in one form, which older versions kept as they came. For the upgrade, in its transaction."""
    texts = ("title", "authors", "series", "publisher", "description")
    for row in db.execute(f"SELECT id, {', '.join(texts)} FROM comics").fetchall():
        for name in texts:
            if (now := composed(row[name])) != row[name]:
                db.execute(f"UPDATE comics SET {name}=? WHERE id=?", (now, row["id"]))
    for field, (table, column) in LISTS.items():
        names = {}
        for r in db.execute(f"SELECT comic_id, {column} FROM {table} ORDER BY comic_id, position"):
            names.setdefault(r[0], []).append(r[1])
        for comic_id, value in names.items():
            if (now := composed(value)) != value:
                write(db, comic_id, field, now)
    for r in db.execute("SELECT * FROM comic_roles").fetchall():
        if (now := composed(r["name"])) != r["name"]:
            db.execute("DELETE FROM comic_roles WHERE comic_id=? AND name=? AND role=?", tuple(r))
            db.execute("INSERT OR IGNORE INTO comic_roles VALUES (?,?,?)", (r["comic_id"], now, r["role"]))
    for r in db.execute("SELECT * FROM corrected").fetchall():
        db.execute("UPDATE corrected SET found=? WHERE comic_id=? AND field=?", (json.dumps(composed(json.loads(r["found"]))), r["comic_id"], r["field"]))
    for r in db.execute("SELECT rowid, series FROM hidden").fetchall():
        if (now := folded(r["series"])) != r["series"]:
            db.execute("UPDATE OR REPLACE hidden SET series=? WHERE rowid=?", (now, r["rowid"]))
    used = {folded(r[0]) for r in db.execute("SELECT DISTINCT tag FROM comic_tags")}
    for r in db.execute("SELECT * FROM genre_rules").fetchall():
        key = folded(r["key"])
        if (key, composed(r["genre"]), composed(r["name"])) != tuple(r):
            db.execute("DELETE FROM genre_rules WHERE key=?", (r["key"],))
            # A genre that is still there in its other form was not left out. Nor does this one replace the rule of that form
            if r["name"] or key not in used:
                db.execute("INSERT OR IGNORE INTO genre_rules VALUES (?,?,?)", (key, composed(r["genre"]), composed(r["name"])))


def renamed(genres, rules):
    """These genres, or tags of the files, by the names the admin gave them: `rules` has the new one by the old one without capitals."""
    once = {}
    for genre in genres:
        if name := rules.get(folded(genre), genre):
            once.setdefault(folded(name), name)
    return list(once.values())


def key_of(kind, name):
    return series_key(name) if kind == "series" else folded(name)


def rules(db, library):
    """The new names by the old ones, for each kind that has any."""
    found = {}
    for r in db.execute("SELECT kind, key, now FROM name_rules WHERE library IN ('', ?)", (library,)):
        found.setdefault(r["kind"], {})[r["key"]] = r["now"]
    return found


def fitted(values, rules, authors="authors"):
    """These details with the names of the rules. `authors` is the field with the list of them."""
    values = dict(values)
    for kind, field in (("series", "series"), ("publishers", "publisher")):
        if kind in rules and values.get(field):
            values[field] = rules[kind].get(key_of(kind, values[field]), values[field])
    if known := rules.get("authors"):
        now = lambda name: known.get(folded(name), name)
        if values.get(authors):
            once = {}
            for name in map(now, values[authors]):
                once.setdefault(folded(name), name)
            values[authors] = list(once.values())
        if values.get("roles"):
            values["roles"] = [list(p) for p in dict.fromkeys((now(name), role) for name, role in values["roles"])]
        if values.get("sorts"):
            sorts = json.loads(values["sorts"])
            values["sorts"] = json.dumps({**{now(n): how for n, how in sorts.items() if now(n) == n or now(n) not in sorts}}, ensure_ascii=False)
    return values


def _same(field, a, b):
    return series_name(a) == series_name(b) if field == "series" else a == b


def change(db, comic_id, values, back=()):
    """Correct these fields, and use the found value again for the ones in `back`. Needs a transaction."""
    now, scanned, typed = read(db, comic_id), found(db, comic_id), values
    if known := rules(db, _library(db, comic_id)):
        values = fitted(values, known)
    for field, value in values.items():
        if field == "cover_page":
            write(db, comic_id, field, value)
        elif field in scanned and _same(field, value, scanned[field]):
            back = (*back, field)
        elif not _same(field, value, now[field]):
            write(db, comic_id, field, value)
            db.execute("INSERT OR IGNORE INTO corrected VALUES (?,?,?)", (comic_id, field, json.dumps(now[field])))
            db.execute("DELETE FROM typed WHERE comic_id=? AND field=?", (comic_id, field))
            if typed[field] != value:
                note(db, comic_id, field, typed[field], value)
    for field in back:
        if field in scanned:
            db.execute("DELETE FROM typed WHERE comic_id=? AND field=?", (comic_id, field))
            write(db, comic_id, field, scanned[field])
            db.execute("DELETE FROM corrected WHERE comic_id=? AND field=?", (comic_id, field))


def look_again(db, comic_id=None):
    """The next scan reads the details of this title again, or of all, also when its files are unchanged."""
    db.execute("DELETE FROM looked WHERE comic_id=? OR ? IS NULL", (comic_id, comic_id))


def _plain(field, value):
    return json.dumps(sorted(map(list, value)) if field == "roles" else value)


def note(db, comic_id, field, value, now):
    """Remember a correction that a new name changes, as it was typed."""
    before = db.execute("SELECT now FROM typed WHERE comic_id=? AND field=?", (comic_id, field)).fetchone()
    if before and before[0] == _plain(field, value):       # changed once more
        db.execute("UPDATE typed SET now=? WHERE comic_id=? AND field=?", (_plain(field, now), comic_id, field))
    else:
        db.execute("INSERT OR REPLACE INTO typed VALUES (?,?,?,?)", (comic_id, field, json.dumps(value), _plain(field, now)))


def as_typed(db, fields):
    """Corrections again as they were typed, but for the new names that are left."""
    for r in db.execute(f"SELECT * FROM typed WHERE field IN ({','.join('?' * len(fields))})", fields).fetchall():
        field, value = r["field"], json.loads(r["value"])
        now = read(db, r["comic_id"])[field]
        if _plain(field, now) == r["now"] and field in found(db, r["comic_id"]):
            new = fitted({field: value}, rules(db, _library(db, r["comic_id"])))[field]
            if new != now:
                write(db, r["comic_id"], field, new)
            if new != value:
                db.execute("UPDATE typed SET now=? WHERE comic_id=? AND field=?", (_plain(field, new), r["comic_id"], field))
                continue
        db.execute("DELETE FROM typed WHERE comic_id=? AND field=?", (r["comic_id"], field))


def no_author(entry):
    """For a comic in a folder that an upload made: it is no author, and "Title (2)" would tell of another comic."""
    return {**entry, "creators": [], "authors": "", "from_folder": False}


def _library(db, comic_id):
    row = db.execute("SELECT library FROM comics WHERE id=?", (comic_id,)).fetchone()
    return row[0] if row else ""


def _part(db, comic_id, entry):
    """Genres that were corrected while the tags of the files were among them. Those that the file has as tags become tags, and what was taken off stays off."""
    now = read(db, comic_id)
    kept, typed = now["genres"], now["labels"] if "labels" in found(db, comic_id) else []       # tags typed since the update
    labels = [n for n in entry["labels"] if n in kept or n in typed]
    for field, value in (("genres", [n for n in kept if n not in entry["labels"] or n in entry["genres"]]), ("labels", labels + [n for n in typed if n not in labels])):
        write(db, comic_id, field, value)
        if value == entry[field]:
            db.execute("DELETE FROM corrected WHERE comic_id=? AND field=?", (comic_id, field))
        else:
            db.execute("INSERT OR IGNORE INTO corrected VALUES (?,?,?)", (comic_id, field, json.dumps(entry[field])))


def keep(db, comic_id, entry, library=""):
    """What a scan should save: the entry it made, but with the corrections. Notes what it found beneath them."""
    row = db.execute("SELECT uploaded FROM comics WHERE id=?", (comic_id,)).fetchone()
    if row and row[0] and entry.get("from_folder"):
        entry = no_author(entry)
    if genres := {r[0]: r[1] for r in db.execute("SELECT key, name FROM genre_rules")}:
        entry = {**entry, **{field: renamed(entry[field], genres) for field in ("genres", "labels")}}
    if known := rules(db, library or _library(db, comic_id)):
        entry = fitted(entry, known, "creators")
        entry["authors"] = ", ".join(entry["creators"]) or entry["authors"]
    # Not while its ComicInfo.xml cannot be read, as that may have tags
    if not entry.get("unread") and db.execute("DELETE FROM settings WHERE key='part:' || ?", (comic_id,)).rowcount:
        _part(db, comic_id, entry)
    corrected = found(db, comic_id)
    if not corrected:
        return entry
    now, entry = read(db, comic_id), dict(entry)
    for field in corrected:
        name = SCANNED.get(field, field)
        db.execute("UPDATE corrected SET found=? WHERE comic_id=? AND field=?", (json.dumps(entry[name]), comic_id, field))
        entry[name] = now[field]
    entry["authors"] = ", ".join(entry["creators"])
    return entry


def hold(db, comic_id, before, entry):
    """Keep the details in use, as corrections, where a scan would find something else from now on: `entry`, and not `before` any more."""
    keep(db, comic_id, before)      # parts what was corrected before the update, while the tags are known
    now, entry = read(db, comic_id), keep(db, comic_id, entry)
    for field in FIELDS:
        value = entry[SCANNED.get(field, field)]
        same = sorted(map(tuple, value)) == sorted(map(tuple, now[field])) if field == "roles" else _same(field, value, now[field])
        if not same:
            db.execute("INSERT OR IGNORE INTO corrected VALUES (?,?,?)", (comic_id, field, json.dumps(value)))
