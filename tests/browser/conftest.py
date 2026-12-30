"""A browser, and a server with a few comics. Needs npm run build in web/, and playwright install chromium."""
import os
import shutil
import socket
import sqlite3
import threading
import time
from contextlib import closing

import pytest
import uvicorn
from helpers import model_files
from screen import ADMIN, Detector, add_comic, answered, expect, let_in, novel, sums, sync_api

from panelglide import worker
from panelglide.libraries import Folders
from panelglide.scan import scan
from panelglide.store import Store
from panelglide.web import STATIC, create_app

if sync_api is None:
    collect_ignore_glob = ["test_*.py"]


@pytest.fixture
def books(server):
    novel(server.uploads / "novel.epub")
    scan(server.store, server.folders, "uploads")
    server.key = next(r["id"] for r in server.store.library(ADMIN) if r["title"] == "A novel")
    return server


@pytest.fixture(scope="session")
def ready(tmp_path_factory):
    """The mount and the data of a server with a few comics, whose panels were found. Made once, as it takes longer than most tests, and copied for each."""
    root = tmp_path_factory.mktemp("ready")
    mount = root / "mount"      # each folder in it is a library
    library = mount / "comics"
    add_comic(library, "West 1", series="West", number=1)
    add_comic(library, "West 2", series="West", number=2)
    add_comic(library, "East 1", series="East", number=1, tag="Manga")
    add_comic(library, "Plain")
    add_comic(library, "Waiting")
    add_comic(mount / "manga", "Far 1", series="Far", number=1, tag="Manga")       # a folder that can be added
    (mount / "uploads").mkdir()
    store = Store(root / "data")
    model_files(store)
    store.set("finder", "pair")
    with store.db() as db:
        db.execute("UPDATE libraries SET folder='comics', removed=0 WHERE id='main'")
        db.execute("INSERT INTO libraries (id, name, folder) VALUES ('uploads', 'Uploads', 'uploads')")
    scan(store, mount)
    store.set_finding(True)
    with store.db() as db:
        # One after the other: the clock of Windows is too coarse for that, and titles of one moment are sorted by name
        db.execute("UPDATE comics SET added=(SELECT min(added) FROM comics)+rowid*.01")
        db.execute("UPDATE comics SET state='failed' WHERE title='Waiting'")
    while comic := store.claim():
        worker.process(store, mount, comic, Detector())
    with store.db() as db:
        db.execute("UPDATE comics SET state='queued' WHERE title='Waiting'")
    return root


class Watched:
    """The app, and whether it was asked to change something."""

    def __init__(self, app):
        self.app, self.state, self.changed = app, app.state, False

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] not in ("GET", "HEAD"):
            self.changed = True
        await self.app(scope, receive, send)


