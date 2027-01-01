"""Smaller comforts in the reader: starting over, reading without saving, brightness, margins and keys."""
import io
import time

import pytest
from PIL import Image, ImageDraw
from screen import expect, listening, opened, read, row, seen, sign_in, soon, wait_until, where

pytestmark = pytest.mark.browser
DAY = 86_400


def stopped(server, title, page, days):
    """The place where someone stopped so many days ago."""
    key = row(server, title)["id"]
    server.store.save_place("admin", key, page, 0)
    with server.store.db() as db:
        db.execute("UPDATE progress SET updated=? WHERE comic_id=?", (time.time() - days * DAY, key))
    return key


def ask(page):
    return page.get_by_role("dialog", name="Start over?")


def tick(page, name):
    more = page.get_by_role("button", name="More", exact=True)
    if more.get_attribute("aria-expanded") != "true":
        more.click()
    return page.get_by_label(name)


def test_coming_back_after_a_long_time_asks_whether_to_start_over(page, server):
    key = stopped(server, "West 1", 2, 45)
    page.goto(f"{server.url}/#/read/{key}")
    expect(ask(page)).to_contain_text("You stopped on page 3 of 3, 6 weeks ago")
    page.keyboard.press("Enter")       # Continue has the focus
    expect(ask(page)).to_have_count(0)
    expect(page.locator(".where")).to_contain_text("Page 3 of 3")
    page.goto(server.url)
    page.goto(f"{server.url}/#/read/{key}")
    ask(page).get_by_role("button", name="Start over").click()
    expect(page.locator(".where")).to_contain_text("Page 1 of 3")
    listening(page)
    page.keyboard.press("ArrowRight")
    wait_until(lambda: (r := row(server, "West 1"))["page"] == 0 and r["panel"] == 1)
    page.reload()
    listening(page)
    expect(ask(page)).to_have_count(0)


def test_it_does_not_ask_sooner_or_when_that_is_switched_off(page, server):
    page.goto(f"{server.url}/#/read/{stopped(server, 'West 1', 2, 20)}")
    listening(page)
    expect(ask(page)).to_have_count(0)
    page.goto(server.url + "/#/settings/reading")
    page.get_by_label("Ask whether to start over").uncheck()
    wait_until(lambda: (server.store.own_settings("admin") or {}).get("ask") is False)
    page.goto(f"{server.url}/#/read/{stopped(server, 'West 2', 2, 90)}")
    listening(page)
    expect(ask(page)).to_have_count(0)


def test_a_book_asks_too(page, books):
    books.store.save_place("admin", books.key, 1, 5, share=.5)
    with books.store.db() as db:
        db.execute("UPDATE progress SET updated=? WHERE comic_id=?", (time.time() - 70 * DAY, books.key))
    page.goto(f"{books.url}/#/read/{books.key}")
    expect(ask(page)).to_contain_text("You stopped at 50%, 2 months ago")
    ask(page).get_by_role("button", name="Start over").click()
    wait_until(lambda: "The start" in seen(page))


def test_reading_without_saving(page, server):
    key = stopped(server, "West 1", 1, 1)
    before = tuple(row(server, "West 1"))
    page.goto(f"{server.url}/#/read/{key}")
    listening(page)
    tick(page, "Do not save this time").check()
    expect(page.get_by_text("Not saving", exact=True)).to_be_visible()
    for _ in range(9):
        page.get_by_role("button", name="Next", exact=True).click()
        if page.get_by_role("dialog", name="Finished").count():
            break
    page.evaluate(AT_ONCE, ["ArrowRight", "West 2"])
    page.get_by_role("link", name="Read next").click()        # stays so in the next one, from its first key on
    expect(page.get_by_role("region", name="West 2")).to_be_visible()
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(900)
    page.keyboard.press("Escape")
    page.wait_for_timeout(300)
    assert tuple(row(server, "West 1")) == before and row(server, "West 2")["page"] is None
    page.goto(f"{server.url}/#/read/{row(server, 'West 2')['id']}")
    listening(page)
    expect(page.get_by_text("Not saving", exact=True)).to_have_count(0)
    page.keyboard.press("ArrowRight")
    wait_until(lambda: row(server, "West 2")["panel"] == 1)


