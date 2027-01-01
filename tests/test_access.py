"""Hidden means hidden: what each kind of user gets from every address."""
import hashlib

from fastapi.testclient import TestClient
from helpers import NEW, give, make_comic, rows, sign_in, titles, work

from panelglide.scan import scan
from panelglide.web import create_app

OPEN, EVERYONE, FIXER, EDITOR, ADMIN = "no sign-in", "everyone", "whoever may fix", "whoever may edit", "the admin"
KEY, MANAGE = "a key, and never the cookie", "an admin key"
UPLOADER, DOWNLOADER, WATCHER = "whoever may upload", "whoever may download", "whoever may see how scans go"
# Who may use each address of the server
WHO = {
    "GET /": OPEN, "GET /assets/{name}": OPEN, "GET /api/health": OPEN, "POST /api/login": OPEN,
    "POST /api/logout": EVERYONE, "GET /api/me": EVERYONE, "PUT /api/me/password": EVERYONE, "PUT /api/me/preferences": EVERYONE,
    "GET /api/me/sessions": EVERYONE, "DELETE /api/me/sessions": EVERYONE, "DELETE /api/me/sessions/{session_id}": EVERYONE,
    "GET /api/comics/{comic_id}/file": DOWNLOADER, "GET /api/comics/{comic_id}/contents": EVERYONE,
    "GET /api/comics/{comic_id}/progress": EVERYONE,
    "POST /api/comics/{comic_id}/contents": EDITOR, "DELETE /api/comics/{comic_id}/contents": EDITOR,
    "POST /api/libraries/{library_id}/contents": ADMIN, "DELETE /api/libraries/{library_id}/contents": ADMIN,
    "GET /api/highlights": EVERYONE, "PUT /api/comics/{comic_id}/highlights/{key}": EVERYONE, "DELETE /api/comics/{comic_id}/highlights/{key}": EVERYONE,
    "GET /api/comics/{comic_id}/chapters/{number}": EVERYONE, "GET /api/comics/{comic_id}/pictures": EVERYONE,
    "PUT /api/comics/{comic_id}/kind": ADMIN, "PUT /api/magazines": ADMIN,
    "GET /api/libraries/{library_id}/left-out": ADMIN, "PUT /api/libraries/{library_id}/left-out": ADMIN,
    "GET /api/authors": EVERYONE, "GET /api/author": EVERYONE, "GET /api/author/photo": EVERYONE, "GET /api/author/search": EDITOR,
    "PUT /api/author": EDITOR, "PUT /api/author/photo": EDITOR,
    "GET /api/authors/lookup": ADMIN, "PUT /api/authors/lookup": ADMIN, "POST /api/authors/lookup": ADMIN, "DELETE /api/authors/lookup": ADMIN,
    "GET /api/comics": EVERYONE, "GET /api/home": EVERYONE, "GET /api/stats": EVERYONE,
    "GET /api/comics/{comic_id}": EVERYONE, "GET /api/comics/{comic_id}/cover": EVERYONE,
    "GET /api/comics/{comic_id}/pages/{number}": EVERYONE, "PUT /api/comics/{comic_id}/place": EVERYONE,
    "PUT /api/comics/{comic_id}/finished": EVERYONE, "POST /api/comics/{comic_id}/reading": EVERYONE,
    "PUT /api/comics/{comic_id}/hidden": EVERYONE, "PUT /api/series/hidden": EVERYONE,
    "GET /sw.js": OPEN, "GET /api/bookmarks": EVERYONE, "GET /api/stats/year": EVERYONE,
    "PUT /api/comics/{comic_id}/bookmarks/{page}/{panel}": EVERYONE, "DELETE /api/comics/{comic_id}/bookmarks/{page}/{panel}": EVERYONE,
    "POST /api/collections/read": EVERYONE, "POST /api/collections/import": EVERYONE, "GET /api/collections/{collection_id}/file": EVERYONE, "DELETE /api/collections/{collection_id}/gaps/{gap}": EVERYONE,
    "GET /api/collections": EVERYONE, "POST /api/collections": EVERYONE,
    "PUT /api/collections/{collection_id}": EVERYONE,
    "PUT /api/collections/{collection_id}/comics/{comic_id}": EVERYONE,
    "DELETE /api/collections/{collection_id}/comics/{comic_id}": EVERYONE, "DELETE /api/collections/{collection_id}": EVERYONE,
    "PUT /api/comics/{comic_id}/direction": FIXER, "PUT /api/series/direction": FIXER,
    "PUT /api/comics/{comic_id}/pages/{number}/panels": FIXER, "DELETE /api/comics/{comic_id}/pages/{number}/panels": FIXER,
    "GET /api/comics/{comic_id}/details": EDITOR, "PUT /api/comics/{comic_id}/details": EDITOR, "PUT /api/details": EDITOR, "GET /api/comics/{comic_id}/files": EDITOR, "DELETE /api/comics/{comic_id}/files/{name}": ADMIN, "GET /api/comics/{comic_id}/files/{name}/picture": EDITOR,
    "PUT /api/comics/{comic_id}/cover": EDITOR, "POST /api/pictures": EDITOR, "PUT /api/details/rows": EDITOR, "GET /api/match/providers": EDITOR, "GET /api/match/search": EDITOR, "GET /api/match/results/{provider}/{key}": EDITOR, "PUT /api/match/providers/{provider}": ADMIN, "GET /api/comics/{comic_id}/match": EDITOR, "GET /api/comics/{comic_id}/match/{provider}/{key}": EDITOR, 
    "GET /api/uploads": UPLOADER, "POST /api/uploads": UPLOADER, "PUT /api/uploads/{upload_id}": UPLOADER,
    "PUT /api/uploads/{upload_id}/files/{name}": UPLOADER,
    "POST /api/uploads/{upload_id}/finish": UPLOADER, "DELETE /api/uploads/{upload_id}": UPLOADER,
    "GET /api/status": WATCHER, "PUT /api/libraries/{library_id}/finding": ADMIN, "PUT /api/libraries/{library_id}/splitting": ADMIN, "PUT /api/libraries/{library_id}/guided": ADMIN,
    "GET /api/columns/model": ADMIN, "POST /api/columns/model": ADMIN, "DELETE /api/columns/model": ADMIN, "POST /api/comics/{comic_id}/guided": FIXER, "PUT /api/finder": ADMIN, "POST /api/libraries/{library_id}/scan": ADMIN, "POST /api/scan": ADMIN, "PUT /api/scan": ADMIN, "PUT /api/largest-page": ADMIN, "POST /api/comics/{comic_id}/process": FIXER,
    "GET /api/activity": ADMIN, "GET /api/users": ADMIN, "POST /api/users": ADMIN, "PUT /api/users/{user_id}": ADMIN, "DELETE /api/users/{user_id}": ADMIN,
    "GET /api/users/{user_id}/comics": ADMIN,
    "GET /api/tags": ADMIN, "POST /api/tags": ADMIN, "PUT /api/tags/{tag_id}": ADMIN, "DELETE /api/tags/{tag_id}": ADMIN,
    "PUT /api/tags/{tag_id}/comics": ADMIN, "PUT /api/ages": ADMIN,
    "PUT /api/stars": EVERYONE,
    "GET /api/lookup": EDITOR, "POST /api/lookup": EDITOR, "DELETE /api/lookup": EDITOR, "GET /api/lookup/suggestions": EDITOR,
    "POST /api/lookup/accept": EDITOR, "POST /api/lookup/refuse": EDITOR,
    "GET /api/names/{kind}": ADMIN, "PUT /api/names/{kind}": ADMIN, "POST /api/names/{kind}/undo": ADMIN, "PUT /api/checkup/apart": ADMIN,
    "GET /api/genres": ADMIN, "PUT /api/genres": ADMIN, "POST /api/genres/undo": ADMIN, "POST /api/comics/clear": ADMIN,
    "GET /api/libraries": ADMIN, "POST /api/libraries": ADMIN, "PUT /api/libraries/{library_id}": ADMIN,
    "DELETE /api/libraries/{library_id}": ADMIN,
    "GET /api/words": EVERYONE,
    "GET /api/tongues/{code}": EVERYONE, "PUT /api/tongues/{code}": ADMIN, "DELETE /api/tongues/{code}": ADMIN,
    "GET /api/comics/{comic_id}/like": EVERYONE,
    "GET /api/comics/{comic_id}/panels/file": ADMIN, "GET /api/libraries/{library_id}/panels/file": ADMIN, "POST /api/panels/files": ADMIN,
    "POST /api/panels/files/{key}": ADMIN, "DELETE /api/panels/files/{key}": ADMIN,
    "POST /api/details/export": ADMIN,     "GET /api/comics/{comic_id}/notes": EVERYONE, "GET /api/notes": EVERYONE, "POST /api/list": EVERYONE,
    "GET /api/checkup": ADMIN, "PUT /api/checkup/kept": ADMIN,
    "GET /api/trash": ADMIN, "POST /api/trash": ADMIN, "POST /api/trash/look": ADMIN, "POST /api/trash/back": ADMIN, "POST /api/trash/empty": ADMIN,
    "GET /api/history": EVERYONE, "GET /api/comics/{comic_id}/history": EVERYONE,
    "PUT /api/me/settings": EVERYONE, "POST /api/me/looks": EVERYONE, "PUT /api/me/looks/{look_id}": EVERYONE, "DELETE /api/me/looks/{look_id}": EVERYONE,
    "PUT /api/comics/{comic_id}/view": EVERYONE,
    "GET /api/filters": EVERYONE, "POST /api/filters": EVERYONE, "PUT /api/filters/{filter_id}": EVERYONE, "DELETE /api/filters/{filter_id}": EVERYONE,
    "PUT /api/libraries/{library_id}/columns": ADMIN, "POST /api/libraries/{library_id}/read": ADMIN,
    "GET /api/me/keys": EVERYONE, "POST /api/me/keys": EVERYONE, "DELETE /api/me/keys/{key_id}": EVERYONE,
    "POST /koreader/users/create": OPEN, "GET /api/v1/openapi.json": OPEN, "POST /api/v1/sign-in": OPEN,
    **dict.fromkeys((
        "GET /opds", "GET /opds/reading", "GET /opds/recent", "GET /opds/collections", "GET /opds/collections/{collection_id}", "GET /opds/libraries/{library}",
        "GET /opds/series", "GET /opds/series/volumes", "GET /opds/titles", "GET /opds/authors", "GET /opds/authors/titles", "GET /opds/search", "GET /opds/search.xml",
        "GET /opds/comics/{comic_id}/cover", "GET /opds/comics/{comic_id}/pages/{number}", "GET /opds/comics/{comic_id}/file/{name}",
        "GET /koreader/users/auth", "GET /koreader/syncs/progress/{document}", "PUT /koreader/syncs/progress",
        "GET /api/v1/me", "GET /api/v1/libraries", "GET /api/v1/libraries/{library_id}", "GET /api/v1/comics", "GET /api/v1/comics/{comic_id}", "GET /api/v1/comics/{comic_id}/cover",
        "GET /api/v1/comics/{comic_id}/pages/{number}", "GET /api/v1/comics/{comic_id}/file", "GET /api/v1/comics/{comic_id}/progress", "PUT /api/v1/comics/{comic_id}/progress", "DELETE /api/v1/comics/{comic_id}/progress",
        "GET /api/v1/bookmarks", "PUT /api/v1/comics/{comic_id}/bookmarks/{page}/{panel}", "DELETE /api/v1/comics/{comic_id}/bookmarks/{page}/{panel}",
        "GET /api/v1/highlights", "PUT /api/v1/comics/{comic_id}/highlights/{highlight_id}", "DELETE /api/v1/comics/{comic_id}/highlights/{highlight_id}",
        "PUT /api/v1/comics/{comic_id}/stars", "DELETE /api/v1/comics/{comic_id}/stars", "PUT /api/v1/comics/{comic_id}/hidden", "DELETE /api/v1/comics/{comic_id}/hidden",
        "GET /api/v1/collections", "POST /api/v1/collections", "GET /api/v1/collections/{collection_id}", "PATCH /api/v1/collections/{collection_id}",
        "PUT /api/v1/collections/{collection_id}/comics/{comic_id}", "DELETE /api/v1/collections/{collection_id}/comics/{comic_id}", "DELETE /api/v1/collections/{collection_id}",
        "POST /api/v1/comics/{comic_id}/reading", "GET /api/v1/statistics", "GET /api/v1/statistics/{year}", "GET /api/v1/history",
        "GET /api/v1/comics/{comic_id}/panels", "GET /api/v1/comics/{comic_id}/contents", "GET /api/v1/comics/{comic_id}/parts/{number}", "GET /api/v1/comics/{comic_id}/pictures",
        "GET /api/v1/series", "GET /api/v1/authors", "GET /api/v1/author", "GET /api/v1/author/photo", "GET /api/v1/home", "GET /api/v1/changes"), KEY),
    **dict.fromkeys((
        "POST /api/v1/libraries", "PATCH /api/v1/libraries/{library_id}", "GET /api/v1/folders", "GET /api/v1/state", "POST /api/v1/scan", "POST /api/v1/libraries/{library_id}/scan",
        "POST /api/v1/uploads", "PUT /api/v1/uploads/{upload_id}", "DELETE /api/v1/uploads/{upload_id}", "POST /api/v1/uploads/{upload_id}/finish", "GET /api/v1/comics/{comic_id}/details",
        "PATCH /api/v1/comics/{comic_id}/details", "PUT /api/v1/comics/{comic_id}/cover", "POST /api/v1/comics/{comic_id}/cover", "DELETE /api/v1/comics/{comic_id}/cover",
        "GET /api/v1/providers", "GET /api/v1/matches", "GET /api/v1/matches/{provider}/{match_id}", "PUT /api/v1/comics/{comic_id}/age", "DELETE /api/v1/comics/{comic_id}/age", "PUT /api/v1/comics/{comic_id}/kind",
        "GET /api/v1/access-tags", "POST /api/v1/access-tags", "PATCH /api/v1/access-tags/{tag_id}", "PUT /api/v1/access-tags/{tag_id}/comics/{comic_id}",
        "DELETE /api/v1/access-tags/{tag_id}/comics/{comic_id}", "GET /api/v1/genres", "POST /api/v1/genres/rename", "POST /api/v1/genres/undo", "GET /api/v1/names/{kind}",
        "POST /api/v1/names/{kind}/rename", "POST /api/v1/names/{kind}/undo", "PUT /api/v1/comics/{comic_id}/panels/{page}",
        "DELETE /api/v1/comics/{comic_id}/panels/{page}", "POST /api/v1/comics/{comic_id}/panels/find", "PUT /api/v1/comics/{comic_id}/direction", "GET /api/v1/checkup",
        "GET /api/v1/comics/{comic_id}/panels/export", "GET /api/v1/libraries/{library_id}/panels/export", "POST /api/v1/panels/imports",
        "POST /api/v1/panels/imports/{import_id}", "DELETE /api/v1/panels/imports/{import_id}",
        "POST /api/v1/checkup/keep", "POST /api/v1/checkup/apart", "GET /api/v1/incomplete", "GET /api/v1/unreadable", "POST /api/v1/missing/clear", "POST /api/v1/trash/preview", "GET /api/v1/trash",
        "POST /api/v1/trash", "POST /api/v1/trash/restore", "GET /api/v1/users", "POST /api/v1/users", "GET /api/v1/users/{user_id}", "PATCH /api/v1/users/{user_id}"), MANAGE),
    "DELETE /api/v1/me/key": KEY,        # the last, as it ends the key
}
LIST = b"<ReadingList><Books><Book Series='Other' Number='1'/></Books></ReadingList>"
# A body that each address accepts, so that a refusal is about who asks
BODY = {
    "PUT /api/checkup/kept": {"comics": []}, "PUT /api/checkup/apart": {"kind": "authors", "names": ["A", "a"]},
    "POST /api/lookup": {"comics": ["x"], "fields": ["year"]}, "POST /api/lookup/accept": {}, "POST /api/lookup/refuse": {"comics": []},
    "PUT /api/names/{kind}": {"name": "A", "now": "B"}, "POST /api/names/{kind}/undo": {"name": "A"},
    "POST /api/panels/files/{key}": {}, "POST /api/v1/panels/imports/{import_id}": {},
    "PUT /api/tongues/{code}": {"Home": "Heim"}, "POST /api/list": {"comics": []},  "POST /api/details/export": {"comics": []},
    "POST /api/trash": {"comics": []}, "POST /api/trash/look": {"comics": []}, "POST /api/trash/back": {"keys": []}, "POST /api/trash/empty": {"keys": []},
    "PUT /api/authors/lookup": {"on": False}, "PUT /api/author": {"text": "", "years": ""},
    "PUT /api/me/settings": {'shelves': 'wood', 'follow': False, 'day': 'daylight', 'night': 'slate', 'view': 'panels', 'strips': None, 'book': {'font': 'serif', 'align': 'start', 'lines': 'normal', 'margins': 'normal', 'paper': 'dark', 'flow': 'pages'}},
    "POST /api/me/looks": {'name': 'Mine', 'background': '#262b34', 'text': '#eeebe3', 'accent': '#8fd0ea', 'shelf': '#3d4654'}, "PUT /api/me/looks/{look_id}": {'name': 'Changed', 'background': '#262b34', 'text': '#eeebe3', 'accent': '#8fd0ea', 'shelf': '#3d4654'}, "PUT /api/comics/{comic_id}/view": {"view": "full"},
    "POST /api/filters": {"name": "Mine", "library": "main", "home": True, "view": {"filters": [], "sort": "title", "descending": False, "grouped": False}},
    "PUT /api/filters/{filter_id}": {"home": False}, "PUT /api/libraries/{library_id}/columns": {"name": "Read", "seen": "everyone"}, "POST /api/libraries/{library_id}/read": {"name": "Read"},
    "POST /api/me/keys": {"name": "Kobo", "days": None, "password": NEW},
    "PUT /koreader/syncs/progress": {"document": "0" * 32, "progress": "1", "percentage": .5, "device": "x", "device_id": "x"},
    "PUT /api/v1/comics/{comic_id}/progress": {"finished": True},
    "PUT /api/v1/comics/{comic_id}/bookmarks/{page}/{panel}": {"note": "Good one"}, "PUT /api/v1/comics/{comic_id}/stars": {"stars": 4},
    "PUT /api/v1/comics/{comic_id}/highlights/{highlight_id}": {"page": 0, "panel": 0, "start": 0, "end": 4, "text": "Good"},
    "POST /api/v1/collections": {"name": "By key"}, "PATCH /api/v1/collections/{collection_id}": {"name": "Mine"}, "POST /api/v1/comics/{comic_id}/reading": {"seconds": 1, "pages": 1},
    "POST /api/v1/libraries": {"name": "New", "folder": "none"}, "PATCH /api/v1/libraries/{library_id}": {}, "POST /api/v1/uploads": {"library": "none", "name": "a.cbz", "size": 5},
    "PATCH /api/v1/comics/{comic_id}/details": {"title": "X"}, "POST /api/v1/comics/{comic_id}/cover": {"url": "https://example.org/a.jpg"}, "PUT /api/v1/comics/{comic_id}/age": {"age": 13}, "PUT /api/v1/comics/{comic_id}/kind": {"kind": "book"},
    "POST /api/v1/access-tags": {"name": "New"}, "PATCH /api/v1/access-tags/{tag_id}": {"name": "New"}, "POST /api/v1/genres/rename": {"name": "A", "now": "B"}, "POST /api/v1/genres/undo": {"name": "A"},
    "POST /api/v1/names/{kind}/rename": {"name": "A", "now": "B"}, "POST /api/v1/names/{kind}/undo": {"name": "A"},
    "PUT /api/v1/comics/{comic_id}/panels/{page}": {"version": "x", "mode": "full"}, "PUT /api/v1/comics/{comic_id}/direction": {"direction": "rtl"},
    "POST /api/v1/checkup/keep": {"comics": ["x"]}, "POST /api/v1/checkup/apart": {"kind": "authors", "names": ["A", "a"]}, "POST /api/v1/missing/clear": {"comics": ["x"]}, "POST /api/v1/trash/preview": {"comics": ["x"]}, "POST /api/v1/trash": {"comics": ["x"], "confirm": "x"},
    "POST /api/v1/trash/restore": {"keys": ["x"]}, "POST /api/v1/users": {"name": "New", "password": NEW}, "PATCH /api/v1/users/{user_id}": {},
    "PUT /api/scan": {"hours": 6}, "PUT /api/largest-page": {"megapixels": 150}, "PUT /api/libraries/{library_id}/left-out": {"path": None},
    "PUT /api/stars": {"comics": ["x"], "stars": 4},
    "PUT /api/me/password": {"old": NEW, "password": NEW}, "PUT /api/me/preferences": {"whole_page": True}, "PUT /api/comics/{comic_id}/place": {"page": 0},
    "PUT /api/comics/{comic_id}/finished": {"finished": True}, "POST /api/comics/{comic_id}/reading": {"seconds": 1, "pages": 1},
    "PUT /api/comics/{comic_id}/hidden": {"hidden": True}, "PUT /api/series/hidden": {"library": "main", "key": "good", "hidden": True},
    "PUT /api/comics/{comic_id}/bookmarks/{page}/{panel}": {"note": "Good one"},
    "PUT /api/comics/{comic_id}/highlights/{key}": {"chapter": 0, "panel": 0, "start": 0, "end": 4, "text": "Good", "color": "blue", "note": ""},
    "POST /api/collections/import": {"name": "New", "entries": []},
    "POST /api/collections": {"name": "Another"}, "PUT /api/collections/{collection_id}": {"name": "Mine"},
    "PUT /api/comics/{comic_id}/direction": {"direction": "rtl"},
    "PUT /api/series/direction": {"library": "main", "key": "good", "direction": "rtl"},
    "PUT /api/comics/{comic_id}/pages/{number}/panels": {"mode": "full"}, "PUT /api/libraries/{library_id}/finding": {"running": False},
    "PUT /api/libraries/{library_id}/splitting": {"sure": 80}, "PUT /api/libraries/{library_id}/guided": {"running": False},
    "PUT /api/finder": {"finder": "pair"},
    "PUT /api/comics/{comic_id}/kind": {"kind": "book"}, "PUT /api/magazines": {"comics": [], "magazine": True},
    "PUT /api/comics/{comic_id}/details": {"title": "X"}, "PUT /api/details": {"comics": ["x"], "publisher": "X"},
    "POST /api/uploads": {"library": "main", "name": "a.cbz", "size": 5},
}


