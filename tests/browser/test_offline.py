"""Comics kept on the device, and the app without its server."""
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import uvicorn
from screen import NEW, expect, keep, listening, make_kid, row, sign_in, sign_out, soon, wait_until

from panelglide.pages import PageCache

pytestmark = pytest.mark.browser


def names(page):
    return page.evaluate("""async () => { const all = []; for (const n of ['kept']) for (const r of await (await caches.open(n)).keys()) all.push(new URL(r.url).pathname); return all; }""")


def test_read_without_a_connection_and_send_it_later(page, server):
    comic = keep(page, server)
    expect(page.locator(".keep")).to_contain_text("Kept, ")
    assert soon(lambda: {f"/kept/{comic}/{w}" for w in ("comic", "cover", "pages/0", "pages/1", "pages/2")} <= set(names(page)))

    page.context.set_offline(True)
    page.goto("about:blank")
    page.goto(f"{server.url}/")
    expect(page.get_by_role("heading", name="No connection")).to_be_visible(timeout=15_000)
    page.get_by_role("link", name="Read West 1").click()
    expect(page.get_by_role("status").filter(has_text="Page 1 of 3, panel 1 of 4")).to_be_attached()
    picture = page.get_by_alt_text("Page 1")
    wait_until(lambda: picture.evaluate("(i) => i.complete && i.naturalWidth > 0"))
    for _ in range(5):
        page.keyboard.press("ArrowRight")
    expect(page.get_by_role("status").filter(has_text="Page 2 of 3, panel 2 of 4")).to_be_attached()
    page.keyboard.press("b")
    page.get_by_label("Note", exact=True).fill("On the train")
    page.get_by_role("button", name="Save note").click()
    page.wait_for_timeout(1500)
    expect(page.get_by_text("Place not saved yet")).to_have_count(0)
    assert row(server, "West 1")["page"] is None

    # Closed and opened again, still without a connection
    page.goto("about:blank")
    page.goto(f"{server.url}/#/read/{comic}")
    expect(page.get_by_role("status").filter(has_text="Page 2 of 3, panel 2 of 4")).to_be_attached(timeout=15_000)
    expect(page.get_by_role("button", name="Bookmark", exact=True)).to_have_attribute("aria-pressed", "true")

    page.context.set_offline(False)
    page.goto("about:blank")
    page.goto(f"{server.url}/")
    expect(page.get_by_role("heading", name="Recently added")).to_be_visible()
    wait_until(lambda: (row(server, "West 1")["page"], row(server, "West 1")["panel"]) == (1, 1))
    wait_until(lambda: [m["note"] for m in server.store.bookmarks("admin")] == ["On the train"])
    with server.store.db() as db:
        wait_until(lambda: db.execute("SELECT total(seconds) FROM reading").fetchone()[0] >= 1)
    wait_until(lambda: page.evaluate("localStorage.getItem('panelglide-queue/admin')") is None)
    page.problems.clear()       # requests that failed without a connection


def test_the_app_returns_by_itself(page, server):
    page.clock.install()
    keep(page, server)
    page.context.set_offline(True)
    page.get_by_role("link", name="PanelGlide, home").click()
    expect(page.get_by_role("heading", name="No connection")).to_be_visible(timeout=15_000)
    page.context.set_offline(False)

    def back():
        page.clock.fast_forward(15_000)     # to the next time that it asks. The one before can have been too early
        page.wait_for_timeout(300)
        return page.get_by_role("heading", name="Recently added").is_visible()
    assert any(back() for _ in range(4))
    page.problems.clear()


def test_removing_and_the_list_in_settings(page, server):
    comic = keep(page, server)
    page.goto(f"{server.url}/#/settings/reading")
    expect(page.get_by_text("1 comic, ")).to_be_visible()
    page.get_by_role("button", name="Remove West 1 from this device").click()
    expect(page.get_by_text("Nothing is kept yet")).to_be_visible()
    wait_until(lambda: not names(page))
    page.goto(f"{server.url}/#/comic/{comic}")
    expect(page.get_by_role("button", name="Keep on this device")).to_be_visible()