def test_what_was_read_without_saving_stays_unsaved_after_switching_it_off(page, server, books):
    stopped(server, "West 1", 0, 1)
    before = tuple(row(server, "West 1"))
    read(page, server, "West 1")
    tick(page, "Do not save this time").check()
    for _ in range(9):
        if "Page 3 of 3" in where(page):
            break
        page.get_by_role("button", name="Next", exact=True).click()
    expect(page.locator(".where")).to_contain_text("Page 3 of 3")
    tick(page, "Do not save this time").uncheck()
    page.get_by_role("button", name="Close", exact=True).click()
    page.wait_for_timeout(900)
    assert tuple(row(server, "West 1")) == before
    books.store.save_place("admin", books.key, 0, 0, share=0)
    opened(page, books)
    tick(page, "Do not save this time").check()
    page.keyboard.press("End")
    expect(page.locator(".text h1")).to_have_text("Notes")
    for _ in range(20):
        if "This is the " in seen(page):
            break
        page.keyboard.press("PageDown")
        page.wait_for_timeout(40)
    assert soon(lambda: "This is the " in seen(page))
    page.keyboard.press("m")        # turning a page hides the controls
    tick(page, "Do not save this time").uncheck()
    page.get_by_role("button", name="Close", exact=True).click()
    page.wait_for_timeout(900)
    with books.store.db() as db:
        now = db.execute("SELECT page, finished FROM progress WHERE comic_id=?", (books.key,)).fetchone()
    assert (now["page"], now["finished"]) == (0, None)


def test_brightness_is_kept_on_the_device(page, server, books):
    read(page, server, "West 1")
    def light():
        return page.locator(".dimmer").evaluate("e => Number(getComputedStyle(e).opacity)")
    assert light() == 0
    slider = tick(page, "Brightness")
    slider.focus()
    page.keyboard.press("Home")
    assert light() == .8
    expect(page.get_by_role("button", name="Close", exact=True)).to_be_visible()
    opened(page, books)
    assert light() == .8


def bordered(server):
    """Three pages with wide, white margins and a blue picture."""
    import zipfile
    folder = server.library.parent / "uploads"
    with zipfile.ZipFile(folder / "Wide margins.cbz", "w") as z:
        for i in range(3):
            im = Image.new("RGB", (900, 1200), "white")
            ImageDraw.Draw(im).rectangle((90, 180, 809, 1019), fill=(40, 80, 200 + i))
            out = io.BytesIO()
            im.save(out, "PNG")
            z.writestr(f"{i}.png", out.getvalue())
    from panelglide.scan import scan
    scan(server.store, server.folders, "uploads")


def white(page):
    """How many of the pixels from the top to the bottom, in the middle of the screen, are of the margins."""
    size = page.viewport_size
    im = Image.open(io.BytesIO(page.screenshot(clip={"x": size["width"] / 2, "y": 0, "width": 1, "height": size["height"]}))).convert("RGB")
    return sum(min(im.getpixel((0, y))) > 240 for y in range(im.height))


@pytest.mark.parametrize("view", ["Full page", "Two pages", "Scroll"])
def test_white_margins_can_be_trimmed(page, server, view):
    bordered(server)
    read(page, server, "Wide margins")
    page.get_by_role("button", name=view, exact=True).click()
    if view == "Two pages":
        page.get_by_role("button", name="Next", exact=True).click()
    tick(page, "Trim white margins")
    page.keyboard.press("m")
    page.wait_for_timeout(400)
    if view == "Scroll":
        before = page.locator(".sheet-of").first.bounding_box()["height"]
        page.keyboard.press("m")
        tick(page, "Trim white margins").check()
        wait_until(lambda: page.locator(".sheet-of").first.bounding_box()["height"] < before * .95)
    else:
        x = "document.querySelector('.cut').getBoundingClientRect()"
        ratio = f"(() => {{ const r = {x}; return r.width / r.height; }})()"
        assert soon(lambda: abs(page.evaluate(ratio) - .75) < .01)
        page.keyboard.press("m")
        tick(page, "Trim white margins").check()
        wait_until(lambda: page.evaluate(ratio) > .82)
    page.reload()
    listening(page)
    assert soon(lambda: tick(page, "Trim white margins").is_checked())