def ask(c, name, comic, collection="none", kept="x", look="x"):
    method, path = name.split()
    url = path.format(comic_id=comic, number=0, page=0, panel=0, collection_id=collection, user_id="x", tag_id="x", look_id=look, library_id="x", name="x.js", upload_id="x", import_id="x", session_id="x", provider="google", key="1" * 32, kind="authors", key_id="x", gap=0, filter_id=kept, library="main", document="0" * 32, code="nl", highlight_id="1" * 32, year=2026, match_id="x")
    return c.request(method, url, params={"version": "x", "at": 0, "library": "main", "key": "good", "name": "An Author", "q": "good", "word": "good"}, json=BODY.get(name), content=LIST if path.endswith("collections/read") else None)


def test_the_list_of_addresses_is_complete(client):
    assert {f"{m} {r.path}" for r in client.app.routes for m in r.methods - {"HEAD"}} == set(WHO)


def test_every_address_signed_out(client, store):
    comic = next(iter(rows(store).values()))["id"]
    for name, who in WHO.items():
        assert (ask(client, name, comic).status_code == 401) == (who != OPEN) or name == "POST /api/login", name


def test_every_address_for_a_key_that_may_not_see_the_comic(client, store, library, kid):
    work(store, library)
    comic = rows(store)["Good, Vol. 1"]["id"]
    assert client.put(f"/api/users/{kid.id}", json={"download": True}).status_code < 300
    key, mine = store.add_key(kid.id, "Kobo", None)["key"], store.name_collection(kid.id, "Mine")
    app = TestClient(client.app)
    app.headers.update({"Authorization": f"Bearer {key}", "x-auth-key": hashlib.md5(key.encode()).hexdigest()})
    for name, who in WHO.items():
        answer = ask(app, name, comic, mine)
        if who == KEY:
            assert answer.status_code < 300 or answer.status_code == 404, (name, answer.text)
            if "{comic_id}" in name:
                unknown = ask(app, name, "none", mine)
                assert (answer.status_code, answer.text) == (unknown.status_code, unknown.text) and answer.status_code == 404 and answer.json()["detail"] == "No such comic", name
            assert "Good" not in answer.text and comic not in answer.text, name
        elif who == MANAGE:
            assert answer.status_code == 403 and answer.headers["content-type"] == "application/problem+json", name
        elif who != OPEN:
            assert answer.status_code == 401, name       # a key opens nothing else
    with store.db() as db:
        assert not db.execute("SELECT 1 FROM progress").fetchone()


