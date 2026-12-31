"""Rights that end while something goes on, and signing in while others try to."""
import asyncio
import hashlib
import io
import threading
import time
import zipfile

import pytest
import uvicorn
from fastapi import HTTPException
from fastapi.testclient import TestClient
from helpers import comic, give, person, rows, send, sign_in, stored_rar
from PIL import Image

from panelglide import audit, carry, exchange, fetch, guard, manage, patience, store as stored
from panelglide.guard import Measured
from panelglide.koreader import comic_of
from panelglide.match import _result
from panelglide.people import People
from panelglide.routes import files, labels, matching

GOOD = "Good, Vol. 1"


def png(colour="red"):
    out = io.BytesIO()
    Image.new("RGB", (60, 90), colour).save(out, "PNG")
    return out.getvalue()


def after(monkeypatch, module, then):
    """`then` happens just after what was sent has arrived."""
    async def received(*args, real=module.received):
        data = await real(*args)
        then()
        return data
    monkeypatch.setattr(module, "received", received)


def ending(store, table):
    def end():
        with store.db() as db:
            db.execute(f"DELETE FROM {table}")
    return end


def test_signed_out_while_a_reading_list_arrives(client, store, monkeypatch):
    sign_in(client)
    after(monkeypatch, labels, ending(store, "sessions"))
    assert client.post("/api/collections/read", content=b"<ReadingList/>").status_code == 401


def test_signed_out_while_a_piece_arrives(uploads_client, store, monkeypatch):
    c = uploads_client
    key = c.post("/api/uploads", json={"library": "uploads", "name": "x.cbz", "size": 5}).json()["id"]
    after(monkeypatch, files, ending(store, "sessions"))
    assert c.put(f"/api/uploads/{key}", params={"at": 0}, content=b"12345").status_code == 401
    sign_in(c)
    assert c.put(f"/api/uploads/{key}/files/cover.jpg", content=png()).status_code == 401


def test_signed_out_while_panels_arrive(client, store, monkeypatch):
    sign_in(client)
    real = exchange.Exchange.receive

    async def receive(self, stream):
        key = await real(self, stream)
        ending(store, "sessions")()
        return key
    monkeypatch.setattr(exchange.Exchange, "receive", receive)
    assert client.post("/api/panels/files", content=b"{}").status_code == 401
    assert not list((store.data / "imports").glob("*"))


def test_a_key_that_ends_while_a_cover_arrives(client, store, monkeypatch):
    key, one = store.add_key("admin", "Agent", None, admin=True)["key"], rows(store)[GOOD]["id"]
    c = TestClient(client.app, headers={"Authorization": f"Bearer {key}"})
    assert c.put(f"/api/v1/comics/{one}/cover", content=png()).status_code == 204
    before = store.comic(one)["own_cover"]

    def picture(address):
        ending(store, "keys")()
        return png("blue")
    with monkeypatch.context() as m:
        m.setattr(fetch, "picture", picture)
        assert c.post(f"/api/v1/comics/{one}/cover", json={"url": "https://pictures.test/a.png"}).status_code == 401
    c.headers["Authorization"] = f"Bearer {store.add_key('admin', 'Agent', None, admin=True)['key']}"
    after(monkeypatch, manage, ending(store, "keys"))
    assert c.put(f"/api/v1/comics/{one}/cover", content=png("green")).status_code == 401
    assert store.comic(one)["own_cover"] == before


def test_an_editor_who_stops_being_one_while_an_author_is_looked_up(client, store, monkeypatch):
    sign_in(client)
    ann = person(client, edit=True, upload=False)
    app_people = next(cell.cell_contents for r in client.app.routes if getattr(r, "path", "") == "/api/author" and "PUT" in r.methods
                      for cell in r.endpoint.__closure__ if hasattr(cell.cell_contents, "set_photo"))

    def again(*_):
        assert client.put(f"/api/users/{ann.id}", json={"edit": False}).status_code == 204
        return {"provider": "wikipedia", "link": "", "text": "Found"}
    monkeypatch.setattr(app_people, "_again", again)
    body = {"text": "Found", "years": "", "words": {"provider": "wikipedia", "id": "7"}, "photo": "keep"}
    assert ann.put("/api/author", params={"name": "An Author"}, json=body).status_code == 403
    assert app_people.one("An Author")["text"] == ""