def test_panels_have_no_margins_to_trim(page, server):
    read(page, server, "West 1")
    expect(tick(page, "Trim white margins")).to_have_count(0)


def test_first_and_last_page_and_a_list_of_the_keys(page, server, books):
    read(page, server, "West 1")
    page.keyboard.press("End")
    expect(page.locator(".where")).to_contain_text("Page 3 of 3")
    page.keyboard.press("Home")
    expect(page.locator(".where")).to_contain_text("Page 1 of 3")
    page.keyboard.press("?")
    keys = page.get_by_role("dialog", name="Keys")
    expect(keys).to_contain_text("Add or remove a bookmark")
    page.keyboard.press("ArrowRight")       # not under it
    page.keyboard.press("Escape")
    expect(keys).to_have_count(0)
    expect(page.locator(".where")).to_contain_text("Page 1 of 3, panel 1")
    opened(page, books)
    page.keyboard.press("End")
    expect(page.locator(".text h1")).to_have_text("Notes")
    page.keyboard.press("Home")
    expect(page.locator(".text h1")).to_have_text("The start")
    page.get_by_role("button", name="More", exact=True).click()
    page.get_by_role("button", name="Keys", exact=True).click()
    expect(keys).to_contain_text("Search in the book")


@pytest.mark.parametrize("size", [(390, 780), (780, 390)])
def test_the_menu_fits_a_phone(page, books, size):
    page.set_viewport_size({"width": size[0], "height": size[1]})
    for key in (books.key, row(books, "West 1")["id"]):
        page.goto(f"{books.url}/#/read/{key}")
        listening(page)
        page.get_by_role("button", name="More", exact=True).click()
        box = page.get_by_role("group", name="More", exact=True).bounding_box()
        assert box["x"] >= 0 and box["y"] >= 0 and box["x"] + box["width"] <= size[0] and box["y"] + box["height"] <= size[1]
        assert soon(lambda: page.evaluate("document.documentElement.scrollWidth <= innerWidth"))


def test_the_controls_of_a_book_have_two_rows_on_a_phone(page, books):
    page.set_viewport_size({"width": 360, "height": 740})
    opened(page, books)
    assert soon(lambda: page.locator(".controls.lower").bounding_box()["height"] < 130)
    page.get_by_role("button", name="Next", exact=True).click()
    page.get_by_role("button", name="Back", exact=True).click()


AT_ONCE = """([key, title]) => { new MutationObserver((_, watch) => {
  if (!document.querySelector(`.reader[tabindex][aria-label="${title}"]`)) return;
  watch.disconnect();
  document.activeElement.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
}).observe(document, { childList: true, attributes: true, subtree: true }); }"""


@pytest.mark.parametrize("kind", ["comic", "book"])
def test_a_key_counts_from_the_moment_the_reader_shows(page, server, books, kind):
    url, key = (books.url, books.key) if kind == "book" else (server.url, row(server, "Plain")["id"])
    page.goto(url)
    page.evaluate(AT_ONCE, ["?", "A novel" if kind == "book" else "Plain"])
    page.evaluate("key => { location.hash = '#/read/' + key; }", key)
    expect(page.get_by_role("dialog", name="Keys")).to_be_visible()


def test_a_step_is_saved_from_the_moment_the_reader_shows(page, server):
    page.goto(server.url)
    page.evaluate(AT_ONCE, ["ArrowRight", "Plain"])
    page.evaluate("key => { location.hash = '#/read/' + key; }", row(server, "Plain")["id"])
    wait_until(lambda: row(server, "Plain")["panel"] == 1)


def around(page):
    """How dark it is around the panel, from 0 to 1, and how wide its line is on the screen."""
    return page.locator(".hole").evaluate("""(e) => { const s = getComputedStyle(e).boxShadow, scale = new DOMMatrix(getComputedStyle(e.parentElement).transform).a;
      const dark = s.match(/rgba?\\(13, 15, 18(?:, ([\\d.]+))?\\)/), line = parseFloat(s.match(/0px 0px 0px ([\\d.]+)px/)[1]);
      return [dark[1] === undefined ? 1 : Number(dark[1]), Math.round(line * scale)]; }""")


