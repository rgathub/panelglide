"""Another name for an author, a series or a publisher: in all titles, also in those that a scan finds later.

`name_rules` has the name by the old one, without capitals. A series is one of its library, the others are of all libraries.
The files stay as they are, so without the rule the next scan brings back what they say."""
import json

from . import details
from .access import rule
from .details import KINDS, fitted, key_of
from .shelves import composed, folded, series_key, series_name

FILTERS = {"authors": "author", "series": "series", "publishers": "publisher"}      # what a saved filter calls them


def shown(kind, name):
    return series_name(name) if kind == "series" else name


def _used(db, kind, library):
    """How many titles have each name, as it is stored. Also names of titles that are gone, and those beneath a correction: these can come back."""
    beneath = [json.loads(r[0]) for r in db.execute("SELECT o.found FROM corrected o JOIN comics c ON c.id=o.comic_id WHERE o.field=? AND (?='' OR c.library=?)",
                                                    (KINDS[kind], library, library))]
    none = {name: 0 for found in beneath for name in (found if kind == "authors" else [found]) if name}
    if kind == "authors":
        return none | dict(db.execute("SELECT name, count(*) n FROM comic_authors GROUP BY name ORDER BY n DESC, name").fetchall())
    where, values = ("WHERE library=?", (library,)) if kind == "series" else ("", ())
    return none | {n: c for n, c in db.execute(f"SELECT {KINDS[kind]}, count(*) n FROM comics {where} GROUP BY 1 ORDER BY n DESC, 1", values) if n}


def listed(db, kind):
    """Every name that is on the lists, and those that the admin changed."""
    on = "c.missing<2 AND c.library IN (SELECT id FROM libraries WHERE removed=0)"
    rows = db.execute(f"SELECT a.name, '', count(*) FROM comic_authors a JOIN comics c ON c.id=a.comic_id WHERE {on} GROUP BY 1" if kind == "authors" else
                      f"SELECT c.{KINDS[kind]}, {'c.library' if kind == 'series' else repr('')}, count(*) FROM comics c WHERE {on} AND c.{KINDS[kind]}<>'' GROUP BY 1, 2")
    names = {}
    for name, library, n in rows:
        at = shown(kind, name), library
        names[at] = names.get(at, 0) + n
    changed = [{"name": shown(kind, r["old"]), "now": shown(kind, r["now"]), "library": r["library"]}
               for r in db.execute("SELECT * FROM name_rules WHERE kind=? AND old<>now", (kind,))]
    return {"names": [{"name": name, "library": library, "comics": n} for (name, library), n in sorted(names.items(), key=lambda i: (i[0][0].casefold(), i[0]))],
            "changed": sorted(changed, key=lambda c: (c["name"].casefold(), c["library"]))}


def change(db, kind, name, now, library=""):
    """Give a name another one. Needs a transaction. Returns the old spellings and the new one, or None if no title has it.

    ValueError if the new name is one that was changed itself."""
    key, wanted, now = key_of(kind, name), key_of(kind, now), composed(now)
    used = _used(db, kind, library)
    spelled = sorted((n for n in used if key_of(kind, n) == key), key=lambda n: -used[n])
    known = {r["key"]: r["now"] for r in db.execute("SELECT key, now FROM name_rules WHERE kind=? AND library=?", (kind, library))}
    if not spelled:
        return ([], known[key]) if key in known and shown(kind, known[key]) == shown(kind, now) else None       # done before, with another spelling
    if wanted != key:
        if wanted in known and key_of(kind, known[wanted]) not in (key, wanted):
            raise ValueError(shown(kind, now))
        now = next((n for n in used if key_of(kind, n) == wanted), now)      # as it is spelled already
    fresh = {key: now, **{k: now for k, to in known.items() if key_of(kind, to) == key}}       # what was changed to this name goes along
    old = next((n for n in spelled if shown(kind, n) == name), spelled[0])
    db.execute("INSERT INTO name_rules VALUES (?,?,?,?,?) ON CONFLICT (kind, library, key) DO UPDATE SET now=excluded.now", (kind, library, key, old, now))
    db.executemany("UPDATE name_rules SET now=? WHERE kind=? AND library=? AND key=?", [(now, kind, library, k) for k in fresh])
    owners = {r[0] for r in db.execute("SELECT user_id FROM saved_filters WHERE ?='' OR library=?", (library, library))}
    knows = {u["id"] for u in db.execute("SELECT * FROM users").fetchall() if u["id"] in owners and _sees(db, u, kind, spelled, library)}
    _apply(db, kind, spelled, {kind: fresh}, library)
    _along(db, kind, key, now, library, knows)
    return spelled, now