def test_signing_out_removes_them(page, server):
    keep(page, server)
    page.evaluate("""() => localStorage.setItem("panelglide", JSON.stringify({...JSON.parse(localStorage.getItem("panelglide")),
        filters: [{kind: "author", value: "Someone"}], shifted: {comic: [3]}}))""")
    page.goto("about:blank")
    page.goto(f"{server.url}/#/settings/account")
    page.get_by_role("button", name="Sign out").click()
    expect(page.get_by_role("dialog", name="Sign in")).to_be_visible()
    wait_until(lambda: not names(page))
    assert soon(lambda: page.evaluate("localStorage.getItem('panelglide-kept')") is None)
    kept = page.evaluate("JSON.parse(localStorage.getItem('panelglide'))")
    assert kept["filters"] == [] and kept["shifted"] == {}


def test_a_comic_hidden_from_a_user_leaves_the_device(page, server):
    kid = make_kid(server, "West 1")
    sign_out(page, server)
    sign_in(page, NEW, "Kid")
    expect(page.get_by_role("heading", name="Recently added")).to_be_visible()
    keep(page, server)
    with server.store.db() as db:
        db.execute("DELETE FROM user_tags WHERE user_id=?", (kid,))
    page.goto(f"{server.url}/#/settings/reading")
    page.reload()
    expect(page.get_by_text("Nothing is kept yet")).to_be_visible()
    wait_until(lambda: not names(page))
    page.problems.clear()       # the browser logs that it is gone


def test_a_replaced_file_is_kept_anew(page, server):
    comic = keep(page, server)
    before = page.evaluate("JSON.parse(localStorage.getItem('panelglide-kept')).comics[0].cover_version")
    with server.store.db() as db:
        db.execute("UPDATE comics SET cover_page=1 WHERE id=?", (comic,))
    page.reload()
    wait_until(lambda: page.evaluate("JSON.parse(localStorage.getItem('panelglide-kept')).comics[0].cover_version") != before)
    expect(page.get_by_role("button", name="Remove from this device")).to_be_visible(timeout=20_000)


def test_one_that_became_a_magazine_is_kept_wider(page, server):
    """It is as wide as the screen now, and not as its panels were."""
    comic = keep(page, server)
    asked = []
    page.on("request", lambda r: asked.append(r.url) if f"{comic}/pages/0" in r.url else None)
    server.store.say_magazine([comic], True)
    page.reload()
    wait_until(lambda: page.evaluate("JSON.parse(localStorage.getItem('panelglide-kept')).comics[0].magazine"))
    expect(page.get_by_role("button", name="Remove from this device")).to_be_visible(timeout=20_000)
    assert asked


def test_the_server_is_stopped(page, server):
    comic = keep(page, server)
    wait_until(lambda: page.evaluate("navigator.serviceWorker.controller !== null"))
    page.goto("about:blank")
    server.should_exit = True
    time.sleep(1)
    page.goto(f"{server.url}/#/read/{comic}")
    expect(page.get_by_role("status").filter(has_text="Page 1 of 3, panel 1 of 4")).to_be_attached(timeout=20_000)
    page.problems.clear()


class NotFound(BaseHTTPRequestHandler):
    """As a reverse proxy, such as Traefik, answers while the container is stopped."""
    def do_GET(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.send_response(404)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"404 page not found")

    do_PUT = do_POST = do_DELETE = do_GET

    def log_message(self, *_):
        pass


def test_a_proxy_that_says_not_found_while_the_server_is_stopped_loses_nothing(page, server):
    comic = keep(page, server)
    wait_until(lambda: page.evaluate("navigator.serviceWorker.controller !== null"))
    page.goto(f"{server.url}/#/read/{comic}")
    here = page.get_by_role("status")
    expect(here.filter(has_text="Page 1 of 3, panel 1 of 4")).to_be_attached()
    listening(page)
    port = server.config.port
    server.should_exit = True
    wait_until(lambda: not any(s.is_serving() for s in server.servers))
    time.sleep(1)
    proxy = ThreadingHTTPServer(("127.0.0.1", port), NotFound)
    threading.Thread(target=proxy.serve_forever, daemon=True).start()
    try:
        with page.expect_response(lambda r: r.url.endswith("/place") and r.status == 404):      # in the open reader
            page.keyboard.press("ArrowRight")
        page.wait_for_timeout(1000)
        assert f"/kept/{comic}/pages/0" in names(page)
        assert "place/" in (page.evaluate("localStorage.getItem('panelglide-queue/admin')") or "")
        page.goto("about:blank")                                                                # and opened again
        page.goto(f"{server.url}/#/read/{comic}")
        expect(here.filter(has_text="Page 1 of 3, panel 2 of 4")).to_be_attached(timeout=15_000)
        assert f"/kept/{comic}/pages/0" in names(page)
    finally:
        proxy.shutdown()
        proxy.server_close()
    again = uvicorn.Server(uvicorn.Config(server.config.app, port=port, log_level="warning"))
    thread = threading.Thread(target=again.run)
    thread.start()
    try:
        wait_until(lambda: again.started)
        page.goto("about:blank")
        page.goto(f"{server.url}/")
        expect(page.get_by_role("heading", name="Recently added")).to_be_visible(timeout=20_000)
        wait_until(lambda: (row(server, "West 1")["page"], row(server, "West 1")["panel"]) == (0, 1))
        wait_until(lambda: page.evaluate("localStorage.getItem('panelglide-queue/admin')") is None)
        page.goto("about:blank")
    finally:
        again.should_exit = True
        thread.join(10)
    page.problems.clear()       # the browser logs each 404


