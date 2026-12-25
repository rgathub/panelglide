"""The built web app in a real browser, against a real server and generated comics.

Run with: pytest -m browser. Needs npm run build in web/, and playwright install chromium."""
import hashlib
import io
import re
import socket
import sys
import threading
import time
import zipfile
from pathlib import Path

import pytest
import uvicorn
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).parents[1]))
from panelglide import worker
from panelglide.detect import Detection
from panelglide.libraries import Folders
from panelglide.order import Box
from panelglide.scan import scan
from panelglide.store import Store
from panelglide.web import STATIC, create_app

pytestmark = pytest.mark.browser
sync_api = pytest.importorskip("playwright.sync_api")
expect = sync_api.expect

W, H = 900, 1200
QUARTERS = [(0, 0), (.5, 0), (0, .5), (.5, .5)]
COLOURS = [(200, 40, 40), (40, 160, 40), (40, 80, 200), (200, 180, 40)]   # top left, top right, bottom left, bottom right
RED, GREEN, BLUE, YELLOW = COLOURS
OPF = """<package xmlns="http://www.idpf.org/2007/opf"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:title>{title}</dc:title><dc:creator>Zoë Kravić</dc:creator><dc:subject>{tag}</dc:subject><dc:publisher>Press</dc:publisher>
<dc:description>&lt;p&gt;A &lt;img src=x onerror=alert(1)&gt; story.&lt;/p&gt;</dc:description>
<meta name="calibre:series" content="{series}"/><meta name="calibre:series_index" content="{number}"/></metadata></package>"""
ADMIN = {"id": "admin"}
BESIDE = {"x": 20, "y": 110}      # on a cover, but not on its button to read


def add_comic(root, title, pages=3, series=None, number=1, tag="Comics"):
    folder = root / "Author" / title
    folder.mkdir(parents=True)
    with zipfile.ZipFile(folder / f"{title}.cbz", "w") as z:
        for i in range(pages):
            im = Image.new("RGB", (W, H), "white")
            draw = ImageDraw.Draw(im)
            for (x, y), colour in zip(QUARTERS, COLOURS):
                draw.rectangle((x * W + 20, y * H + 20, (x + .5) * W - 20, (y + .5) * H - 20), fill=colour)
            draw.rectangle((0, 0, 8, 8), fill=(i, len(title), 0))     # so that no two files are alike
            out = io.BytesIO()
            im.save(out, "PNG")
            z.writestr(f"{i}.png", out.getvalue())
    if series:
        (folder / "metadata.opf").write_text(OPF.format(title=title, series=series, number=number, tag=tag), "utf-8")
        Image.new("RGB", (400, 600), COLOURS[number % 4]).save(folder / "cover.jpg")


class Detector:
    device = "cpu"

    def detect(self, rgb):
        return Detection([Box(x, y, .5, .5) for x, y in QUARTERS], .9, "panels")


def sums(root):
    return {p.as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file()}


@pytest.fixture
def server(tmp_path, request):
    if not (STATIC / "index.html").is_file():
        pytest.skip("the web app is not built")
    mount = tmp_path / "mount"      # each folder in it is a library
    library = mount / "comics"
    add_comic(library, "West 1", series="West", number=1)
    add_comic(library, "West 2", series="West", number=2)
    add_comic(library, "East 1", series="East", number=1, tag="Manga")
    add_comic(library, "Plain")
    add_comic(library, "Waiting")
    more = mount       # `manga` can be added
    add_comic(more / "manga", "Far 1", series="Far", number=1, tag="Manga")
    uploads = mount / "uploads"
    uploads.mkdir()
    before = sums(library), sums(more / "manga")
    store = Store(tmp_path / "data")
    with store.db() as db:
        db.execute("UPDATE libraries SET folder='comics', removed=0 WHERE id='main'")
        db.execute("INSERT INTO libraries (id, name, folder) VALUES ('uploads', 'Uploads', 'uploads')")
    scan(store, library.parent)
    store.set_finding(True)
    with store.db() as db:
        db.execute("UPDATE comics SET state='failed' WHERE title='Waiting'")
    while comic := store.claim():
        worker.process(store, library.parent, comic, Detector())
    with store.db() as db:
        db.execute("UPDATE comics SET state='queued' WHERE title='Waiting'")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    running = uvicorn.Server(uvicorn.Config(create_app(store, Folders(mount), "secret", match=getattr(request.module, "MATCH", None), people=getattr(request.module, "people", lambda store: None)(store)), port=port, log_level="warning"))
    thread = threading.Thread(target=running.run)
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
    page.problems = []
    page.on("console", lambda m: m.type == "error" and "401" not in m.text and page.problems.append(m.text))
    page.on("pageerror", lambda e: page.problems.append(str(e)))
    page.on("request", lambda r: r.url.startswith((server.url, "blob:")) or page.problems.append(r.url))
    page.goto(server.url)
    sign_in(page, "secret")
    expect(page.get_by_role("heading", name="Recently added")).to_be_visible()
    yield page
    context.close()
    assert not page.problems


def sign_in(page, password="secret", name="admin"):
    form = page.get_by_role("dialog", name="Sign in")
    form.get_by_label("Name").fill(name)
    form.get_by_label("Password").fill(password)
    form.get_by_role("button", name="Sign in").click()


def row(server, title):
    with server.store.db() as db:
        return db.execute("SELECT c.id, c.direction, p.* FROM comics c LEFT JOIN progress p ON p.comic_id=c.id "
                          "WHERE title=?", (title,)).fetchone()


def wait_until(check, seconds=5):
    end = time.time() + seconds
    while not check():
        assert time.time() < end, "timed out"
        time.sleep(.05)


def read(page, server, title):
    page.goto(f"{server.url}/#/read/{row(server, title)['id']}")
    expect(page.get_by_label("Page", exact=True)).to_be_attached()
    expect(page.locator(".message")).to_have_count(0)
    listening(page)


def listening(page):
    """The reader takes the focus when it opens. A key that is pressed before that is lost."""
    expect(page.locator(".reader")).to_be_focused()


def middle(page):
    """The colour in the middle of the screen: which panel is in view."""
    size = page.viewport_size
    shot = page.screenshot(clip={"x": size["width"] / 2 - 2, "y": size["height"] / 2 - 2, "width": 4, "height": 4})
    found = Image.open(io.BytesIO(shot)).convert("RGB").getpixel((2, 2))
    return min(COLOURS, key=lambda c: sum((a - b) ** 2 for a, b in zip(c, found)))


