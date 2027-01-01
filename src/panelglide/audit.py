"""The activity log for admins: who changed what in the library, when, and with which key. What people read is not in it.

Every address that changes something is in WHAT or in LEFT_OUT, which a test checks, so that a new one is not forgotten."""
import logging
import sqlite3
import time

from fastapi import Request
from fastapi.concurrency import run_in_threadpool

log = logging.getLogger(__name__)
KEPT = 90 * 24 * 3600
MOST, MOST_OWN, MOST_FAILED = 50_000, 50_000, 10_000
NAMED = 300     # letters
TROUBLE = sqlite3.Error, UnicodeError       # the latter for half a character, which JSON can hold and the database not
FAILED = "sign-in-failed"
OWN = "sign-in", "own-password", "key-add", "key-delete"      # what everybody can do
WHAT = {
    "POST /api/login": "sign-in", "POST /api/v1/sign-in": "sign-in",
    "PUT /api/me/password": "own-password", "POST /api/me/keys": "key-add", "DELETE /api/me/keys/{key_id}": "key-delete", "DELETE /api/v1/me/key": "key-delete",
    "POST /api/users": "user-add", "PUT /api/users/{user_id}": "user-change", "DELETE /api/users/{user_id}": "user-delete",
    "POST /api/v1/users": "user-add", "PATCH /api/v1/users/{user_id}": "user-change",
    "POST /api/trash": "trash", "POST /api/trash/back": "trash-back", "POST /api/trash/empty": "trash-empty",
    "POST /api/v1/trash": "trash", "POST /api/v1/trash/restore": "trash-back",
    "POST /api/comics/clear": "clear", "POST /api/v1/missing/clear": "clear", "DELETE /api/comics/{comic_id}/files/{name}": "file-delete",
    "POST /api/uploads/{upload_id}/finish": "upload", "POST /api/v1/uploads/{upload_id}/finish": "upload",
    "PUT /api/comics/{comic_id}/details": "details", "PUT /api/details": "details", "PUT /api/details/rows": "details", "POST /api/lookup/accept": "details",
    "PATCH /api/v1/comics/{comic_id}/details": "details",
    "PUT /api/comics/{comic_id}/cover": "cover", "PUT /api/v1/comics/{comic_id}/cover": "cover", "POST /api/v1/comics/{comic_id}/cover": "cover",
    "DELETE /api/v1/comics/{comic_id}/cover": "cover",
    "POST /api/comics/{comic_id}/contents": "contents", "DELETE /api/comics/{comic_id}/contents": "contents",
    "POST /api/libraries/{library_id}/contents": "contents", "DELETE /api/libraries/{library_id}/contents": "contents",
    "PUT /api/comics/{comic_id}/kind": "details", "PUT /api/v1/comics/{comic_id}/kind": "details", "PUT /api/magazines": "details",
    "PUT /api/comics/{comic_id}/direction": "direction", "PUT /api/series/direction": "direction", "PUT /api/v1/comics/{comic_id}/direction": "direction",
    "POST /api/panels/files/{key}": "panels-import", "POST /api/v1/panels/imports/{import_id}": "panels-import",
    "PUT /api/comics/{comic_id}/pages/{number}/panels": "panels", "DELETE /api/comics/{comic_id}/pages/{number}/panels": "panels",
    "PUT /api/v1/comics/{comic_id}/panels/{page}": "panels", "DELETE /api/v1/comics/{comic_id}/panels/{page}": "panels",
    "POST /api/comics/{comic_id}/process": "find-panels", "POST /api/v1/comics/{comic_id}/panels/find": "find-panels",
    "PUT /api/genres": "names", "POST /api/genres/undo": "names", "PUT /api/names/{kind}": "names", "POST /api/names/{kind}/undo": "names",
    "POST /api/v1/genres/rename": "names", "POST /api/v1/genres/undo": "names", "POST /api/v1/names/{kind}/rename": "names", "POST /api/v1/names/{kind}/undo": "names",
    "PUT /api/author": "author", "PUT /api/author/photo": "author",
    "POST /api/tags": "access", "PUT /api/tags/{tag_id}": "access", "DELETE /api/tags/{tag_id}": "access", "PUT /api/tags/{tag_id}/comics": "access", "PUT /api/ages": "access",
    "POST /api/v1/access-tags": "access", "PATCH /api/v1/access-tags/{tag_id}": "access", "PUT /api/v1/access-tags/{tag_id}/comics/{comic_id}": "access",
    "DELETE /api/v1/access-tags/{tag_id}/comics/{comic_id}": "access", "PUT /api/v1/comics/{comic_id}/age": "access", "DELETE /api/v1/comics/{comic_id}/age": "access",
    "POST /api/libraries": "library-add", "POST /api/v1/libraries": "library-add", "DELETE /api/libraries/{library_id}": "library-delete",
    "PUT /api/libraries/{library_id}": "library-change", "PATCH /api/v1/libraries/{library_id}": "library-change",
    "PUT /api/libraries/{library_id}/columns": "library-change", "PUT /api/libraries/{library_id}/finding": "library-change",
    "PUT /api/libraries/{library_id}/splitting": "library-change", "PUT /api/libraries/{library_id}/left-out": "library-change",
    "PUT /api/libraries/{library_id}/guided": "library-change", "POST /api/columns/model": "settings", "DELETE /api/columns/model": "settings", "POST /api/comics/{comic_id}/guided": "find-columns",
    "PUT /api/finder": "settings", "PUT /api/scan": "settings", "PUT /api/largest-page": "settings", "PUT /api/match/providers/{provider}": "settings", "PUT /api/authors/lookup": "settings",
    "PUT /api/tongues/{code}": "settings", "DELETE /api/tongues/{code}": "settings",
}
# What only concerns the one who asks, changes nothing, or is a step of something above
LEFT_OUT = {
    "POST /api/logout", "PUT /api/me/preferences", "PUT /api/me/settings", "POST /api/me/looks", "PUT /api/me/looks/{look_id}", "DELETE /api/me/looks/{look_id}",
    "DELETE /api/me/sessions", "DELETE /api/me/sessions/{session_id}", "PUT /api/stars",
    "POST /api/filters", "PUT /api/filters/{filter_id}", "DELETE /api/filters/{filter_id}",
    "POST /api/collections/read", "POST /api/collections/import", "DELETE /api/collections/{collection_id}/gaps/{gap}", "POST /api/collections",
    "PUT /api/collections/{collection_id}", "DELETE /api/collections/{collection_id}",
    "PUT /api/collections/{collection_id}/comics/{comic_id}", "DELETE /api/collections/{collection_id}/comics/{comic_id}",
    "PUT /api/comics/{comic_id}/place", "PUT /api/comics/{comic_id}/finished", "PUT /api/comics/{comic_id}/hidden", "PUT /api/series/hidden",
    "POST /api/comics/{comic_id}/reading", "PUT /api/comics/{comic_id}/view",
    "PUT /api/comics/{comic_id}/bookmarks/{page}/{panel}", "DELETE /api/comics/{comic_id}/bookmarks/{page}/{panel}",
    "PUT /api/comics/{comic_id}/highlights/{key}", "DELETE /api/comics/{comic_id}/highlights/{key}",
    "PUT /api/v1/comics/{comic_id}/progress", "DELETE /api/v1/comics/{comic_id}/progress",
    "PUT /api/v1/comics/{comic_id}/bookmarks/{page}/{panel}", "DELETE /api/v1/comics/{comic_id}/bookmarks/{page}/{panel}",
    "PUT /api/v1/comics/{comic_id}/highlights/{highlight_id}", "DELETE /api/v1/comics/{comic_id}/highlights/{highlight_id}",
    "PUT /api/v1/comics/{comic_id}/stars", "DELETE /api/v1/comics/{comic_id}/stars", "PUT /api/v1/comics/{comic_id}/hidden", "DELETE /api/v1/comics/{comic_id}/hidden",
    "POST /api/v1/collections", "PATCH /api/v1/collections/{collection_id}", "DELETE /api/v1/collections/{collection_id}",
    "PUT /api/v1/collections/{collection_id}/comics/{comic_id}", "DELETE /api/v1/collections/{collection_id}/comics/{comic_id}", "POST /api/v1/comics/{comic_id}/reading",
    "POST /koreader/users/create", "PUT /koreader/syncs/progress",
    "POST /api/pictures", "POST /api/trash/look", "POST /api/v1/trash/preview", "POST /api/details/export", "POST /api/list", "POST /api/libraries/{library_id}/read",
    "POST /api/uploads", "PUT /api/uploads/{upload_id}", "PUT /api/uploads/{upload_id}/files/{name}", "DELETE /api/uploads/{upload_id}",
    "POST /api/v1/uploads", "PUT /api/v1/uploads/{upload_id}", "DELETE /api/v1/uploads/{upload_id}",
    "POST /api/panels/files", "DELETE /api/panels/files/{key}", "POST /api/v1/panels/imports", "DELETE /api/v1/panels/imports/{import_id}",
    "POST /api/scan", "POST /api/v1/scan", "POST /api/libraries/{library_id}/scan", "POST /api/v1/libraries/{library_id}/scan",
    "POST /api/lookup", "DELETE /api/lookup", "POST /api/lookup/refuse", "POST /api/authors/lookup", "DELETE /api/authors/lookup",
    "PUT /api/checkup/kept", "PUT /api/checkup/apart", "POST /api/v1/checkup/keep", "POST /api/v1/checkup/apart",
}
# What one can look for: the titles, the people, and how the app is set up
GROUPS = {
    "titles": ("trash", "trash-back", "trash-empty", "clear", "file-delete", "upload", "details", "cover", "contents", "direction", "panels", "panels-import", "find-panels", "find-columns", "names", "author"),
    "people": ("sign-in", FAILED, "own-password", "key-add", "key-delete", "user-add", "user-change", "user-delete", "access"),
    "setup": ("library-add", "library-change", "library-delete", "settings"),
}
# The one field that says what it is about, where the address does not. The others in a body are not looked at: anybody can send more than is asked for,
# and one can be a password. Where nothing is here, the address or the route itself says it with `note`
READS = {
    "POST /api/me/keys": "name", "POST /api/users": "name", "POST /api/v1/users": "name", "POST /api/tags": "name", "POST /api/v1/access-tags": "name",
    "POST /api/libraries": "name", "POST /api/v1/libraries": "name",
    "PUT /api/details": "comics", "PUT /api/details/rows": "rows",        # all of them are changed, or none
    "PUT /api/genres": "genre", "POST /api/genres/undo": "genre", "POST /api/v1/genres/rename": "name", "POST /api/v1/genres/undo": "name",
    "PUT /api/names/{kind}": "name", "POST /api/names/{kind}/undo": "name", "POST /api/v1/names/{kind}/rename": "name", "POST /api/v1/names/{kind}/undo": "name",
}
# Where the name of what an address is about can be found before it is changed or gone
TABLES = {"comic_id": ("comics", "title"), "user_id": ("users", "name"), "library_id": ("libraries", "name"), "tag_id": ("tags", "name"), "key_id": ("keys", "name")}