@pytest.mark.parametrize("width", [1440, 375])
def test_how_dark_it_is_around_the_panel(page, server, width):
    page.set_viewport_size({"width": width, "height": 800})
    read(page, server, "West 1")
    wait_until(lambda: around(page) == [.85, 0])
    slider = tick(page, "Dark around the panel")
    slider.focus()
    page.keyboard.press("End")
    wait_until(lambda: around(page) == [1, 0])
    page.keyboard.press("Home")
    wait_until(lambda: around(page) == [0, 2])        # else nothing would tell which panel it is
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    # Kept on the device, and only where there are panels
    page.reload()
    listening(page)
    page.keyboard.press("ArrowRight")
    wait_until(lambda: around(page) == [0, 2])
    page.keyboard.press("m")        # a step hides the controls
    page.get_by_role("button", name="Full page", exact=True).click()
    expect(tick(page, "Dark around the panel")).to_have_count(0)


def playing(page, server):
    """Auto-read, three times as fast, from the first panel. The test can move the clock."""
    page.clock.install()
    read(page, server, "West 1")
    tick(page, "Auto-read speed").focus()
    page.keyboard.press("End")
    page.get_by_role("button", name="Auto-read", exact=True).click()
    expect(page.locator(".reader.hushed")).to_have_count(1)


def stays(page, now):
    """Nothing goes on by itself, also not after longer than any step takes."""
    page.wait_for_timeout(200)      # a step that should not come would start to wait only now, and the clock must not move before that
    page.clock.fast_forward(12_500)
    page.wait_for_timeout(300)
    assert where(page) == now


@pytest.mark.parametrize("width", [1440, 375])
def test_auto_read_goes_on_until_a_tap(page, server, width):
    page.set_viewport_size({"width": width, "height": 800})
    playing(page, server)
    first = where(page)
    wait_until(lambda: where(page) != first, 8)
    # A tap at the side only pauses it, and shows the controls
    page.mouse.click(width * .9, 400)
    now = where(page)
    expect(page.get_by_role("button", name="Auto-read", exact=True)).to_be_visible()
    stays(page, now)


def test_auto_read_by_keyboard_ends_with_the_comic(page, server):
    playing(page, server)
    page.keyboard.press("p")
    expect(page.get_by_role("button", name="Auto-read", exact=True)).to_be_visible()
    page.keyboard.press("End")
    page.keyboard.press("p")
    expect(page.locator(".reader.hushed")).to_have_count(1)

    def ended():
        page.clock.fast_forward(4500)
        page.wait_for_timeout(300)
        return row(server, "West 1")["finished"]
    assert soon(ended, 20)
    expect(page.get_by_role("button", name="Auto-read", exact=True)).to_have_count(0)


def test_zooming_pauses_auto_read(page, server):
    playing(page, server)
    page.mouse.move(700, 400)
    page.mouse.wheel(0, -300)
    now = where(page)
    stays(page, now)


def test_auto_read_waits_for_the_page(page, server):
    held = []
    page.clock.install()
    read(page, server, "West 1")
    tick(page, "Auto-read speed").focus()
    page.keyboard.press("End")
    page.get_by_role("button", name="More", exact=True).click()
    page.locator(".reader").focus()
    page.set_viewport_size({"width": 2400, "height": 1300})     # so that the pages that were fetched ahead are not large enough
    page.route("**/pages/**", held.append)
    page.keyboard.press("End")
    expect(page.get_by_text("Loading page")).to_be_visible()
    now = where(page)
    page.keyboard.press("p")
    expect(page.locator(".reader.hushed")).to_have_count(1)
    stays(page, now)
    for route in held:
        route.continue_()
    page.unroute("**/pages/**")
    wait_until(lambda: where(page) != now or row(server, "West 1")["finished"], 8)