def where(page):
    return page.locator(".where").text_content()


def further(page, name):
    """A button in the ⋮ menu of the reader."""
    more, found = page.get_by_role("button", name="More", exact=True), page.get_by_role("button", name=name, exact=True)
    if more.get_attribute("aria-expanded") != "true":
        more.click()
    return found


def fixer(page, name="Fix panels"):
    """The button at the top right of the reader."""
    return page.locator(".controls.upper").get_by_role("button", name=name, exact=True)


def tap(page, across):
    page.mouse.click(page.viewport_size["width"] * across, page.viewport_size["height"] / 2)


def test_read_close_and_continue_at_the_same_panel(page, server):
    page.goto(server.url + "/#/library")
    page.get_by_role("link", name="West 1").click(position=BESIDE)
    expect(page.get_by_role("heading", name="West 1")).to_be_visible()
    assert "<img" not in page.locator(".about").inner_text() and not page.locator(".about img").count()
    page.get_by_role("link", name="Read", exact=True).click()
    expect(page.locator(".where")).to_have_text("Page 1 of 3, panel 1 of 4")
    expect(page.locator(".message")).to_have_count(0)       # the page is drawn
    listening(page)
    seen = [middle(page)]
    for _ in range(3):
        page.keyboard.press("ArrowRight")
        seen.append(middle(page))
    assert seen == [RED, GREEN, BLUE, YELLOW]
    tap(page, .9)
    assert where(page) == "Page 2 of 3, panel 1 of 4"
    page.keyboard.press("Space")
    tap(page, .1)
    page.keyboard.press("PageDown")
    page.keyboard.press("Escape")
    expect(page.get_by_role("link", name="Continue reading")).to_be_visible()
    wait_until(lambda: (row(server, "West 1")["page"], row(server, "West 1")["panel"]) == (1, 1))
    page.get_by_role("link", name="PanelGlide, home").click()
    page.get_by_role("link", name="Continue reading West 1, page 2").click(position=BESIDE)
    expect(page.locator(".where")).to_have_text("Page 2 of 3, panel 2 of 4")
    assert middle(page) == GREEN


def test_right_to_left_comic(page, server):
    read(page, server, "East 1")
    seen = [middle(page)]
    page.keyboard.press("ArrowLeft")
    seen.append(middle(page))
    tap(page, .1)
    seen.append(middle(page))
    assert seen == [GREEN, RED, YELLOW]
    tap(page, .9)
    page.keyboard.press("ArrowRight")
    assert middle(page) == GREEN and where(page) == "Page 1 of 3, panel 1 of 4"
    tap(page, .5)
    further(page, "Left to right").click()
    expect(page.get_by_role("button", name="Left to right")).to_have_attribute("aria-pressed", "true")
    expect(page.locator(".where")).to_have_text("Page 1 of 3, panel 1 of 4")
    assert middle(page) == RED and row(server, "East 1")["direction"] == "ltr"


def test_full_pages_slider_and_controls(page, server):
    read(page, server, "West 1")
    expect(page.locator(".reader")).not_to_have_class(re.compile("hushed"))
    expect(page.locator(".reader")).to_have_class(re.compile("hushed"), timeout=4500)
    tap(page, .5)
    page.get_by_role("button", name="Full page").click()
    assert where(page) == "Page 1 of 3"
    page.keyboard.press("ArrowRight")
    assert where(page) == "Page 2 of 3"
    tap(page, .5)
    page.get_by_label("Page", exact=True).fill("2")
    assert where(page) == "Page 3 of 3"
    page.get_by_role("button", name="Panels", exact=True).click()
    assert where(page) == "Page 3 of 3, panel 1 of 4"


def test_zoom_by_hand_ends_with_the_next_step(page, server):
    read(page, server, "West 1")
    scale = "new DOMMatrix(getComputedStyle(document.querySelector('.stage')).transform).a"
    before = page.evaluate(scale)
    page.mouse.move(700, 400)
    page.mouse.wheel(0, 400)
    wait_until(lambda: page.evaluate(scale) < before)
    place = where(page)
    page.mouse.down()
    page.mouse.move(500, 300, steps=4)
    page.mouse.up()
    assert where(page) == place     # a drag is not a tap
    page.keyboard.press("ArrowRight")
    assert middle(page) == GREEN and page.evaluate(scale) == pytest.approx(before, rel=.01)


def test_last_panel_marks_finished_and_offers_the_next_volume(page, server):
    page.goto(server.url + "/#/library")
    page.get_by_role("link", name="West 1").click(position=BESIDE)
    page.get_by_role("link", name="Read", exact=True).click()
    expect(page.locator(".where")).to_have_text("Page 1 of 3, panel 1 of 4")
    listening(page)
    for _ in range(12):
        page.keyboard.press("ArrowRight")
    expect(page.get_by_role("heading", name="Next: West 2")).to_be_visible()
    wait_until(lambda: row(server, "West 1")["finished"])
    time.sleep(.7)
    assert row(server, "West 1")["finished"], "a late place must not undo it"
    page.keyboard.press("ArrowLeft")
    assert where(page) == "Page 3 of 3, panel 4 of 4" and middle(page) == YELLOW
    page.keyboard.press("ArrowRight")
    page.get_by_role("link", name="Read next").click()
    expect(page.locator(".reader")).to_have_attribute("aria-label", "West 2")
    listening(page)
    page.keyboard.press("Escape")
    expect(page.get_by_role("heading", name="West 2")).to_be_visible()


def test_signed_out_while_reading_returns_to_the_panel(page, server):
    read(page, server, "West 1")
    page.keyboard.press("ArrowRight")
    wait_until(lambda: row(server, "West 1")["panel"] == 1)
    with server.store.db() as db:
        db.execute("DELETE FROM sessions")
    page.keyboard.press("ArrowRight")
    expect(page.get_by_role("dialog", name="Sign in")).to_be_visible()
    sign_in(page, "wrong")
    expect(page.get_by_text("Wrong name or password")).to_be_visible()
    sign_in(page, "secret")
    expect(page.get_by_role("dialog", name="Sign in")).to_have_count(0)
    assert middle(page) == BLUE
    wait_until(lambda: row(server, "West 1")["panel"] == 2)