def record(store, action, *, who=None, key=None, about=None, count=1, place=None):
    """Never stops what it writes about."""
    now = time.time()
    about = about and str(about)[:NAMED].encode("utf-8", "replace").decode()       # half a character, which JSON can hold and the database not
    try:
        with store.db() as db:
            db.execute("INSERT INTO activity (at, action, who, key, about, count, place) VALUES (?,?,?,?,?,?,?)",
                       (now, action, who, key, about, count, place))
            db.execute("DELETE FROM activity WHERE at<?", (now - KEPT,))
            # Each kind is counted apart. Where there is too much, what goes is the oldest of who has the most, so that nobody can push out what the others did
            own = ",".join(f"'{a}'" for a in OWN)
            some, most = (f"='{FAILED}'", MOST_FAILED) if action == FAILED else (f" IN ({own})", MOST_OWN) if action in OWN else (f" NOT IN ('{FAILED}',{own})", MOST)
            by = "place" if action == FAILED else "who"
            for _ in range(db.execute(f"SELECT count(*) FROM activity WHERE action{some}").fetchone()[0] - most):
                full = db.execute(f"SELECT {by} FROM activity WHERE action{some} GROUP BY {by} ORDER BY count(*) DESC, min(id) LIMIT 1").fetchone()[0]
                db.execute(f"DELETE FROM activity WHERE id=(SELECT min(id) FROM activity WHERE action{some} AND {by} IS ?)", (full,))
    except TROUBLE:
        log.exception("cannot write to the activity log")