class Asked:
    """A provider whose results have to be asked for in full."""
    def __init__(self):
        self.then, self.asked = lambda: None, 0

    def list(self, store):
        return [{"id": "google", "name": "google", "ready": True, "needs": [], "on": True}]

    def one(self, store, provider, key):
        self.asked += 1
        self.then()
        return _result("google", key, title="x", publisher="Whole", cover="https://pictures.test/a.png")


@pytest.fixture
def suggested(client, store):
    """Both titles have a suggestion."""
    sign_in(client)
    lookup = client.app.state.lookup
    lookup.providers = client.asked = Asked()

    def suggest(state="sure"):
        found = _result("google", "1", title="x", publisher="Tor", cover="https://pictures.test/a.png", full=False)
        with store.db() as db:
            for key in [r["id"] for r in rows(store).values()]:
                db.execute("INSERT OR REPLACE INTO lookups (comic_id, state, wanted, results, tries, at) VALUES (?,?,?,?,0,0)",
                           (key, state, '["publisher","cover"]', stored.json.dumps([found])))
    client.suggest = suggest
    suggest()
    return client


def test_an_editor_who_stops_being_one_while_a_provider_answers(suggested, store):
    ann = person(suggested, edit=True)
    suggested.asked.then = lambda: suggested.put(f"/api/users/{ann.id}", json={"edit": False})
    assert ann.post("/api/lookup/accept", json={"sure": True}).status_code == 403
    assert {r["publisher"] for r in rows(store).values()} == {""}


def test_no_more_covers_once_the_right_is_gone(suggested, store, monkeypatch):
    ann = person(suggested, edit=True)
    came = []

    def picture(address):
        came.append(address)
        if len(came) == 2:
            suggested.put(f"/api/users/{ann.id}", json={"edit": False})
        return png()
    monkeypatch.setattr(matching.fetch, "picture", picture)
    assert len(ann.post("/api/lookup/accept", json={"sure": True}).json()["no_cover"]) == 1
    assert sum(bool(r["own_cover"]) for r in rows(store).values()) == 1


def test_accepting_asks_for_only_some_in_full(suggested, monkeypatch):
    monkeypatch.setattr("panelglide.lookup.MOST_ASKED", 1)
    monkeypatch.setattr(matching.fetch, "picture", lambda address: png())
    ids = [t["id"] for t in suggested.get("/api/lookup/suggestions").json()["titles"]]
    both = {"titles": [{"id": i, "result": 0, "fields": ["publisher"]} for i in ids]}
    assert suggested.post("/api/lookup/accept", json=both).status_code == 429 and suggested.asked.asked == 0
    assert suggested.post("/api/lookup/accept", json={"sure": True}).status_code == 200
    assert suggested.asked.asked == 1 and len(suggested.get("/api/lookup/suggestions").json()["titles"]) == 1       # the other stays


def test_a_look_up_of_titles_one_does_not_see_is_not_told(suggested, store, kid):
    lookup = suggested.app.state.lookup
    suggested.put(f"/api/users/{kid.id}", json={"edit": True})
    one = rows(store)[GOOD]["id"]
    go = threading.Event()
    lookup._thread = threading.Thread(target=go.wait, args=(20,))
    lookup._thread.start()
    lookup._problem = "Google Books allows no more"
    try:
        suggested.suggest("waiting")
        assert suggested.get("/api/lookup").json()["running"]
        told = kid.get("/api/lookup").json()
        assert not told["running"] and not told["problem"] and told["until"] is None
        give(suggested, kid, one)
        assert kid.get("/api/lookup").json()["running"] and kid.get("/api/lookup").json()["problem"]
    finally:
        go.set()


# --- what a name or an age tells ---