def test_failed_page_can_be_tried_again_or_skipped(page, server):
    page.route("**/pages/0?*", lambda r: r.fulfill(status=422, json={"detail": "bad"}))
    page.goto(f"{server.url}/#/read/{row(server, 'West 1')['id']}")
    expect(page.get_by_text("Page 1 did not load")).to_be_visible()
    page.unroute("**/pages/0?*")
    page.get_by_role("button", name="Try again").click()
    expect(page.locator(".message")).to_have_count(0)
    assert middle(page) == RED
    page.problems.clear()       # the browser logs the failed image


def test_place_that_cannot_be_saved_says_so(page, server):
    read(page, server, "West 1")
    page.route("**/place", lambda r: r.abort())
    page.keyboard.press("ArrowRight")
    expect(page.get_by_text("Place not saved yet")).to_be_visible()
    page.unroute("**/place")
    expect(page.get_by_text("Place not saved yet")).to_have_count(0, timeout=8000)
    assert row(server, "West 1")["panel"] == 1
    page.problems.clear()


def test_unprocessed_comic_reads_whole_and_gains_panels(page, server):
    read(page, server, "Waiting")
    assert where(page) == "Page 1 of 3"
    page.keyboard.press("ArrowRight")
    assert where(page) == "Page 2 of 3"
    comic = server.store.claim()
    worker.process(server.store, page_library(server), comic, Detector())
    expect(page.locator(".where")).to_have_text("Page 2 of 3, panel 1 of 4", timeout=12000)


def page_library(server):
    return server.config.app.state.library


def test_search_filter_sort_and_group(page, server):
    page.get_by_role("combobox", name="Search").fill("kravic")
    page.get_by_role("group", name="Authors").get_by_role("option", name="Zoë Kravić").click()
    expect(page.get_by_role("heading", name="Zoë Kravić, 3 comics")).to_be_visible()
    page.goto(server.url + "/#/library")
    page.get_by_label("Show", exact=True).select_option("genre:Manga")
    expect(page.get_by_role("heading", name="1 of 5 comics")).to_be_visible()
    page.get_by_label("Show", exact=True).select_option("")
    expect(page.get_by_role("heading", name="5 comics")).to_be_visible()
    page.get_by_role("button", name="Group series").click()
    expect(page.locator(".fan-card")).to_have_count(2)
    page.reload()
    expect(page.locator(".fan-card")).to_have_count(2)      # remembered
    search = page.get_by_role("combobox", name="Search")
    search.fill("west")
    expect(page.get_by_role("option", name="West 1")).to_be_visible()
    search.press("Enter")
    expect(page.get_by_role("heading", name="2 for “west”")).to_be_visible()


def test_series_direction_finished_and_unread(page, server):
    page.goto(server.url + "/#/series/west")
    page.get_by_role("button", name="More for West").click()
    page.get_by_role("button", name="Right to left").click()
    wait_until(lambda: row(server, "West 1")["direction"] == row(server, "West 2")["direction"] == "rtl")
    page.keyboard.press("Escape")
    page.get_by_role("link", name="West 1").click(position=BESIDE)
    page.get_by_role("button", name="Mark as finished").click()
    expect(page.get_by_role("link", name="Read again")).to_be_visible()
    page.get_by_role("button", name="Mark as unread").click()
    page.get_by_role("button", name="Mark as unread").click()
    expect(page.get_by_role("link", name="Read", exact=True)).to_be_visible()
    assert row(server, "West 1")["page"] is None


@pytest.mark.parametrize("place", ["", "library", "series", "series/west", "comic/{}", "settings", "read/{}",
                                   "collections", "collections/none", "authors", "authors/Zoë Kravić", "bookmarks", "stats", "stats/history", "more"])
def test_phone_size_has_no_sideways_scroll(page, server, place):
    page.set_viewport_size({"width": 375, "height": 812})
    page.goto(f"{server.url}/#/{place.format(row(server, 'West 1')['id'])}")
    page.wait_for_load_state("networkidle")
    assert page.evaluate("document.documentElement.scrollWidth") <= 375
    small = page.evaluate("""[...document.querySelectorAll('button, select, input, .button, .rail a')].filter((e) => {
        const r = (e.closest('label') ?? e).getBoundingClientRect(); return r.width && (r.height < 42 || r.width < 40); }).map((e) => e.outerHTML.slice(0, 80))""")
    assert not small


def test_collections(page, server):
    page.goto(f"{server.url}/#/comic/{row(server, 'West 1')['id']}")
    page.get_by_role("button", name="Collections").click()
    page.get_by_label("New collection").fill("Best")
    page.get_by_role("button", name="Create and add").click()
    expect(page.get_by_role("checkbox", name="Best")).to_be_checked()
    for title in ("West 2", "Plain"):
        page.goto(f"{server.url}/#/comic/{row(server, title)['id']}")
        expect(page.get_by_role("heading", name=title)).to_be_visible()
        page.get_by_role("button", name="Collections").click()
        page.get_by_role("checkbox", name="Best").click()
        expect(page.get_by_role("button", name="Collections (1)")).to_be_visible()
    page.get_by_role("navigation", name="Main").get_by_role("link", name="Collections").click()
    page.get_by_role("link", name="Best").click()
    expect(page.get_by_role("heading", name="Best, 3 comics")).to_be_visible()
    page.get_by_role("button", name="Arrange").click()
    page.get_by_role("group", name="Plain").get_by_role("button", name="Earlier").click()
    page.get_by_role("group", name="Plain").get_by_role("button", name="Earlier").click()
    ids = [row(server, t)["id"] for t in ("Plain", "West 1", "West 2")]
    wait_until(lambda: server.store.collections(ADMIN)[0]["comics"] == ids)
    cards = page.locator(".movable")
    cards.nth(2).drag_to(cards.nth(0))
    wait_until(lambda: server.store.collections(ADMIN)[0]["comics"] == [ids[2], ids[0], ids[1]])
    page.get_by_role("group", name="Plain").get_by_role("button", name="Remove").click()
    expect(page.get_by_role("heading", name="Best, 2 comics")).to_be_visible()
    page.get_by_role("button", name="Rename").click()
    page.get_by_label("Name", exact=True).fill("Better")
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_role("heading", name="Better, 2 comics")).to_be_visible()
    page.get_by_role("button", name="Delete", exact=True).click()
    page.get_by_role("button", name="Delete collection").click()
    expect(page.get_by_text("No collections yet")).to_be_visible()
    assert server.store.collections(ADMIN) == []