def _about(store, path, field, body):
    """What this is about: a name, and how many."""
    said = body.get(field) if field and isinstance(body, dict) else None
    with store.db() as db:
        def name(table, column, key, by="id"):
            row = db.execute(f"SELECT {column} FROM {table} WHERE {by}=?", (key,)).fetchone()
            return row and row[0]
        for part in ("comic_id", "user_id", "library_id", "tag_id", "key_id"):
            if part in path and (found := name(*TABLES[part], path[part])):
                return found, 1
        if isinstance(said, list) and said:
            ids = [i for i in (one.get("id") if isinstance(one, dict) else one for one in said) if isinstance(i, str)] or [""]
            return name("comics", "title", ids[0]), len(set(ids))
    said = " ".join(said.split()) if isinstance(said, str) else None        # as the app keeps a name: only spaces would show nothing
    return said or next((path[k] for k in ("provider", "code", "kind") if k in path), None), 1


async def watch(request: Request):
    """Before each request that changes something: what it is about, as that can be gone afterwards."""
    address = f"{request.method} {request.scope['route'].path}"
    action, field = WHAT.get(address), READS.get(address)
    if not action:
        return
    body = None
    if field and "json" in request.headers.get("content-type", "").lower():
        try:
            body = await request.json()
        except ValueError:      # refused in a moment, or a picture that says it is JSON
            pass
    try:
        about = await run_in_threadpool(_about, request.app.state.store, request.path_params, field, body)
    except TROUBLE:
        log.exception("cannot read what a change is about")
        about = None, 1
    if action == "author":
        about = request.query_params.get("name"), 1
    request.state.activity = action, *about