def test_every_address_for_both_keys_of_an_admin(client, store):
    comic = next(iter(rows(store).values()))["id"]
    for admin in (False, True):
        app, key = TestClient(client.app), store.add_key("admin", "Agent", None, admin=admin)["key"]
        app.headers.update({"Authorization": f"Bearer {key}", "x-auth-user": "admin", "x-auth-key": hashlib.md5(key.encode()).hexdigest()})
        for name, who in WHO.items():
            if who == OPEN or name in ("GET /api/v1/matches", "GET /api/v1/matches/{provider}/{match_id}", "POST /api/v1/comics/{comic_id}/cover"):
                continue        # the last of which ask the internet
            answer = ask(app, name, comic if name.startswith("GET") else "none")
            status = answer.status_code
            if who == MANAGE:
                assert ("This needs an admin key" in answer.text) == (not admin) and status not in (401, 500), (name, admin, status)
            elif who == KEY and not name.split()[1].startswith("/api/v1"):
                assert (status in (401, 403)) == admin, (name, admin, status)       # e-readers take only a user key
            else:
                assert (status in (401, 403)) == (who != KEY), (name, admin, status)


def test_every_address_for_someone_who_may_not_see_the_comic(client, store, library, kid):
    work(store, library)
    comic = rows(store)["Good, Vol. 1"]["id"]
    mine = kid.post("/api/collections", json={"name": "Mine"}).json()["id"]
    kept = store.save_filter(kid.id, name="Kept", library="main", home=False, view={})
    look = store.save_look(kid.id, "Old", {})
    assert ask(client, "PUT /api/tongues/{code}", comic).status_code == 204
    for name, who in WHO.items():
        if who == OPEN or name == "POST /api/logout":
            continue
        answer = ask(kid, name, comic, mine, kept, look)
        if who in (KEY, MANAGE):
            assert answer.status_code == 401, name
        elif who != EVERYONE:
            assert answer.status_code == 403, name
        elif "{comic_id}" in name:
            unknown = ask(kid, name, "none", mine)
            assert (answer.status_code, answer.text) == (unknown.status_code, unknown.text) == (404, '{"detail":"No such comic"}'), name
        elif name.split()[1] in ("/api/author", "/api/author/photo"):
            assert (answer.status_code, answer.text) == (404, '{"detail":"There is no such author"}'), name
        elif name == "PUT /api/series/hidden":
            assert (answer.status_code, answer.text) == (404, '{"detail":"No such series"}')
        else:
            assert answer.status_code < 300, name
        assert "Good" not in answer.text and comic not in answer.text, name
    for table in ("progress", "finishes", "reading", "hidden", "bookmarks", "highlights", "made_contents", "views"):
        with store.db() as db:
            assert not db.execute(f"SELECT 1 FROM {table}").fetchone(), table