def test_auto_read_stops_at_a_page_that_does_not_load(page, server):
    page.clock.install()
    read(page, server, "West 1")
    page.keyboard.press("p")
    expect(page.locator(".reader.hushed")).to_have_count(1)
    page.set_viewport_size({"width": 2400, "height": 1300})
    page.route("**/pages/**", lambda route: route.abort())
    page.keyboard.press("End")
    expect(page.get_by_text("did not load")).to_be_visible()
    page.unroute("**/pages/**")
    page.get_by_role("button", name="Try again").click()
    expect(page.locator(".message")).to_have_count(0)
    now = where(page)
    stays(page, now)
    page.problems[:] = [p for p in page.problems if "ERR_FAILED" not in p]


def test_auto_read_does_not_start_on_a_page_that_did_not_load(page, server):
    page.clock.install()
    read(page, server, "West 1")
    page.keyboard.press("p")
    expect(page.locator(".reader.hushed")).to_have_count(1)
    page.set_viewport_size({"width": 2400, "height": 1300})
    page.route("**/pages/**", lambda route: route.abort())
    page.keyboard.press("End")
    expect(page.get_by_text("did not load")).to_be_visible()
    page.keyboard.press("p")
    page.wait_for_timeout(200)
    page.unroute("**/pages/**")
    page.get_by_role("button", name="Try again").click()
    expect(page.locator(".message")).to_have_count(0)
    stays(page, where(page))
    assert not row(server, "West 1")["finished"]
    page.problems[:] = [p for p in page.problems if "ERR_FAILED" not in p]


def test_auto_read_stops_behind_the_sign_in(page, server):
    playing(page, server)
    with server.store.db() as db:
        db.execute("DELETE FROM sessions")
    expect(page.get_by_role("button", name="Sign in")).to_be_visible(timeout=10_000)       # once a step is saved
    now = where(page)
    stays(page, now)
    page.problems[:] = [p for p in page.problems if "401" not in p]


def test_auto_read_does_not_go_on_after_signing_in_while_a_page_loads(page, server):
    held = []
    page.clock.install()
    read(page, server, "West 1")
    page.keyboard.press("p")
    expect(page.locator(".reader.hushed")).to_have_count(1)
    page.set_viewport_size({"width": 2400, "height": 1300})
    page.route("**/pages/**", held.append)
    page.keyboard.press("End")
    expect(page.get_by_text("Loading page")).to_be_visible()
    with server.store.db() as db:
        db.execute("DELETE FROM sessions")
    for route in held:
        route.continue_()
    page.unroute("**/pages/**")
    sign_in(page)
    expect(page.get_by_text("Loading page")).to_have_count(0)
    stays(page, where(page))
    assert not row(server, "West 1")["finished"]
    page.problems[:] = [p for p in page.problems if "401" not in p]


def test_the_top_of_the_reader_fits_with_longer_words(page, server):
    page.set_viewport_size({"width": 320, "height": 700})
    read(page, server, "West 1")
    fix = page.locator(".fixing .button")
    fix.evaluate("(b) => { b.textContent = 'Panels korrigieren'; }")        # as in German
    page.get_by_role("button", name="Close", exact=True).evaluate("(b) => { b.textContent = 'Schließen'; }")
    box = fix.bounding_box()
    assert box["x"] + box["width"] <= 320 and box["width"] > 100
    assert fix.evaluate("(b) => getComputedStyle(b).display") == "block"       # else its text is cut at both ends, without the dots
    play = page.get_by_role("button", name="Auto-read", exact=True).bounding_box()
    assert play["width"] >= 38 and play["x"] + play["width"] <= box["x"]


def controls(page):
    """They hide by themselves a while after the reader opened, unless M was pressed."""
    listening(page)
    page.keyboard.press("m")
    if page.locator(".reader.hushed").count():
        page.keyboard.press("m")
    expect(page.get_by_role("button", name="Close", exact=True)).to_be_visible()


def fills(page, wanted):
    return soon(lambda: page.evaluate("!!document.fullscreenElement") == wanted)