def note(request, about, count=1):
    """For what only shows once it is done. Nothing is written down if `count` is 0."""
    if noted := getattr(request.state, "activity", None):
        request.state.activity = noted[0], about, count


def several(request, titles):
    """The titles that it was done to, which can be fewer than were asked for."""
    note(request, titles[0] if titles else None, len(titles))


async def done(request, response):
    """After it: written down if it was done."""
    if not (noted := getattr(request.state, "activity", None)) or response.status_code >= 400:
        return
    action, about, count = noted
    if not count:
        return
    me = getattr(request.state, "me", None)
    who, key = (me["name"], me["key_id"] if "key_id" in me.keys() else None) if me else (about if action == "sign-in" else None, None)
    await run_in_threadpool(_write, request, action, who, key, None if action == "sign-in" else about, count)


def _write(request, action, who, key, about, count):
    store = request.app.state.store
    if key:
        try:
            with store.db() as db:
                row = db.execute("SELECT name FROM keys WHERE id=?", (key,)).fetchone()
        except TROUBLE:
            row = None
        key = row[0] if row else about if action == "key-delete" else ""
    record(store, action, who=who, key=key, about=about, count=count, place=request.client.host if request.client else None)


def entries(store, before=None, limit=100, only=None):
    """The newest first. `before`: the id of the last one that is known."""
    where, values = ["at>=?"], [time.time() - KEPT]
    if before:
        where, values = where + ["id<?"], values + [before]
    if only:
        where, values = where + [f"action IN ({','.join('?' * len(only))})"], values + list(only)
    with store.db() as db:
        return [dict(r) for r in db.execute(f"SELECT * FROM activity WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT ?", (*values, limit))]