def test_fixing_only_what_one_can_see(client, store, library, kid):
    work(store, library)
    hidden, seen = rows(store)["Good, Vol. 1"], rows(store)["Other Vol. 3"]
    client.put(f"/api/users/{kid.id}", json={"fix": True})
    give(client, kid, seen["id"])
    assert kid.get("/api/me").json()["fix"]
    assert kid.put(f"/api/comics/{seen['id']}/direction", json={"direction": "rtl"}).status_code == 204
    for name in ("PUT /api/comics/{comic_id}/direction", "PUT /api/comics/{comic_id}/pages/{number}/panels",
                 "DELETE /api/comics/{comic_id}/pages/{number}/panels", "PUT /api/series/direction", "POST /api/comics/{comic_id}/process"):
        assert ask(kid, name, hidden["id"]).status_code == 404, name
    assert store.comic(hidden["id"])["state"] == "done" and not store.asked(hidden["id"])
    assert rows(store)["Good, Vol. 1"]["direction"] == hidden["direction"]


def test_finding_the_panels_of_one_comic_with_the_right_to_fix(client, store, library, kid):
    work(store, library)
    store.set_finding(False)
    seen = rows(store)["Other Vol. 3"]["id"]
    give(client, kid, seen)
    store.set("worker", {"device": None, "warning": "No models in /data/models"})
    assert ask(kid, "POST /api/comics/{comic_id}/process", seen).status_code == 403
    assert kid.get(f"/api/comics/{seen}").json()["finder_problem"] is None
    client.put(f"/api/users/{kid.id}", json={"fix": True})
    assert ask(kid, "POST /api/comics/{comic_id}/process", seen).status_code == 204
    assert store.claim()["id"] == seen and store.claim() is None        # just this one
    assert kid.get(f"/api/comics/{seen}").json()["finder_problem"] == "the admin can see why"      # not the folders of the server
    assert client.get(f"/api/comics/{seen}").json()["finder_problem"] == "No models in /data/models"
    assert ask(kid, "POST /api/libraries/{library_id}/scan", seen).status_code == 403