def test_keep_again_after_removing_the_last_one(page, server):
    comic = keep(page, server)
    page.get_by_role("button", name="Remove from this device").click()
    expect(page.get_by_role("button", name="Keep on this device")).to_be_visible()
    wait_until(lambda: not names(page))
    page.get_by_role("button", name="Keep on this device").click()
    expect(page.get_by_role("button", name="Remove from this device")).to_be_visible(timeout=20_000)
    page.context.set_offline(True)
    page.goto("about:blank")
    page.goto(f"{server.url}/#/read/{comic}")
    expect(page.get_by_role("status").filter(has_text="Page 1 of 3, panel 1 of 4")).to_be_attached(timeout=15_000)
    page.problems.clear()


VERSIONS = """async () => { const c = await caches.open('kept'), all = [];
    for (const r of await c.keys()) { const u = (await c.match(r)).url; if (u) all.push(new URL(u).searchParams.get('v')); } return all; }"""


def test_a_slow_server_does_not_mix_old_pages_into_an_update(page, server, monkeypatch):
    comic = keep(page, server)
    wait_until(lambda: page.evaluate("navigator.serviceWorker.controller !== null"))
    get = PageCache.get
    monkeypatch.setattr(PageCache, "get", lambda *a: (time.sleep(4.5), get(*a))[1])
    with server.store.db() as db:
        db.execute("UPDATE comics SET cover_page=1 WHERE id=?", (comic,))
    old = page.evaluate(VERSIONS)
    page.reload()
    expect(page.get_by_text("0 of 4 pictures").or_(page.get_by_text("1 of 4 pictures"))).to_be_visible(timeout=10_000)
    assert page.evaluate(VERSIONS).count(old[0]) == 4        # the old copy is whole until the new one is
    expect(page.get_by_role("button", name="Remove from this device")).to_be_visible(timeout=20_000)
    new = page.evaluate(VERSIONS)
    assert len(new) == 4 and len(set(new)) == 1 and new[0] != old[0]


def test_cancelling_an_update_leaves_the_old_copy(page, server, monkeypatch):
    comic = keep(page, server)
    before = sorted(names(page))
    get = PageCache.get
    monkeypatch.setattr(PageCache, "get", lambda *a: (time.sleep(2), get(*a))[1])
    with server.store.db() as db:
        db.execute("UPDATE comics SET cover_page=1 WHERE id=?", (comic,))
    page.reload()
    page.get_by_role("button", name="Cancel").click(timeout=10_000)
    expect(page.get_by_role("button", name="Remove from this device")).to_be_visible()
    wait_until(lambda: sorted(names(page)) == before)
    assert soon(lambda: len(set(page.evaluate(VERSIONS))) == 1)


def test_two_tabs_send_once(page, server):
    comic = keep(page, server)
    other = page.context.new_page()
    other.goto(f"{server.url}/#/settings/reading")
    expect(other.get_by_text("1 comic, ")).to_be_visible()
    with server.store.db() as db:
        db.execute("DELETE FROM reading")
    day = time.strftime("%Y-%m-%d")
    jobs = {f"reading/{comic}/{day}": {"kind": "reading", "comic": comic, "day": day, "seconds": 1800, "pages": 9}}
    page.evaluate("(j) => localStorage.setItem('panelglide-queue', JSON.stringify(j))", jobs)
    for tab in (page, other):
        tab.evaluate("setTimeout(() => location.reload())")
    def seconds():
        with server.store.db() as db:
            return db.execute("SELECT total(seconds) FROM reading").fetchone()[0]

    wait_until(lambda: seconds() >= 1800)
    page.wait_for_timeout(700)
    assert page.evaluate("localStorage.getItem('panelglide-queue/admin')") is None
    with server.store.db() as db:
        assert db.execute("SELECT total(seconds), total(pages) FROM reading").fetchone()[:] == (1800, 9)