@pytest.mark.parametrize("kind", ["comic", "book"])
def test_full_screen(page, server, books, kind):
    if kind == "book":
        opened(page, books)
    else:
        read(page, server, "West 1")
    controls(page)
    button = page.get_by_role("button", name="Full screen", exact=True)
    expect(button).to_have_attribute("aria-pressed", "false")
    button.click()
    assert fills(page, True)
    expect(button).to_have_attribute("aria-pressed", "true")
    button.click()
    assert fills(page, False)
    page.keyboard.press("f")
    assert fills(page, True)
    page.keyboard.press("Escape")       # which leaves only this, not the reader
    assert fills(page, False)
    expect(page.locator(".reader")).to_be_visible()
    page.keyboard.press("f")
    assert fills(page, True)
    page.evaluate("location.hash = '#/'")
    expect(page.locator(".reader")).to_have_count(0)
    assert fills(page, False)


def test_full_screen_on_a_narrow_phone_is_in_the_menu(page, server, books):
    page.set_viewport_size({"width": 360, "height": 740})
    for app, title in ((server, "West 1"), (books, None)):
        read(page, app, title) if title else opened(page, app)
        controls(page)
        button = page.get_by_role("button", name="Full screen", exact=True)
        expect(button).to_have_count(0)
        page.get_by_role("button", name="More", exact=True).click()
        expect(button).to_have_count(1)
        button.click()
        assert fills(page, True)
        page.keyboard.press("f")
        assert fills(page, False)


@pytest.mark.parametrize("kind", ["comic", "book"])
def test_one_reads_on_after_pressing_the_button(page, server, books, kind):
    if kind == "book":
        opened(page, books)
    else:
        read(page, server, "West 1")
    controls(page)
    page.get_by_role("button", name="Full screen", exact=True).click()
    assert fills(page, True)
    page.wait_for_timeout(300)          # the pages of a book are laid out again for the new size
    before = page.locator(".where").inner_text()
    page.keyboard.press("Space")
    expect(page.locator(".where")).not_to_have_text(before)
    assert fills(page, True)


@pytest.mark.parametrize("status", [404, 500])
def test_full_screen_ends_when_the_next_comic_does_not_open(page, server, status):
    read(page, server, "West 1")
    page.keyboard.press("f")
    assert fills(page, True)
    key = row(server, "Plain")["id"]
    page.route(f"**/api/comics/{key}", lambda route: route.fulfill(status=status, json={"detail": "no"}))
    page.evaluate("key => location.replace('#/read/' + key)", key)       # as Read next does, so that Close does not lead back to the one before
    page.get_by_role("link", name="Home", exact=True).click() if status == 404 else page.get_by_role("button", name="Close", exact=True).click()
    expect(page.locator(".reader")).to_have_count(0)
    assert fills(page, False)
    page.problems.clear()


@pytest.mark.parametrize("width", [641, 667, 700, 760])
def test_the_button_stays_on_the_screen_beside_long_words(page, server, width):
    page.set_viewport_size({"width": width, "height": 480})
    read(page, server, "West 1")
    controls(page)
    page.locator(".fixing").evaluate("(s) => { const b = s.querySelector('.button'); b.textContent = 'Panels auf Seite 2 korrigieren'; s.append(b.cloneNode(true)); }")
    page.get_by_role("button", name="Close", exact=True).evaluate("(b) => { b.textContent = 'Schließen'; }")
    box = page.get_by_role("button", name="Full screen", exact=True).bounding_box()
    assert box["x"] + box["width"] <= width and box["width"] >= 38


def test_full_screen_stays_for_the_next_comic(page, server):
    read(page, server, "West 1")
    page.keyboard.press("f")
    assert fills(page, True)
    page.evaluate("key => { location.hash = '#/read/' + key; }", row(server, "Plain")["id"])
    expect(page.get_by_role("region", name="Plain")).to_be_visible()
    page.wait_for_timeout(200)
    assert fills(page, True)


def test_no_button_where_the_browser_cannot_fill_the_screen(page, server):
    """As on an iPhone."""
    page.add_init_script("Object.defineProperty(Document.prototype, 'fullscreenEnabled', { get: () => false })")
    page.reload()
    read(page, server, "West 1")
    controls(page)
    expect(page.get_by_role("button", name="Full screen", exact=True)).to_have_count(0)
    page.get_by_role("button", name="More", exact=True).click()
    page.get_by_role("button", name="Keys", exact=True).click()
    expect(page.get_by_role("dialog", name="Keys")).not_to_contain_text("Full screen")