def _sees(db, user, kind, spelled, library):
    """Whether this user may see a title with one of these names."""
    allowed, values = rule(user, library or None)
    holes = ",".join("?" * len(spelled))
    name = f"EXISTS (SELECT 1 FROM comic_authors a WHERE a.comic_id=c.id AND a.name IN ({holes}))" if kind == "authors" else f"c.{KINDS[kind]} IN ({holes})"
    return bool(db.execute(f"SELECT 1 FROM comics c WHERE {allowed} AND {name} LIMIT 1", (*values, *spelled)).fetchone())


def _apply(db, kind, spelled, rule, library):
    field, holes = KINDS[kind], ",".join("?" * len(spelled))
    if kind == "authors":
        ids = db.execute(f"SELECT DISTINCT comic_id FROM comic_authors WHERE name IN ({holes})", spelled)
    else:
        ids = db.execute(f"SELECT id FROM comics WHERE {field} IN ({holes}) AND (?='' OR library=?)", (*spelled, library, library))
    for comic_id in [r[0] for r in ids]:
        now = details.read(db, comic_id)
        now["sorts"] = db.execute("SELECT sorts FROM comics WHERE id=?", (comic_id,)).fetchone()[0]
        new, corrected = fitted(now, rule), details.found(db, comic_id)
        for name in (field, *(("roles",) if kind == "authors" else ())):
            if new[name] != now[name]:
                details.write(db, comic_id, name, new[name])
                if name in corrected:
                    details.note(db, comic_id, name, now[name], new[name])
        if new["sorts"] != now["sorts"]:
            db.execute("UPDATE comics SET sorts=? WHERE id=?", (new["sorts"], comic_id))
    for r in db.execute("SELECT o.comic_id, o.field, o.found FROM corrected o JOIN comics c ON c.id=o.comic_id "
                        "WHERE o.field IN (?,?) AND (?='' OR c.library=?)", (field, "roles" if kind == "authors" else field, library, library)).fetchall():
        value = json.loads(r["found"])
        if (new := fitted({r["field"]: value}, rule)[r["field"]]) != value:
            db.execute("UPDATE corrected SET found=? WHERE comic_id=? AND field=?", (json.dumps(new), r["comic_id"], r["field"]))


def _along(db, kind, key, now, library, knows):
    """What belongs to the name. It is copied, so that it is still there after an undo. Saved filters only of who `knows` the name: else a guessed one tells the new one."""
    if kind == "series":
        to = series_key(now)
        for table, last in (("hidden", "since"), ("views", "view")):
            db.execute(f"INSERT OR IGNORE INTO {table} (user_id, library, series, comic_id, {last}) SELECT user_id, library, ?, comic_id, {last} "
                       f"FROM {table} WHERE library=? AND series=? AND comic_id=''", (to, library, key))
    for r in db.execute("SELECT id, user_id, view FROM saved_filters WHERE ?='' OR library=?", (library, library)).fetchall():
        if r["user_id"] not in knows:
            continue
        view = json.loads(r["view"])
        for one in view.get("filters", ()):
            if one["kind"] == FILTERS[kind] and key_of(kind, one["value"]) == key:
                one["value"] = shown(kind, now)
        if (new := json.dumps(view)) != json.dumps(json.loads(r["view"])):
            db.execute("UPDATE saved_filters SET view=? WHERE id=?", (new, r["id"]))


def genre_along(db, key, now):
    """Rules of collections with this genre or tag get its new name, where the user may see a title that has it: else a guessed one tells the new one."""
    found = {}
    for r in db.execute("SELECT f.id AS filter_id, f.view, u.* FROM saved_filters f JOIN users u ON u.id=f.user_id").fetchall():
        view = json.loads(r["view"])
        ours = [one for one in view.get("filters", ()) if one["kind"] in ("genre", "label") and folded(one["value"]) == key]
        if not ours:
            continue
        if r["id"] not in found:
            allowed, values = rule(r)
            found[r["id"]] = any(folded(name) == key for (name,) in db.execute(
                "SELECT DISTINCT n.name FROM (SELECT comic_id, tag AS name FROM comic_tags UNION ALL SELECT comic_id, name FROM comic_labels) n "
                f"JOIN comics c ON c.id=n.comic_id WHERE {allowed}", values))
        if found[r["id"]]:
            for one in ours:
                one["value"] = now
            db.execute("UPDATE saved_filters SET view=? WHERE id=?", (json.dumps(view), r["filter_id"]))


def undo(db, kind, name, library=""):
    """Brings back what was typed. The next scan does it for what the files say. Needs a transaction."""
    if not db.execute("DELETE FROM name_rules WHERE kind=? AND library=? AND key=?", (kind, library, key_of(kind, name))).rowcount:
        return False
    details.as_typed(db, (KINDS[kind], *(("roles",) if kind == "authors" else ())))
    return True