def test_only_these_tags(client, store, kid):
    assert titles(kid) == [] and kid.get("/api/home").json() == []
    good, other = (rows(store)[t]["id"] for t in ("Good, Vol. 1", "Other Vol. 3"))
    give(client, kid, good, good, "unknown")
    assert titles(kid) == ["Good, Vol. 1"]
    second = client.post("/api/tags", json={"name": "Teen"}).json()["id"]
    client.put(f"/api/tags/{second}/comics", json={"comics": [good, other], "tagged": True})
    assert titles(kid) == ["Good, Vol. 1"]
    client.put(f"/api/users/{kid.id}", json={"tags": [kid.tag, second]})
    assert titles(kid) == ["Good, Vol. 1", "Other Vol. 3"]
    client.put(f"/api/users/{kid.id}", json={"tags": []})
    assert titles(kid) == []


def test_all_except_these_tags(client, store, kid):
    client.put(f"/api/users/{kid.id}", json={"tag_access": "except"})
    assert len(titles(kid)) == 2
    good = rows(store)["Good, Vol. 1"]["id"]
    give(client, kid, good)
    assert titles(kid) == ["Other Vol. 3"]
    second = client.post("/api/tags", json={"name": "Fine"}).json()["id"]
    client.put(f"/api/tags/{second}/comics", json={"comics": [good], "tagged": True})
    assert titles(kid) == ["Other Vol. 3"]          # another tag does not bring it back
    client.put(f"/api/users/{kid.id}", json={"tag_access": "all"})
    assert len(titles(kid)) == 2