def test_a_taken_collection_name_is_explained(page, server):
    server.store.name_collection("admin", "Best")
    page.goto(server.url + "/#/collections")
    page.get_by_label("New collection").fill("best")
    page.get_by_role("button", name="Create").click()
    expect(page.get_by_role("alert")).to_contain_text("already")
    page.problems.clear()       # the browser logs the refusal


def test_a_long_collection_name_fits_a_phone(page, server):
    key = server.store.name_collection("admin", "W" * 100)
    comic = row(server, "West 1")["id"]
    server.store.collect(key, comic, True)
    page.set_viewport_size({"width": 375, "height": 812})
    for address in ("collections", f"collections/{key}", f"comic/{comic}"):
        page.goto(f"{server.url}/#/{address}")
        if address.startswith("comic/"):
            page.get_by_role("button", name="Collections (1)").click()
        expect(page.get_by_text("W" * 100)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth") <= 375, address


def test_a_new_collection_is_there_at_once(page, server):
    page.goto(server.url + "/#/collections")
    expect(page.get_by_text("No collections yet")).to_be_visible()
    page.evaluate("""() => new MutationObserver(() => {
        if (document.body.innerText.includes("There is no such collection")) window.missed = true;
    }).observe(document.body, { childList: true, subtree: true, characterData: true })""")
    page.get_by_label("New collection").fill("Best")
    page.get_by_role("button", name="Create").click()
    expect(page.get_by_role("heading", name="Best, 0 comics")).to_be_visible()
    assert not page.evaluate("window.missed")


def test_no_panel_editor_for_an_unreadable_page(page, server):
    comic = row(server, "West 1")["id"]
    result = server.store.read_panels(comic)
    result["pages"][1].update(width=0, height=0, mode="full", panels=[], reason="unreadable")
    server.store.write_json(server.store.panels / f"{comic}.json", result)
    read(page, server, "West 1")
    expect(fixer(page)).to_be_visible()
    page.get_by_label("Page", exact=True).focus()
    page.keyboard.press("ArrowRight")
    expect(page.locator(".where")).to_contain_text("Page 2 of 3")
    expect(further(page, "Left to right")).to_be_visible()
    expect(page.get_by_role("button", name="Fix panels")).to_have_count(0)


def test_authors_and_stats(page, server):
    server.store.add_reading("admin", row(server, "West 1")["id"], 1500, 12)
    page.get_by_role("link", name="Authors").click()
    page.get_by_role("link", name="Zoë Kravić").click()
    expect(page.get_by_role("region", name="Series").get_by_role("link")).to_have_count(2)
    page.get_by_role("link", name="Stats").click()
    expect(page.locator(".figures").first).to_contain_text("25 min")
    assert page.locator(".year i.l2[data-day]").count() == 1 and page.locator(".year i[data-day]").count() == 365
    page.locator(".year i.l2[data-day]").hover()
    expect(page.locator(".readout")).to_contain_text("25 min")
    page.get_by_role("link", name="Manga").click()
    expect(page.get_by_role("heading", name="1 of 5 comics")).to_be_visible()


def test_more_on_a_phone(page, server):
    page.set_viewport_size({"width": 375, "height": 812})
    page.get_by_role("link", name="More").click()
    page.get_by_role("navigation", name="More").get_by_role("link", name="Stats").click()
    expect(page.get_by_role("heading", name="Stats")).to_be_visible()
    expect(page.get_by_role("link", name="More")).to_have_attribute("aria-current", "page")


def edit(page, server, title="West 1"):
    read(page, server, title)
    fixer(page).click()
    expect(page.get_by_role("dialog", name="Fix panels, page 1")).to_be_visible()
    expect(page.locator(".sheet img")).to_be_visible()
    return page.locator(".sheet").bounding_box()


def drag(page, sheet, start, end):
    page.mouse.move(sheet["x"] + start[0] * sheet["width"], sheet["y"] + start[1] * sheet["height"])
    page.mouse.down()
    page.mouse.move(sheet["x"] + end[0] * sheet["width"], sheet["y"] + end[1] * sheet["height"], steps=5)
    page.mouse.up()


def saved(server, title="West 1", number=0):
    p = server.store.pages(row(server, title)["id"])[number]
    return [[round(b[k], 2) for k in "xywh"] for b in p["panels"]] if p.get("corrected") else None


def test_edit_panels(page, server):
    sheet = edit(page, server)
    boxes = page.locator("[data-box]")
    expect(boxes).to_have_count(4)
    drag(page, sheet, (.25, .25), (.3, .3))                  # move the first
    drag(page, sheet, (.55, .55), (.45, .5))                 # its corner
    page.get_by_role("button", name="Panel 4").click()
    page.get_by_role("button", name="Delete panel").click()
    expect(boxes).to_have_count(3)
    drag(page, sheet, (.6, .65), (2, 2))                     # draw, past the edge of the page
    expect(boxes).to_have_count(4)
    page.get_by_role("button", name="Save").click()
    expect(page.locator(".editor")).to_have_count(0)
    assert saved(server) == [[.05, .05, .4, .45], [.5, 0, .5, .5], [0, .5, .5, .5], [.6, .65, .4, .35]]
    assert saved(server, number=1) is None


def test_renumber_undo_and_reset(page, server):
    edit(page, server)
    page.get_by_role("button", name="Renumber").click()
    for n in (4, 3, 2, 1):
        page.get_by_role("button", name=f"Panel {n}").click()
    page.get_by_role("button", name="Save").click()
    expect(page.locator(".editor")).to_have_count(0)
    assert saved(server) == [[.5, .5, .5, .5], [0, .5, .5, .5], [.5, 0, .5, .5], [0, 0, .5, .5]]
    expect(page.locator(".where")).to_have_text("Page 1 of 3, panel 1 of 4")
    assert middle(page) == YELLOW
    fixer(page).click()
    page.get_by_role("button", name="Show page whole").click()
    expect(page.locator("[data-box]")).to_have_count(0)
    page.get_by_role("button", name="Undo").click()
    expect(page.locator("[data-box]")).to_have_count(4)
    page.get_by_role("button", name="Show page whole").click()
    page.get_by_role("button", name="Save").click()
    expect(page.locator(".where")).to_have_text("Page 1 of 3")
    fixer(page).click()
    page.get_by_role("button", name="Use the panels found").click()
    expect(page.locator(".where")).to_have_text("Page 1 of 3, panel 1 of 4")
    assert saved(server) is None and middle(page) == RED


def test_edit_by_keyboard_and_cancel(page, server):
    edit(page, server)
    page.get_by_role("button", name="Panel 1").focus()
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Shift+ArrowDown")
    page.keyboard.press("Escape")        # lets go of the panel
    page.keyboard.press("Escape")        # asks, because something changed
    expect(page.get_by_text("Lose your changes?")).to_be_visible()
    page.get_by_role("button", name="Save").click()
    expect(page.locator(".editor")).to_have_count(0)
    assert server.store.pages(row(server, "West 1")["id"])[0]["panels"][0] == {"x": .005, "y": 0, "w": .5, "h": .505}
    fixer(page).click()
    page.get_by_role("button", name="Panel 1").focus()
    page.keyboard.press("Delete")
    expect(page.locator("[data-box]")).to_have_count(3)
    page.get_by_role("button", name="Cancel").click()
    page.get_by_role("button", name="Lose them").click()
    expect(page.locator(".where")).to_have_text("Page 1 of 3, panel 1 of 4")


def test_fewer_panels_than_the_place(page, server):
    """The open panel is gone after the edit, and the reader goes on from the first one."""
    read(page, server, "West 1")
    for _ in range(3):
        page.keyboard.press("ArrowRight")
    page.keyboard.press("m")
    fixer(page).click()
    for _ in range(3):
        page.get_by_role("button", name="Panel 2").focus()
        page.keyboard.press("Delete")
    expect(page.locator("[data-box]")).to_have_count(1)
    page.get_by_role("button", name="Save").click()
    expect(page.locator(".editor")).to_have_count(0)
    assert middle(page) == RED
    page.keyboard.press("ArrowRight")
    assert where(page) == "Page 2 of 3, panel 1 of 4"


def test_fix_panels_keeps_the_focus_on_the_next_page(page, server):
    read(page, server, "West 1")
    fixer(page).focus()
    for _ in range(4):
        page.keyboard.press("ArrowRight")
    expect(page.locator(".where")).to_contain_text("Page 2 of 3")
    expect(fixer(page)).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.get_by_role("dialog", name="Fix panels, page 2")).to_be_visible()