# What another tab changed arrives a moment later. Here it arrives when the test says so.
LATE = """(() => {
  const read = Storage.prototype.getItem, late = {};
  for (const key of ['panelglide-queue', 'panelglide-queue/admin']) late[key] = localStorage.getItem(key);
  const write = Storage.prototype.setItem, remove = Storage.prototype.removeItem;
  Storage.prototype.getItem = function (key) { return !window.arrived && key in late ? late[key] : read.call(this, key); };
  Storage.prototype.setItem = function (key, value) { delete late[key]; write.call(this, key, value); };
  Storage.prototype.removeItem = function (key) { delete late[key]; remove.call(this, key); };
  const ask = window.fetch;
  window.fetch = async (url, options) => {
    if (url !== '/api/me') return ask(url, options);
    window.asked = true;
    while (!window.go) await new Promise((r) => setTimeout(r, 20));
    return ask(url, { ...options, signal: undefined });
  };
})()"""


def test_a_tab_that_opens_late_does_not_put_back_what_was_sent(page, server):
    """Both tabs see the list from before version 2.0, and one has moved it and sends its first part."""
    comic = keep(page, server)
    with server.store.db() as db:
        db.execute("DELETE FROM reading")
    page.goto("about:blank")
    other = page.context.new_page()
    other.goto(f"{server.url}/api/health")      # the same storage, without the app
    day = time.strftime("%Y-%m-%d")
    jobs = {f"reading/{comic}/{day}": {"kind": "reading", "comic": comic, "day": day, "seconds": 1800, "pages": 9}}
    other.evaluate("(j) => localStorage.setItem('panelglide-queue', JSON.stringify(j))", jobs)
    other.add_init_script(LATE)
    held = []
    page.route("**/reading", lambda route: route.continue_() if held else held.append(route))
    # The other tab reads the storage before this one changes it, and goes on after that
    other.goto(f"{server.url}/#/settings/reading")
    wait_until(lambda: other.evaluate("window.asked"))
    page.goto(f"{server.url}/#/settings/reading")
    wait_until(lambda: other.wait_for_timeout(20) or held)
    other.evaluate("window.go = true")
    expect(other.get_by_text("1 comic, ")).to_be_visible()
    other.wait_for_timeout(300)
    other.evaluate("window.arrived = true")
    held[0].continue_()
    wait_until(lambda: page.evaluate("Object.keys(localStorage).filter((k) => k.startsWith('panelglide-queue'))") == [])
    with server.store.db() as db:
        assert db.execute("SELECT total(seconds), total(pages) FROM reading").fetchone()[:] == (1800, 9)


def test_removing_the_last_one_leaves_nothing_of_it_that_goes_to_someone_else(page, server):
    comic = keep(page, server)
    jobs = {f"mark/{c}/0/0": {"kind": "mark", "comic": c, "page": 0, "panel": 0, "note": "Mine", "at": 1} for c in (comic, "other")}
    page.evaluate("(j) => localStorage.setItem('panelglide-queue', JSON.stringify(j))", jobs)
    page.get_by_role("button", name="Remove from this device").click()
    expect(page.get_by_role("button", name="Keep on this device")).to_be_visible()
    assert page.evaluate("Object.keys(JSON.parse(localStorage.getItem('panelglide-queue')))") == ["mark/other/0/0"]
    assert page.evaluate("localStorage.getItem('panelglide-queue-owner')") == "admin"


def test_an_old_tab_does_not_hold_up_a_sign_out(page, server):
    comic = keep(page, server)
    page.goto(f"{server.url}/#/read/{comic}")
    expect(page.get_by_role("status").filter(has_text="Page 1 of 3, panel 1 of 4")).to_be_attached()
    listening(page)
    page.context.clear_cookies()
    page.keyboard.press("ArrowRight")
    expect(page.get_by_role("dialog", name="Sign in")).to_be_visible(timeout=15_000)       # and it stays open
    other = page.context.new_page()
    other.goto(server.url)
    sign_in(other, "secret")
    expect(other.get_by_role("heading", name="Recently added")).to_be_visible()
    other.goto(f"{server.url}/#/settings/account")
    with server.store.db() as db:
        before = db.execute("SELECT count(*) FROM sessions").fetchone()[0]
    other.get_by_role("button", name="Sign out", exact=True).click()
    expect(other.get_by_role("dialog", name="Sign in")).to_be_visible(timeout=5000)
    with server.store.db() as db:
        assert db.execute("SELECT count(*) FROM sessions").fetchone()[0] == before - 1
    assert row(server, "West 1")["panel"] == 1      # what the old tab could not send went with the other one
    page.problems.clear()