def test_a_deleted_tag_never_shows_more_to_a_child(client, store, kid):
    give(client, kid, *[r["id"] for r in rows(store).values()])
    assert len(titles(kid)) == 2
    assert client.get("/api/tags").json() == [{"id": kid.tag, "name": "Kid", "comics": 2, "users": ["Kid"]}]
    assert client.put(f"/api/tags/{kid.tag}", json={"name": "Child"}).status_code == 204 and len(titles(kid)) == 2
    assert client.delete(f"/api/tags/{kid.tag}").status_code == 204
    assert titles(kid) == [] and client.get("/api/tags").json() == []
    assert client.get(f"/api/users/{kid.id}/comics").json() == []


def test_tag_names(client, kid):
    assert client.post("/api/tags", json={"name": " kid "}).status_code == 409
    assert client.put(f"/api/tags/{kid.tag}", json={"name": "KID"}).status_code == 204
    assert client.put("/api/tags/none", json={"name": "a"}).status_code == client.delete("/api/tags/none").status_code == 404
    assert client.put("/api/tags/none/comics", json={"comics": [], "tagged": True}).status_code == 404


def test_tags_are_for_the_admin_and_survive_a_scan(client, store, library, kid):
    good = rows(store)["Good, Vol. 1"]["id"]
    give(client, kid, good)
    scan(store, library.parent)
    assert {c["title"]: c["tags"] for c in client.get("/api/comics").json()} == {"Good, Vol. 1": [kid.tag], "Other Vol. 3": []}
    assert kid.get("/api/comics").json()[0]["tags"] == [] and kid.get(f"/api/comics/{good}").json()["tags"] == []
    assert kid.get("/api/comics").json()[0]["labels"] == ["Manga"]       # that of Calibre, which decides nothing