def test_find_panels_again(page, server):
    comic = row(server, "West 1")["id"]
    open_comic = lambda: page.goto(f"{page.url.split('#')[0]}#/comic/{comic}")
    again = page.get_by_role("button", name="Find panels again")
    assert server.store.comic(comic)["unsure_pages"] == 0       # it is there for every comic, also when nothing is shown whole
    for finding in (True, False):           # and whether or not the finder is on for the library
        server.store.set_finding(finding)
        open_comic()
        page.reload()
        again.click()
        expect(page.get_by_text("Being found again. The ones from before are used meanwhile.")).to_be_visible()
        expect(again).to_have_count(0)
        if finding:
            worker.process(server.store, page_library(server), server.store.claim(), Detector())
            expect(again).to_be_visible(timeout=9000)
    page.get_by_role("link", name="Read", exact=True).click()
    expect(page.locator(".where")).to_have_text("Page 1 of 3, panel 1 of 4")


def test_why_the_panels_were_not_found_again(page, server):
    comic = row(server, "West 1")["id"]
    page.goto(f"{page.url.split('#')[0]}#/comic/{comic}")
    again = page.get_by_role("button", name="Find panels again")
    again.click()
    expect(page.get_by_text("Being found again.")).to_be_visible()
    server.store.release(server.store.claim()["id"])            # what the worker does without its models
    server.store.set("worker", {"device": None, "warning": "Model files missing"})
    server.store.set_finding(False)
    expect(page.get_by_text("The panel finder did not start: Model files missing")).to_be_visible(timeout=9000)
    again.click()
    expect(page.get_by_text("Being found again.")).to_be_visible()
    server.store.fail(server.store.claim()["id"], "its pages could not be read")
    expect(page.get_by_text("The panels could not be found again: its pages could not be read. The ones from before are kept.")).to_be_visible(timeout=9000)


def test_find_the_panels_of_one_comic(page, server):
    server.store.set_finding(False)
    comic = row(server, "Plain")["id"]
    with server.store.db() as db:
        db.execute("UPDATE comics SET state='queued' WHERE id=?", (comic,))
    (server.store.panels / f"{comic}.json").unlink()
    page.goto(f"{page.url.split('#')[0]}#/comic/{comic}")
    expect(page.get_by_text("Not found yet. You can read full pages meanwhile.")).to_be_visible()
    page.get_by_role("button", name="Find panels", exact=True).click()
    expect(page.get_by_text("Waiting to be found. You can read full pages meanwhile.")).to_be_visible()
    expect(page.get_by_role("button", name="Find panels", exact=True)).to_have_count(0)
    page.route(f"**/api/comics/{comic}", lambda route: route.fulfill(status=502))
    with page.expect_response(lambda r: r.status == 502, timeout=9000):
        pass
    expect(page.get_by_role("heading", name="Plain")).to_be_visible()       # one refresh that fails changes nothing
    page.unroute(f"**/api/comics/{comic}")
    page.problems.clear()
    worker.process(server.store, page_library(server), server.store.claim(), Detector())
    expect(page.get_by_text("Waiting to be found.")).to_have_count(0, timeout=9000)      # without loading the page again
    assert server.store.comic(comic)["state"] == "done"