def state(root):
    """All that a server keeps: what is in its database, and its other files with their times. Not when and from where somebody was there, nor the cache."""
    with closing(sqlite3.connect(root / "data" / "panelglide.db")) as db:
        tables = [name for name, in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name") if name != "places"]
        rows = {name: db.execute(f'SELECT {"token" if name == "sessions" else "*"} FROM "{name}" ORDER BY 1').fetchall() for name in tables}
    files = {p.as_posix(): (p.stat().st_size, p.stat().st_mtime_ns) for p in root.rglob("*")
             if p.is_file() and not p.name.startswith("panelglide.db") and "cache" not in p.relative_to(root).parts}
    return rows, files


def start(ready, root, match, people):
    for name in ("mount", "data"):
        shutil.copytree(ready / name, root / name)      # with the times of the files, so that a scan finds nothing new
    mount = root / "mount"
    store = Store(root / "data")
    listens = socket.socket()       # the server gets it as it is, and closes it: a port that is let go in between can be taken by another program
    if os.name == "posix":      # else Linux keeps the port for a minute from a test that starts another server on it. Windows would let anyone share it
        listens.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listens.bind(("127.0.0.1", 0))
    port = listens.getsockname()[1]
    app = Watched(create_app(store, Folders(mount), "secret", match=match, people=people and people(store)))
    running = uvicorn.Server(uvicorn.Config(app, port=port, log_level="warning"))
    running.state = lambda: state(root)
    running.before = running.state()
    thread = threading.Thread(target=running.run, args=([listens],))
    thread.start()
    while not running.started:
        assert thread.is_alive()
        time.sleep(.02)
    running.library, running.uploads, running.folders = mount / "comics", mount / "uploads", Folders(mount)
    running.store, running.url = store, f"http://127.0.0.1:{port}"
    running.app, running.thread, running.root, running.made_for, running.cookies = app, thread, root, (match, people), None
    return running


class Servers:
    """Those of a process: `spare` is the one of the test before, if that left all as it was. The others end while the next test runs."""

    def __init__(self, ready):
        self.ready, self.spare, self.ending = ready, None, []

    def take(self, made_for, own, folder):
        kept, self.spare = self.spare, None
        if kept and not own and kept.made_for == made_for and not kept.app.changed:
            return kept
        if kept:
            self.end(kept, "a test that shared its server")
        return start(self.ready, own or folder(), *made_for)

    def end(self, running, test):
        running.should_exit = True
        self.ending.append((running, test))

    def settle(self, but=0):
        """Waits for those that end, but not for the last ones."""
        while len(self.ending) > but:
            running, test = self.ending.pop(0)
            running.thread.join(10)
            for name in ("comics", "manga"):
                assert sums(running.root / "mount" / name) == sums(self.ready / "mount" / name), f"{test} changed the library"


@pytest.fixture(scope="session")
def servers(ready):
    servers = Servers(ready)
    yield servers
    if servers.spare:
        servers.end(servers.spare, "a test that shared its server")
    servers.settle()


@pytest.fixture
def server(servers, tmp_path_factory, request):
    """A server of its own for each test that changes something. Those that only look share one, as a new one takes longer than most of them.

    No test says which it is: that shows when it is done."""
    if not (STATIC / "index.html").is_file():
        pytest.skip("the web app is not built")
    made_for = getattr(request.module, "MATCH", None), getattr(request.module, "people", None)
    own = request.getfixturevalue("tmp_path") if "tmp_path" in request.fixturenames else None       # the test looks in there
    if not own and "monkeypatch" in request.fixturenames:        # which may change how a server is made, or what it does
        own = tmp_path_factory.mktemp("server")
    running = servers.take(made_for, own, lambda: tmp_path_factory.mktemp("server"))
    yield running
    same = False
    try:
        same = not (own or running.should_exit or running.app.changed) and running.state() == running.before
    finally:        # else its thread would keep this process from ending
        if same:
            servers.spare = running
        else:
            servers.end(running, request.node.nodeid)
    servers.settle(but=1)


@pytest.fixture(scope="session")
def chromium():
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        yield browser
        browser.close()


@pytest.fixture
def browser(chromium):
    """One for all tests, as starting it takes half a second. Each has contexts of its own, and one that failed may have left some open."""
    yield chromium
    for context in chromium.contexts:
        context.close()


@pytest.fixture
def page(browser, server):
    context = browser.new_context(viewport={"width": 1440, "height": 860}, reduced_motion="reduce")
    page = context.new_page()
    page.problems, page.asked = [], []
    page.on("console", lambda m: m.type == "error" and "401" not in m.text and page.problems.append(m.text))
    page.on("pageerror", lambda e: page.problems.append(str(e)))
    page.on("request", lambda r: r.url.startswith((server.url, "blob:")) or page.problems.append(r.url))
    page.on("request", lambda r: r.resource_type == "fetch" and page.asked.append(r))
    for done in ("requestfinished", "requestfailed"):
        page.on(done, lambda r: r in page.asked and page.asked.remove(r))
    # Without the form, which has tests of its own: that saves a second look at the app in each test
    let_in(context, server)
    page.goto(server.url)
    expect(page.get_by_role("heading", name="Recently added")).to_be_visible()
    answered(page)
    yield page
    context.close()
    assert not page.problems