def test_the_profile_lists_what_the_user_sees(client, store, kid):
    good = rows(store)["Good, Vol. 1"]["id"]
    give(client, kid, good)
    assert next(u for u in client.get("/api/users").json() if u["id"] == kid.id)["comics"] == 1
    assert client.get(f"/api/users/{kid.id}/comics").json() == [{"id": good, "title": "Good, Vol. 1"}]


def test_series_next_stats_and_home_leave_hidden_volumes_out(client, store, library, kid):
    for n in (1, 2, 3):
        make_comic(library / f"S/Saga Vol. {n} (9)/{n}.cbz", colour=20 + n)
    scan(store, library.parent)
    ids = {r["title"]: r["id"] for r in rows(store).values()}
    one, two, three = (ids[f"Saga Vol. {n}"] for n in (1, 2, 3))
    give(client, kid, one, three)
    assert client.get(f"/api/comics/{one}").json()["next"] == two
    shown = kid.get(f"/api/comics/{one}").json()
    assert shown["next"] == three
    assert [(c["position"], c["series_index"]) for c in kid.get("/api/comics").json()] == [(0, 1), (1, 3)]
    kid.put(f"/api/comics/{one}/finished", json={"finished": True})
    shelves = {s["name"]: [c["id"] for c in s["comics"]] for s in kid.get("/api/home").json()}
    assert shelves["Continue series"] == [three] and two not in str(shelves)
    s = kid.get("/api/stats").json()
    assert (s["comics"], s["series"], s["authors"], s["top_genres"]) == (2, 1, 1, [])