def test_a_name_in_a_copy_with_details_and_an_age_tell_of_no_hidden_title(uploads_client, store, library):
    admin = uploads_client
    send(admin, "Night.cbz", comic(5))
    ann = person(admin, age_limit=13, unrated=True, download=True)
    admin.put("/api/ages", json={"comics": [c["id"] for c in admin.get("/api/comics").json()], "age": 18})
    key = send(ann, "Night.cbz", comic(6)).json()["id"]
    me = next(u for u in store.users() if u["id"] == ann.id)
    known = lambda name: comic_of(store, me, hashlib.md5(name.encode()).hexdigest())
    assert known("Night.cbz")["id"] == key and known("Night (2).cbz") is None
    admin.put("/api/ages", json={"comics": [key], "age": 13})
    [seen] = ann.get("/api/comics").json()
    assert seen["rated"] is False and seen["age"] is None
    assert next(c for c in admin.get("/api/comics").json() if c["id"] == key)["rated"] is True


def test_a_rar_with_details_has_the_name_its_reader_knows(tmp_path):
    path = tmp_path / "Night (2).cbr"
    stored_rar(path, {"0.jpg": b"x"})
    now = {k: "" for k in ("title", "series", "publisher", "description", "language", "isbn")} | {
        k: [] for k in ("authors", "roles", "genres", "labels", "characters", "teams", "arcs")} | {"series_index": None, "year": None, "stars": None}
    _, _, pieces = carry.copy(path, now, name="Night.cbr")
    assert "Night.cbr" in zipfile.ZipFile(io.BytesIO(b"".join(pieces))).namelist()


def test_an_uploader_cannot_vouch_for_an_author(uploads_client, store):
    admin = uploads_client
    ann = person(admin, all_libraries=False, libraries=["uploads"])
    assert send(ann, "Someone.cbz", comic(8)).status_code == 200
    with store.db() as db:
        db.execute("INSERT INTO comic_authors (comic_id, name, position) SELECT id, 'Famous', 0 FROM comics WHERE library='uploads'")
    people = People(store)
    me = next(u for u in store.users() if u["id"] == ann.id)
    assert people.seen(me, "Famous") and not people.sure(me, "Famous")
    assert people.sure(next(u for u in store.users() if u["id"] == "admin"), "Famous")


# --- the activity log ---

def test_one_user_cannot_push_out_what_others_did(store, monkeypatch):
    monkeypatch.setattr(audit, "MOST", 20)
    monkeypatch.setattr(audit, "MOST_FAILED", 20)
    audit.record(store, "trash", who="admin", about="Good")
    audit.record(store, audit.FAILED, about="admin", place="192.0.2.1")
    for n in range(40):
        audit.record(store, "details", who="ann", about=str(n))
        audit.record(store, audit.FAILED, about="ann", place="192.0.2.2")
    kept = audit.entries(store)
    assert [e["about"] for e in kept if e["action"] == "trash"] == ["Good"]
    assert [e["about"] for e in kept if e["action"] == "details"] == [str(n) for n in range(39, 20, -1)]      # all that there is room for
    assert sum(e["action"] == audit.FAILED and e["place"] == "192.0.2.1" for e in kept) == 1


# --- signing in ---

def test_one_place_that_guesses_does_not_lock_out_the_others(client, monkeypatch):
    monkeypatch.setattr(guard, "FOR_NAME", 4)
    monkeypatch.setattr(guard, "FOR_NAME_AT_ALL", 8)
    at = lambda n: TestClient(client.app, client=(f"203.0.113.{n}", 1))
    guesser = at(1)
    assert [sign_in(guesser, "wrong") for _ in range(6)] == [401] * 4 + [429] * 2
    new = at(2)
    assert [sign_in(new, "wrong"), sign_in(new)] == [401, 200]
    assert [sign_in(at(n), "wrong") for n in range(3, 8)] == [401] * 3 + [429] * 2      # but not without end


