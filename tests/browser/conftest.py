"""A browser, and a server with a few comics. Needs npm run build in web/, and playwright install chromium."""
import os
import shutil
import socket
import threading
import time

import pytest
import uvicorn
from helpers import model_files
from screen import ADMIN, Detector, add_comic, answered, expect, novel, sums, sync_api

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


@pytest.fixture
def server(ready, tmp_path, request):
    if not (STATIC / "index.html").is_file():
        pytest.skip("the web app is not built")
    for name in ("mount", "data"):
        shutil.copytree(ready / name, tmp_path / name)      # with the times of the files, so that a scan finds nothing new
    mount = tmp_path / "mount"
    library, more, uploads = mount / "comics", mount, mount / "uploads"
    before = sums(library), sums(more / "manga")
    store = Store(tmp_path / "data")
    listens = socket.socket()       # the server gets it as it is, and closes it: a port that is let go in between can be taken by another program
    if os.name == "posix":      # else Linux keeps the port for a minute from a test that starts another server on it. Windows would let anyone share it
        listens.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listens.bind(("127.0.0.1", 0))
    port = listens.getsockname()[1]
    running = uvicorn.Server(uvicorn.Config(create_app(store, Folders(mount), "secret", match=getattr(request.module, "MATCH", None), people=getattr(request.module, "people", lambda store: None)(store)), port=port, log_level="warning"))
    thread = threading.Thread(target=running.run, args=([listens],))
    thread.start()
    while not running.started:
        assert thread.is_alive()
        time.sleep(.02)
    running.library, running.uploads, running.folders = library, uploads, Folders(mount)
    running.store, running.url = store, f"http://127.0.0.1:{port}"
    yield running
    running.should_exit = True
    thread.join(10)
    assert (sums(library), sums(more / "manga")) == before, "the library changed"


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        yield browser
        browser.close()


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
    assert context.request.post(server.url + "/api/login", data={"name": "admin", "password": "secret"}).ok
    page.goto(server.url)
    expect(page.get_by_role("heading", name="Recently added")).to_be_visible()
    answered(page)
    yield page
    context.close()
    assert not page.problems