def test_hiding_from_home_is_for_one_user(client, store, library, kid):
    for n in (1, 2):
        make_comic(library / f"S/Saga Vol. {n} (9)/{n}.cbz", colour=20 + n)
    scan(store, library.parent)
    ids = {r["title"]: r["id"] for r in rows(store).values()}
    one, two, good = ids["Saga Vol. 1"], ids["Saga Vol. 2"], ids["Good, Vol. 1"]
    give(client, kid, one, two, good)
    def home(c):
        return {s["name"]: [x["id"] for x in s["comics"]] for s in c.get("/api/home").json()}
    for c in (client, kid):
        c.put(f"/api/comics/{one}/finished", json={"finished": True})
        c.put(f"/api/comics/{good}/place", json={"page": 1})
    key = next(x["series_key"] for x in kid.get("/api/comics").json() if x["id"] == one)
    series = {"library": "main", "key": key}
    assert kid.put(f"/api/comics/{good}/hidden", json={"hidden": True}).status_code == 204
    assert kid.put("/api/series/hidden", json={**series, "hidden": True}).status_code == 204
    assert not {"Continue reading", "Continue series"} & set(home(kid)) and {"Continue reading", "Continue series"} <= set(home(client))
    marks = {x["id"]: (x["hidden"], x["series_hidden"]) for x in kid.get("/api/comics").json()}
    assert (marks[good], marks[one], marks[two]) == ((True, False), (False, True), (False, True))
    # By hand, and by reading on
    kid.put(f"/api/comics/{good}/hidden", json={"hidden": False})
    assert home(kid)["Continue reading"] == [good]
    kid.put(f"/api/comics/{good}/hidden", json={"hidden": True})
    kid.put(f"/api/comics/{good}/place", json={"page": 0})
    kid.put("/api/series/hidden", json={**series, "hidden": False})
    assert home(kid)["Continue reading"] == [good] and home(kid)["Continue series"] == [two]
    # Only what they can see
    give(client, kid, one, two, tagged=False)
    assert kid.put("/api/series/hidden", json={**series, "hidden": True}).status_code == 404
    assert kid.put(f"/api/comics/{one}/hidden", json={"hidden": True}).status_code == 404
    kid.put(f"/api/comics/{good}/hidden", json={"hidden": True})
    client.delete(f"/api/users/{kid.id}")
    with store.db() as db:
        assert db.execute("SELECT count(*) FROM hidden").fetchone()[0] == 0


def test_a_series_that_came_back_stays_when_a_volume_is_marked_unread(client, store, library):
    sign_in(client)
    for n in (1, 2, 3):
        make_comic(library / f"S/Saga Vol. {n} (9)/{n}.cbz", colour=20 + n)
    scan(store, library.parent)
    ids = {r["title"]: r["id"] for r in rows(store).values()}
    one, two = ids["Saga Vol. 1"], ids["Saga Vol. 2"]
    def finished(comic, on):
        assert client.put(f"/api/comics/{comic}/finished", json={"finished": on}).status_code == 204
    def comic(key):
        return next(c for c in client.get("/api/comics").json() if c["id"] == key)
    finished(one, True)
    client.put("/api/series/hidden", json={"library": "main", "key": comic(one)["series_key"], "hidden": True})
    assert comic(one)["series_hidden"]
    with store.db() as db:      # a while ago
        db.execute("UPDATE hidden SET since=since-50")
        db.execute("UPDATE progress SET updated=updated-99")
    finished(two, True)
    assert not comic(one)["series_hidden"]
    finished(two, False)
    assert not comic(one)["series_hidden"]
    # Marking unread is not reading: what is still hidden stays so
    client.put("/api/series/hidden", json={"library": "main", "key": comic(one)["series_key"], "hidden": True})
    finished(one, False)
    assert comic(one)["series_hidden"]
    # When it was first finished is kept while it is read again
    finished(two, True)
    first = store.library({"id": "admin", "tag_access": "all", "all_libraries": 1})
    assert next(r for r in first if r["id"] == two)["first_finished"]


def test_what_was_read_comes_back_with_the_comic(client, store, kid):
    good = rows(store)["Good, Vol. 1"]["id"]
    give(client, kid, good)
    kid.put(f"/api/comics/{good}/place", json={"page": 1})
    kid.post(f"/api/comics/{good}/reading", json={"seconds": 9, "pages": 1})
    key = kid.post("/api/collections", json={"name": "Mine"}).json()["id"]
    kid.put(f"/api/collections/{key}/comics/{good}")
    give(client, kid, good, tagged=False)
    assert kid.get("/api/collections").json()[0]["comics"] == [] and kid.get("/api/stats").json()["days"] == []
    assert kid.put(f"/api/comics/{good}/place", json={"page": 0}).status_code == 404
    kid.put(f"/api/collections/{key}", json={"comics": []})
    give(client, kid, good)
    assert kid.get("/api/collections").json()[0]["comics"] == [good]
    assert kid.get(f"/api/comics/{good}").json()["place"]["page"] == 1 and len(kid.get("/api/stats").json()["days"]) == 1


def test_direction_goes_back_to_the_start_of_the_page_for_everyone(client, store, library, kid):
    comic = work(store, library)["id"]
    give(client, kid, comic)
    for c in (client, kid):
        c.put(f"/api/comics/{comic}/place", json={"page": 1, "panel": 1})
    before = client.get(f"/api/comics/{comic}").json()["direction"]
    client.put(f"/api/comics/{comic}/direction", json={"direction": "ltr" if before == "rtl" else "rtl"})
    assert [c.get(f"/api/comics/{comic}").json()["place"]["panel"] for c in (client, kid)] == [0, 0]


def test_a_new_start_of_the_app_keeps_the_access(client, store, library, kid):
    again = TestClient(create_app(store, library.parent))
    sign_in(again, NEW, "Kid")
    assert again.get("/api/comics").json() == []


def test_each_user_has_their_own_preferences(client, kid):
    assert kid.get("/api/me").json()["whole_page"] is False
    assert kid.put("/api/me/preferences", json={"whole_page": True}).status_code == 204
    assert kid.get("/api/me").json()["whole_page"] is True and client.get("/api/me").json()["whole_page"] is False
    assert kid.put("/api/me/preferences", json={"whole_page": None}).status_code == 422