def test_an_unsure_page_starts_from_the_boxes_found(page, server):
    comic = row(server, "West 1")["id"]
    result = server.store.read_panels(comic)
    first = result["pages"][0]
    first.update(mode="full", reason="models unsure", maybe=first["panels"], panels=[])
    server.store.write_json(server.store.panels / f"{comic}.json", result)
    edit(page, server)
    boxes = page.locator("[data-box]")
    expect(boxes).to_have_count(4)
    expect(page.get_by_role("status").filter(has_text="not sure of these panels")).to_be_visible()
    page.get_by_role("button", name="Cancel").click()       # nothing to lose, and the page stays whole
    expect(page.locator(".editor")).to_have_count(0)
    expect(page.locator(".where")).to_have_text("Page 1 of 3")
    assert saved(server) is None
    fixer(page).click()
    page.get_by_role("button", name="Save").click()
    expect(page.locator(".where")).to_have_text("Page 1 of 3, panel 1 of 4")
    assert len(saved(server)) == 4
    fixer(page).click()
    page.get_by_role("button", name="Show page whole").click()
    page.get_by_role("button", name="Save").click()
    expect(page.locator(".where")).to_have_text("Page 1 of 3")
    fixer(page).click()                      # whole by choice: not suggested again
    expect(page.get_by_text("Shown whole.")).to_be_visible()
    expect(boxes).to_have_count(0)


def delete_one(page):
    page.get_by_role("button", name="Panel 4").focus()
    page.keyboard.press("Delete")
    expect(page.locator("[data-box]")).to_have_count(3)


def test_back_asks_before_losing_edits(page, server):
    edit(page, server)
    page.go_back()                       # nothing changed: closes only the editor
    expect(page.locator(".editor")).to_have_count(0)
    expect(page.locator(".where")).to_be_attached()
    fixer(page).click()
    delete_one(page)
    page.go_back()
    expect(page.get_by_text("Lose your changes?")).to_be_visible()
    page.get_by_role("button", name="Keep editing").click()
    expect(page.get_by_text("Lose your changes?")).to_have_count(0)
    page.get_by_role("button", name="Save").click()
    expect(page.locator(".editor")).to_have_count(0)
    assert len(saved(server)) == 3
    page.get_by_role("button", name="Close").click()      # one step back, to where the reader was opened from
    expect(page.locator(".reader")).to_have_count(0)
    expect(page.get_by_role("heading", name="Recently added")).to_be_visible()


def test_pressing_cancel_twice_loses_nothing(page, server):
    edit(page, server)
    delete_one(page)
    page.get_by_role("button", name="Cancel").dblclick()
    expect(page.get_by_text("Lose your changes?")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.get_by_text("Lose your changes?")).to_have_count(0)
    expect(page.locator("[data-box]")).to_have_count(3)


def test_the_slider_leaves_a_finished_comic_finished(page, server):
    comic = row(server, "West 1")["id"]
    server.store.set_finished("admin", comic, True)
    read(page, server, "West 1")
    page.get_by_label("Page", exact=True).focus()
    page.keyboard.press("ArrowRight")
    expect(page.locator(".where")).to_contain_text("Page 2 of 3")
    page.wait_for_timeout(2500)
    assert row(server, "West 1")["finished"]


def pointer(page, kind, n, x, y):
    page.locator(".table").evaluate("""(el, [kind, n, x, y]) => {
        el.setPointerCapture = () => {};
        const over = document.elementFromPoint(x, y) ?? el;
        (el.contains(over) ? over : el).dispatchEvent(new PointerEvent(kind, { pointerId: n, clientX: x, clientY: y, bubbles: true, button: 0, pointerType: "touch" }));
    }""", [kind, n, x, y])
    page.wait_for_timeout(60)


def boxes_now(page):
    return page.locator("[data-box]").evaluate_all(
        "all => all.map(b => ['left', 'top', 'width', 'height'].map(k => Math.round(parseFloat(b.style[k]))))")


def test_a_second_finger_does_not_move_the_panel(page, server):
    s = edit(page, server)
    at = lambda x, y: (s["x"] + x * s["width"], s["y"] + y * s["height"])
    pointer(page, "pointerdown", 11, *at(.25, .25))
    pointer(page, "pointermove", 11, *at(.3, .3))
    pointer(page, "pointerdown", 12, *at(.9, .9))
    pointer(page, "pointermove", 12, *at(.8, .8))
    pointer(page, "pointerup", 12, *at(.8, .8))
    assert boxes_now(page)[0] == [5, 5, 50, 50]
    pointer(page, "pointermove", 11, *at(.35, .35))
    pointer(page, "pointerup", 11, *at(.35, .35))
    assert boxes_now(page)[0] == [10, 10, 50, 50]


def correct(server, panels, title="West 1"):
    server.store.correct(row(server, title)["id"], 0, {"mode": "panels", "panels": panels})


def test_a_panel_inside_the_chosen_one_can_be_chosen(page, server):
    correct(server, [{"x": .1, "y": .1, "w": .8, "h": .8}, {"x": .4, "y": .15, "w": .2, "h": .2}])
    s = edit(page, server)
    page.mouse.click(s["x"] + .3 * s["width"], s["y"] + .7 * s["height"])
    expect(page.get_by_role("button", name="Panel 1")).to_have_attribute("aria-pressed", "true")
    page.mouse.click(s["x"] + .5 * s["width"], s["y"] + .25 * s["height"])
    expect(page.get_by_role("button", name="Panel 2")).to_have_attribute("aria-pressed", "true")


def test_a_sliver_does_not_block_saving(page, server):
    correct(server, [{"x": 0, "y": 0, "w": .5, "h": 1}, {"x": .995, "y": 0, "w": .005, "h": 1}])
    edit(page, server)
    page.get_by_role("button", name="Panel 1").focus()
    page.keyboard.press("ArrowRight")
    page.get_by_role("button", name="Save").click()
    expect(page.locator(".editor")).to_have_count(0)
    assert server.store.pages(row(server, "West 1")["id"])[0]["panels"][1] == {"x": .99, "y": 0, "w": .01, "h": 1}


def test_no_edits_while_saving(page, server):
    edit(page, server)
    delete_one(page)
    held = []
    page.route(re.compile(r"/panels\?version="), held.append)
    page.get_by_role("button", name="Save").click()
    wait_until(lambda: page.wait_for_timeout(20) or held)
    page.get_by_role("button", name="Panel 1").focus()
    page.keyboard.press("Delete")
    expect(page.locator("[data-box]")).to_have_count(3)
    held[0].continue_()
    expect(page.locator(".editor")).to_have_count(0)