def notes(server):
    with server.store.db() as db:
        return [tuple(r) for r in db.execute("SELECT user_id, note FROM bookmarks")]


def waits(page, comic, key):
    jobs = {f"mark/{comic}/0/0": {"kind": "mark", "comic": comic, "page": 0, "panel": 0, "note": "Mine", "at": 1}}
    page.evaluate("([k, j]) => localStorage.setItem(k, JSON.stringify(j))", [key, jobs])


def back_as(page, server, password, name):
    """The session ended, and someone signs in."""
    page.goto("about:blank")
    page.context.clear_cookies()
    page.goto(server.url)
    sign_in(page, password, name)
    expect(page.get_by_role("heading", name="Recently added")).to_be_visible()


@pytest.mark.parametrize("key", ["panelglide-queue", "panelglide-queue/admin"])        # as before version 2.0, and now
def test_what_one_person_did_waits_for_them_and_not_for_another(page, server, key):
    comic = keep(page, server)
    make_kid(server, "West 1")
    waits(page, comic, key)
    back_as(page, server, NEW, "Kid")
    page.wait_for_timeout(700)
    assert notes(server) == []
    keep(page, server)      # now what is kept is of someone else
    back_as(page, server, "secret", "admin")
    wait_until(lambda: notes(server) == [("admin", "Mine")])
    wait_until(lambda: page.evaluate("Object.keys(localStorage).filter((k) => k.startsWith('panelglide-queue'))") == [])
    page.problems.clear()


def test_a_device_signed_out_from_another_one_keeps_nothing_that_waits(page, server):
    comic = keep(page, server)
    page.goto("about:blank")
    page.goto(f"{server.url}/#/settings/account")
    expect(page.get_by_role("button", name="Sign out", exact=True)).to_be_visible()
    waits(page, comic, "panelglide-queue/admin")
    server.store.end_sessions("admin", "")
    page.goto("about:blank")
    page.goto(server.url)
    expect(page.get_by_role("dialog", name="Sign in")).to_be_visible()
    wait_until(lambda: page.evaluate("Object.keys(localStorage).filter((k) => k.startsWith('panelglide-queue'))") == [])
    page.problems.clear()


def test_unread_elsewhere_stays_unread_when_the_connection_is_back(page, server):
    comic = keep(page, server)
    page.context.set_offline(True)
    page.evaluate(f"location.hash = '#/read/{comic}'")
    expect(page.get_by_role("status").filter(has_text="Page 1 of 3, panel 1 of 4")).to_be_attached(timeout=15_000)
    listening(page)
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(1500)
    wait_until(lambda: "place/" in (page.evaluate("localStorage.getItem('panelglide-queue/admin')") or ""))
    server.store.set_finished("admin", comic, False)
    page.context.set_offline(False)
    page.goto("about:blank")
    page.goto(f"{server.url}/")
    expect(page.get_by_role("heading", name="Recently added")).to_be_visible()
    wait_until(lambda: page.evaluate("localStorage.getItem('panelglide-queue/admin')") is None)
    assert row(server, "West 1")["page"] is None
    page.problems.clear()       # requests that failed without a connection


def test_the_list_of_kept_comics_misses_no_change_on_a_slow_device(page, server):
    kid = make_kid(server, "West 1")
    sign_out(page, server)
    sign_in(page, NEW, "Kid")
    expect(page.get_by_role("heading", name="Recently added")).to_be_visible()
    keep(page, server)
    with server.store.db() as db:
        db.execute("DELETE FROM user_tags WHERE user_id=?", (kid,))
    # Preact runs effects, where the list starts to listen, only after painting
    page.add_init_script("""window.requestAnimationFrame = () => 0; const later = window.setTimeout;
        window.setTimeout = (f, ms, ...a) => later(f, ms === 35 || ms === 100 ? 1500 : ms, ...a);""")
    page.goto(f"{server.url}/#/settings/reading")
    page.reload()
    expect(page.get_by_text("Nothing is kept yet")).to_be_visible(timeout=15_000)
    page.problems.clear()       # the browser logs that it is gone