def test_passwords_that_wait_do_not_hold_up_all_the_others(client, monkeypatch):
    monkeypatch.setattr(guard, "FROM_ONE", 2)
    there, go, answers = threading.Semaphore(0), threading.Event(), []

    def matches(password, stored):
        there.release()
        go.wait(20)
        return False
    monkeypatch.setattr(guard, "matches", matches)
    ask = lambda: answers.append(sign_in(TestClient(client.app), "wrong"))
    threads = [threading.Thread(target=ask) for _ in range(3)]
    for t in threads:
        t.start()
    assert there.acquire(timeout=10)
    end = time.monotonic() + 10
    while not answers:
        assert time.monotonic() < end
        time.sleep(.01)
    assert answers == [429]
    assert client.get("/api/health").status_code == 200
    go.set()
    for t in threads:
        t.join(20)
    assert answers == [429, 401, 401]


def test_guesses_at_the_same_time_are_all_counted(client):
    answers = []
    threads = [threading.Thread(target=lambda: answers.append(sign_in(TestClient(client.app), "wrong"))) for _ in range(9)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    assert answers.count(401) == guard.ATTEMPTS and answers.count(429) == 4


# --- connections ---

@pytest.fixture
def serving(monkeypatch):
    """A server as the app starts it. Gives what one that connects gets."""
    monkeypatch.setattr(patience, "HEADERS", .5)

    async def app(scope, receive, send):
        await asyncio.sleep(.8 if scope["path"] == "/slow" else 0)
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-length", b"2")]})
        await send({"type": "http.response.body", "body": b"ok"})

    def serve(talk):
        async def run():
            server = uvicorn.Server(uvicorn.Config(app, port=0, http=patience.Patient, lifespan="off", log_config=None, limit_concurrency=patience.MOST))
            task = asyncio.create_task(server.serve())
            while not server.started:
                await asyncio.sleep(.01)
            port = server.servers[0].sockets[0].getsockname()[1]
            try:
                return await asyncio.wait_for(talk(*await asyncio.open_connection("127.0.0.1", port)), 10)
            finally:
                server.should_exit = True
                await task
        return asyncio.run(run())
    return serve


@pytest.mark.parametrize("said", [b"", b"GET / HT", b"GET / HTTP/1.1\r\nHost: x\r\n"])
def test_a_request_that_never_ends_is_hung_up_on(serving, said):
    async def talk(reader, writer):
        writer.write(said)
        return await reader.read()
    assert serving(talk) == b""


def test_a_second_request_that_never_ends_too(serving):
    async def talk(reader, writer):
        writer.write(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
        first = await reader.readuntil(b"ok")
        writer.write(b"GET / HT")
        return first, await reader.read()
    first, then = serving(talk)
    assert first.startswith(b"HTTP/1.1 200") and then == b""


def test_a_slow_answer_is_waited_for(serving):
    async def talk(reader, writer):
        writer.write(b"GET /slow HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
        return await reader.read()
    assert serving(talk).endswith(b"ok")


def test_a_body_that_never_comes_is_given_up_on(monkeypatch):
    monkeypatch.setattr(guard, "PATIENCE", .3)
    heard = []

    async def app(scope, receive, send):
        heard.append(await receive())
        await receive()

    async def receive():
        if not heard:
            return {"type": "http.request", "body": b"x", "more_body": True}
        await asyncio.sleep(20)

    async def gone():
        await asyncio.sleep(.6)
        return {"type": "http.disconnect"}
    scope = {"type": "http", "path": "/api/login", "headers": [(b"content-length", b"9")]}
    with pytest.raises(HTTPException) as e:
        asyncio.run(Measured(app, lambda request: None)(scope, receive, None))
    assert e.value.status_code == 408

    async def whole(scope, receive, send):
        await receive()
        heard.append(await receive())       # that they are gone may take longer
    slow = {**scope, "path": "/api/comics/x/file"}

    async def file(scope, receive, send):       # it takes long to make, and sends nothing until then
        await asyncio.sleep(.5)
        heard.append(await receive())
    asyncio.run(Measured(file, lambda request: None)({**slow, "headers": []}, gone, None))
    assert heard.pop() == {"type": "http.disconnect"}
    parts = iter([{"type": "http.request", "body": b"", "more_body": False}])

    async def then():
        return next(parts, None) or await gone()
    asyncio.run(Measured(whole, lambda request: None)(scope, then, None))
    assert heard[-1] == {"type": "http.disconnect"}