def test_a_small_panel_moves_on_a_phone(page, server):
    correct(server, [{"x": .4, "y": .4, "w": .12, "h": .1}])
    page.set_viewport_size({"width": 375, "height": 812})
    s = edit(page, server)
    page.get_by_role("button", name="Panel 1").click()
    drag(page, s, (.445, .44), (.545, .54))
    assert boxes_now(page) == [[50, 50, 12, 10]]


def test_a_tapped_day_stays(page, server):
    server.store.add_reading("admin", row(server, "West 1")["id"], 1500, 12)
    page.goto(server.url + "/#/stats")
    day = page.locator(".year i.l2[data-day]")
    day.evaluate("""el => { for (const kind of ["pointerover", "pointerout", "pointerleave"])
        (kind === "pointerleave" ? el.parentElement : el).dispatchEvent(new PointerEvent(kind, { pointerType: "touch", bubbles: kind !== "pointerleave" })); }""")
    page.wait_for_timeout(100)
    expect(page.locator(".readout")).to_contain_text("25 min")


def test_close_after_the_next_volume_in_a_fresh_tab(page, server):
    fresh = page.context.new_page()
    fresh.goto(f"{server.url}/#/read/{row(server, 'West 1')['id']}")
    expect(fresh.locator(".where")).to_have_text("Page 1 of 3, panel 1 of 4")
    expect(fresh.locator(".reader")).to_be_focused()         # from here on it listens to the keys
    finish_reading(fresh)
    fresh.get_by_role("link", name="Read next").click()
    expect(fresh.locator(".reader")).to_have_attribute("aria-label", "West 2")
    listening(fresh)
    fresh.keyboard.press("Escape")
    expect(fresh.get_by_role("heading", name="West 2")).to_be_visible()


def test_sign_out(page, server):
    page.goto(server.url + "/#/settings/reading")
    page.get_by_role("button", name="Wood").click()
    assert page.evaluate("document.body.dataset.shelves") == "wood"
    page.get_by_role("link", name="Account", exact=True).click()
    page.get_by_role("button", name="Sign out").click()
    expect(page.get_by_role("dialog", name="Sign in")).to_be_visible()


def finish_reading(page):
    for _ in range(12):
        page.keyboard.press("ArrowRight")


def test_unsaved_place_is_kept_and_never_undoes_newer_reading(page, server):
    read(page, server, "West 1")
    page.route("**/place", lambda r: r.abort())
    for _ in range(5):
        page.keyboard.press("ArrowRight")
    expect(page.get_by_text("Place not saved yet")).to_be_visible()
    time.sleep(7)       # past the first retries: the next one is 8 seconds away
    page.keyboard.press("Escape")
    expect(page.locator(".reader")).to_have_count(0)
    read(page, server, "West 1")
    assert where(page) == "Page 2 of 3, panel 2 of 4"
    page.unroute("**/place")
    finish_reading(page)
    wait_until(lambda: row(server, "West 1")["finished"])
    page.keyboard.press("Escape")
    time.sleep(9)
    assert row(server, "West 1")["finished"]
    page.problems.clear()


def test_looking_back_from_the_end_keeps_the_comic_finished(page, server):
    read(page, server, "West 1")
    finish_reading(page)
    wait_until(lambda: row(server, "West 1")["finished"])
    page.keyboard.press("ArrowLeft")
    page.keyboard.press("ArrowLeft")
    assert where(page) == "Page 3 of 3, panel 3 of 4"
    page.keyboard.press("Escape")
    time.sleep(1)
    assert row(server, "West 1")["finished"]


def test_controls_by_keyboard(page, server):
    read(page, server, "West 1")
    page.keyboard.press("ArrowRight")
    expect(page.locator(".reader")).to_have_class(re.compile("hushed"))
    page.wait_for_timeout(400)          # the controls fade, and cannot take the focus back before that
    page.keyboard.press("Tab")
    page.keyboard.press("Enter")
    expect(page.get_by_role("button", name="Close")).to_be_focused()
    page.get_by_label("Page", exact=True).focus()
    page.keyboard.press("ArrowRight")
    assert where(page) == "Page 2 of 3, panel 1 of 4"
    time.sleep(3.5)
    expect(page.locator(".reader")).not_to_have_class(re.compile("hushed"))
    page.keyboard.press("m")
    expect(page.locator(".reader")).to_have_class(re.compile("hushed"))
    expect(page.get_by_role("status").filter(has_text="Page 2 of 3, panel 1 of 4")).to_have_count(1)


def test_controls_stay_while_in_use_from_the_start(page, server):
    read(page, server, "West 1")
    page.get_by_label("Page", exact=True).focus()
    time.sleep(3.5)
    expect(page.locator(".reader")).not_to_have_class(re.compile("hushed"))


def test_search_works_after_signing_in_again(page, server):
    page.goto(server.url + "/#/settings/account")
    page.get_by_role("button", name="Sign out").click()
    sign_in(page, "secret")
    expect(page.get_by_role("heading", name="Recently added")).to_be_visible()
    page.get_by_role("combobox", name="Search").fill("west")
    expect(page.get_by_role("option", name="West 1")).to_be_visible()


def test_unprocessed_page_gets_sharper_and_survives_rotation(page, server):
    page.set_viewport_size({"width": 390, "height": 844})
    read(page, server, "Waiting")
    page.mouse.move(380, 420)
    for _ in range(6):
        page.mouse.wheel(0, -200)
    expect(page.locator(".stage img")).not_to_have_attribute("src", re.compile(r"width=400\b"))
    page.set_viewport_size({"width": 844, "height": 390})
    time.sleep(.3)
    left, right = page.evaluate("(() => { const r = document.querySelector('.stage').getBoundingClientRect(); return [r.left, r.right]; })()")
    assert left < 422 < right


def test_failed_page_does_not_trap_the_reader(page, server):
    page.route("**/pages/1?*", lambda r: r.fulfill(status=422, json={"detail": "bad"}))
    read(page, server, "West 1")
    for _ in range(4):
        page.keyboard.press("ArrowRight")
    failed = page.get_by_role("alert")
    expect(failed).to_contain_text("Page 2 did not load")
    failed.get_by_role("button", name="Back").click()
    assert where(page) == "Page 1 of 3, panel 4 of 4"
    page.keyboard.press("ArrowRight")
    page.get_by_role("alert").get_by_role("button", name="Close").click()
    expect(page.locator(".reader")).to_have_count(0)
    page.problems.clear()