def test_a_comic_that_is_not_kept_says_so_in_plain_words(page, server):
    page.route("**/api/comics/*", lambda r: r.abort())
    page.goto(f"{server.url}/#/read/{row(server, 'Plain')['id']}")
    expect(page.get_by_role("heading", name="This comic did not open")).to_be_visible()
    expect(page.get_by_text("PanelGlide cannot be reached, and this is not kept on this device")).to_be_visible()
    page.problems.clear()       # the browser logs what was cut off


def test_a_kept_comic_stays_while_its_file_is_missing(page, server):
    """Such as when a disk is not mounted for a while."""
    comic = keep(page, server)
    with server.store.db() as db:
        db.execute("UPDATE comics SET missing=1 WHERE id=?", (comic,))
    with page.expect_response(lambda r: r.url.endswith(f"/api/comics/{comic}") and r.status == 410):
        page.goto(f"{server.url}/#/settings/reading")
        page.reload()
    expect(page.get_by_text("1 comic, ")).to_be_visible()
    page.set_viewport_size({"width": 1900, "height": 1000})      # which asks for larger pages than the kept ones
    page.goto(f"{server.url}/#/read/{comic}")
    expect(page.get_by_role("status").filter(has_text="Page 1 of 3, panel 1 of 4")).to_be_attached()
    picture = page.get_by_alt_text("Page 1")
    wait_until(lambda: picture.evaluate("(i) => i.complete && i.naturalWidth > 0"))
    assert soon(lambda: f"/kept/{comic}/pages/0" in names(page))
    page.problems.clear()       # the browser logs that the file is missing


PUT = "async (path) => { await (await caches.open('kept')).put(path, new Response('x')); }"


def test_what_a_download_that_was_cut_off_left_is_removed(page, server):
    comic = keep(page, server)
    page.evaluate(PUT, "/kept/cut/pages/0")
    page.evaluate(PUT, f"/kept/{comic}/new/pages/0")
    page.reload()
    wait_until(lambda: not {"/kept/cut/pages/0", f"/kept/{comic}/new/pages/0"} & set(names(page)))
    assert {f"/kept/{comic}/{w}" for w in ("comic", "cover", "pages/0")} <= set(names(page))


def test_also_when_nothing_is_kept(page, server):
    page.goto(server.url)
    page.evaluate(PUT, "/kept/cut/pages/0")
    page.reload()
    wait_until(lambda: not names(page))


def test_what_another_tab_is_keeping_stays(page, server):
    other = page.context.new_page()
    other.goto(server.url)
    other.evaluate(PUT, "/kept/going/pages/0")
    other.evaluate("() => { navigator.locks.request('panelglide-keep/going', { mode: 'shared' }, () => new Promise(() => {})); }")
    other.evaluate(PUT, "/kept/cut/pages/0")
    page.goto(server.url)
    page.reload()
    wait_until(lambda: names(page) == ["/kept/going/pages/0"])


def test_an_update_of_the_app_waits_for_a_download(page, server):
    comic = row(server, "West 1")["id"]
    page.goto(f"{server.url}/#/comic/{comic}")
    held = []
    page.route("**/pages/*", lambda route: held.append(route))
    page.get_by_role("button", name="Keep on this device").click()
    wait_until(lambda: (page.wait_for_timeout(50), held)[1])
    page.evaluate("window.same = true")
    page.route("**/api/health", lambda route: route.fulfill(json={"version": "another"}))
    page.evaluate("location.hash = '#/library'")
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    page.wait_for_timeout(1500)
    assert page.evaluate("window.same")
    page.unroute("**/pages/*")
    for route in held:
        route.continue_()
    wait_until(lambda: (page.wait_for_timeout(50), f"/kept/{comic}/comic" in names(page))[1])


def test_what_is_removed_while_the_app_tidies_up_stays_removed(page, server):
    keep(page, server)
    page.evaluate(PUT, "/kept/cut/pages/0")
    page.add_init_script("""const real = navigator.locks.request.bind(navigator.locks);
        navigator.locks.request = async (name, ...more) => { if (name === 'panelglide-keep/cut') { window.tidying = true; await new Promise((go) => { window.goOn = go; }); } return real(name, ...more); };""")
    page.reload()
    wait_until(lambda: page.evaluate("window.tidying === true"))
    page.get_by_role("button", name="Remove from this device").click()
    expect(page.get_by_role("button", name="Keep on this device")).to_be_visible()
    page.evaluate("window.goOn()")
    wait_until(lambda: not names(page))
    page.wait_for_timeout(500)
    assert page.evaluate("localStorage.getItem('panelglide-kept')") is None