def test_read_from_beginning(page, server):
    key = row(server, "West 1")["id"]
    address = f"{server.url}/#/comic/{key}"
    page.goto(address)
    expect(page.get_by_role("link", name="Read", exact=True)).to_be_visible()
    expect(page.get_by_role("link", name="Read from beginning")).to_have_count(0)      # not started yet
    server.store.save_place("admin", key, 0, 0)
    page.reload()
    expect(page.get_by_role("link", name="Continue reading")).to_be_visible()
    expect(page.get_by_role("link", name="Read from beginning")).to_be_visible()       # the two go together, also on the first panel
    server.store.save_place("admin", key, 1, 2)
    page.reload()
    page.get_by_role("link", name="Read from beginning").click()
    where = page.locator(".where")
    expect(where).to_have_text("Page 1 of 3, panel 1 of 4")
    listening(page)
    page.keyboard.press("Escape")       # only a look: the place stays
    expect(page.get_by_role("link", name="Continue reading")).to_be_visible()
    assert (row(server, "West 1")["page"], row(server, "West 1")["panel"]) == (1, 2)
    page.get_by_role("link", name="Read from beginning").click()
    expect(where).to_have_text("Page 1 of 3, panel 1 of 4")
    listening(page)
    page.keyboard.press("ArrowRight")
    expect(where).to_have_text("Page 1 of 3, panel 2 of 4")
    wait_until(lambda: (row(server, "West 1")["page"], row(server, "West 1")["panel"]) == (0, 1))
    page.reload()                       # goes on, and not from the beginning again
    expect(where).to_have_text("Page 1 of 3, panel 2 of 4")
    listening(page)
    page.keyboard.press("Escape")
    expect(page.get_by_role("link", name="Continue reading")).to_be_visible()
    assert page.url == address


def test_whole_page_after_its_panels(page, server):
    page.goto(server.url + "/#/settings/reading")
    page.get_by_label("Show the whole page after its last panel").check()
    wait_until(lambda: server.store.user("admin")["whole_page"])
    read(page, server, "West 1")
    where = page.locator(".where")
    zoomed = page.locator(".stage").bounding_box()["height"]
    for _ in range(3):
        page.keyboard.press("ArrowRight")
    expect(where).to_have_text("Page 1 of 3, panel 4 of 4")
    page.keyboard.press("ArrowRight")
    expect(where).to_have_text("Page 1 of 3, whole page")
    box = page.locator(".stage").bounding_box()
    assert box["height"] < zoomed and abs(box["height"] - page.viewport_size["height"]) < 2
    wait_until(lambda: row(server, "West 1")["panel"] == 4)
    page.reload()
    expect(where).to_have_text("Page 1 of 3, whole page")
    listening(page)
    page.keyboard.press("ArrowRight")
    expect(where).to_have_text("Page 2 of 3, panel 1 of 4")
    page.keyboard.press("ArrowLeft")
    expect(where).to_have_text("Page 1 of 3, whole page")
    page.keyboard.press("ArrowLeft")
    expect(where).to_have_text("Page 1 of 3, panel 4 of 4")
    page.keyboard.press("Escape")
    page.goto(server.url + "/#/settings/reading")
    switch = page.get_by_label("Show the whole page after its last panel")
    expect(switch).to_be_checked()
    switch.uncheck()
    wait_until(lambda: not server.store.user("admin")["whole_page"])


def test_fixing_panels_on_the_whole_page_stays_there(page, server):
    server.store.save_preferences("admin", whole_page=True)
    server.store.save_place("admin", row(server, "West 1")["id"], 0, 4)
    page.reload()
    read(page, server, "West 1")
    where = page.locator(".where")
    expect(where).to_have_text("Page 1 of 3, whole page")
    fixer(page).click()
    page.get_by_role("button", name="Panel 4").click()
    page.get_by_role("button", name="Delete panel").click()
    page.get_by_role("button", name="Save").click()
    expect(page.locator(".editor")).to_have_count(0)
    expect(where).to_have_text("Page 1 of 3, whole page")
    page.keyboard.press("ArrowLeft")
    expect(where).to_have_text("Page 1 of 3, panel 3 of 3")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("m")
    fixer(page).click()
    page.get_by_role("button", name="Use the panels found").click()     # one more than now
    expect(page.locator(".editor")).to_have_count(0)
    expect(where).to_have_text("Page 1 of 3, whole page")


def test_finishing_with_the_whole_page(page, server):
    server.store.save_preferences("admin", whole_page=True)
    server.store.save_place("admin", row(server, "West 1")["id"], 2, 3)
    page.reload()
    read(page, server, "West 1")
    page.keyboard.press("ArrowRight")
    expect(page.locator(".where")).to_have_text("Page 3 of 3, whole page")
    page.keyboard.press("ArrowRight")
    expect(page.get_by_role("dialog", name="Finished")).to_be_visible()


def test_an_open_app_gets_the_new_one_after_an_update(page, server):
    version = {"now": "one"}
    page.route("**/api/health", lambda route: route.fulfill(json={"ok": True, "version": version["now"]}))
    page.goto(server.url + "/#/settings")
    expect(page.get_by_role("heading", name="Settings")).to_be_visible()
    page.evaluate("window.old = true")
    version["now"] = "two"
    with page.expect_event("load"):
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")      # back to the tab
    assert not page.evaluate("window.old")
    expect(page.get_by_role("heading", name="Settings")).to_be_visible()
    page.evaluate("window.old = true")
    read(page, server, "West 1")        # nothing reloads while reading, even when it is newer again
    version["now"] = "three"
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    page.wait_for_timeout(500)
    assert page.evaluate("window.old")


def test_an_address_opened_while_the_app_is_first_drawn(page, server):
    key = row(server, "West 1")["id"]
    page.goto(server.url + "/#/library")
    page.add_init_script("""new MutationObserver((_, seen) => {
        if (!document.querySelector("#app > *")) return;
        seen.disconnect();
        location.hash = "#/comic/KEY";
    }).observe(document, { childList: true, subtree: true })""".replace("KEY", key))
    page.reload()
    expect(page.get_by_role("heading", name="West 1")).to_be_visible()
