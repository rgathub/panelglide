"""The buttons on covers, and selecting comics."""
import io

import pytest
from PIL import Image
from screen import BESIDE, NEW, answered, button, cover, expect, let_in, make_kid, menu, more, point, row, shelf, sign_in, sign_out, soon, wait_until

pytestmark = pytest.mark.browser


def finished(server, title):
    return row(server, title)["finished"]


def test_the_buttons_come_when_pointing_at_a_cover(page, server):
    page.mouse.move(2, 400)      # it can be on a cover since the sign-in
    expect(button(page, "Edit Plain")).to_have_count(0)
    point(cover(shelf(page), "Plain"))
    for name in ("Read Plain", "Edit Plain", "More for Plain"):
        expect(button(page, name)).to_be_visible()
    expect(page.get_by_role("checkbox", name="Plain")).to_be_visible()
    page.mouse.move(2, 400)
    expect(button(page, "Edit Plain")).to_have_count(0)
    shelf(page).get_by_role("link", name="Plain").click(position=BESIDE)
    expect(page.get_by_role("heading", name="Plain")).to_be_visible()


def test_read_from_a_cover(page, server):
    point(cover(shelf(page), "Plain"))
    button(page, "Read Plain").click()
    expect(page.locator(".reader")).to_be_focused()
    assert soon(lambda: page.url.endswith(f"/#/read/{row(server, 'Plain')['id']}"))


def test_edit_from_a_shelf_steps_through_it_and_returns(page, server):
    page.set_viewport_size({"width": 800, "height": 500})
    line = shelf(page).locator(".row")
    line.evaluate("e => { e.scrollLeft = 120; }")
    page.wait_for_timeout(100)
    at = line.evaluate("e => e.scrollLeft")
    assert at > 0
    titles = shelf(page).get_by_role("link").evaluate_all("all => all.map((a) => a.title)")
    point(cover(shelf(page), titles[2]))
    button(page, f"Edit {titles[2]}").click()
    window = page.get_by_role("dialog", name="Edit details")
    expect(window.get_by_role("textbox", name="Title")).to_have_value(titles[2])
    window.get_by_role("button", name="Next comic").click()
    expect(window.get_by_role("textbox", name="Title")).to_have_value(titles[3])
    window.get_by_role("button", name="Close the window").click()
    expect(window).to_have_count(0)
    expect(line).to_be_visible()
    assert soon(lambda: line.evaluate("e => e.scrollLeft") == at)


def test_the_menu_marks_and_forgets(page, server):
    more(page, "Plain")
    expect(menu(page).get_by_role("link", name="Read from beginning")).to_have_count(0)      # not started
    button(page, "Mark as finished").click()
    expect(menu(page)).to_have_count(0)
    expect(shelf(page, "Read again")).to_be_visible()
    assert finished(server, "Plain")
    more(page, "Plain")
    expect(button(page, "Mark as finished")).to_have_count(0)
    button(page, "Mark as unread").click()
    expect(menu(page).get_by_text("This forgets your place.")).to_be_visible()
    assert finished(server, "Plain")
    button(page, "Mark as unread").click()
    expect(shelf(page, "Read again")).to_have_count(0)
    assert not finished(server, "Plain")


def test_the_menu_leads_to_the_page_of_the_title(page, server):
    """A cover in Continue reading opens the reader, so there is no other way from there."""
    key = row(server, "West 1")["id"]
    server.store.save_place("admin", key, 1, 0)
    page.reload()
    point(shelf(page, "Continue reading").locator(".holder"))
    button(page, "More for West 1").click()
    menu(page).get_by_role("link", name="Go to its page").click()
    expect(page.get_by_role("heading", name="West 1")).to_be_visible()
    assert page.url.endswith(f"/#/comic/{key}")
    expect(menu(page)).to_have_count(0)
    assert not page.evaluate("document.body.classList.contains('windowed')")
    page.go_back()
    expect(shelf(page, "Continue reading")).to_be_visible()


def test_the_menu_starts_again_collects_tags_and_matches(page, server):
    key = row(server, "West 1")["id"]
    server.store.save_place("admin", key, 1, 0)
    page.reload()
    line = shelf(page, "Continue reading")
    point(line.locator(".holder"))
    button(page, "More for West 1").click()
    expect(menu(page).get_by_role("link", name="Read from beginning")).to_have_attribute("href", f"#/read/{key}/start")
    button(page, "Collections").click()
    page.get_by_label("New collection").fill("Best")
    page.get_by_role("group", name="Collections").get_by_role("button", name="Create and add").click()
    expect(page.get_by_role("group", name="Collections").get_by_label("Best")).to_be_checked()
    button(page, "Tags").click()
    page.get_by_label("New tag").fill("Kid")
    page.get_by_role("group", name="Tags").get_by_role("button", name="Create and add").click()
    expect(page.get_by_role("group", name="Tags").get_by_label("Kid")).to_be_checked()
    button(page, "Match").click()
    expect(page.get_by_role("tab", name="Match")).to_have_attribute("aria-selected", "true")
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).to_have_count(0)


def test_the_menu_by_keyboard(page, server):
    server.store.save_place("admin", row(server, "Plain")["id"], 1, 0)
    page.reload()
    cover(shelf(page, "Continue reading"), "Plain").hover()      # the mouse can rest on the same comic on another shelf
    shelf(page).get_by_role("link", name="Plain").focus()
    for _ in range(4):
        page.keyboard.press("Tab")
    expect(shelf(page).get_by_role("button", name="More for Plain")).to_be_focused()
    page.keyboard.press("Enter")
    expect(menu(page)).to_be_visible()
    assert soon(lambda: page.evaluate("document.querySelector('.cover-menu').contains(document.activeElement)"))
    for _ in range(12):
        page.keyboard.press("Tab")
        assert page.evaluate("document.querySelector('.cover-menu').contains(document.activeElement)")
    page.keyboard.press("Escape")
    expect(menu(page)).to_have_count(0)
    expect(shelf(page).get_by_role("button", name="More for Plain")).to_be_focused()


def test_select_on_home(page, server):
    server.store.save_place("admin", row(server, "Plain")["id"], 1, 0)
    page.reload()
    point(cover(shelf(page), "Plain"))
    page.get_by_role("checkbox", name="Plain").first.click()
    status = page.locator(".selecting [role=status]")
    expect(status).to_have_text("1 selected")
    expect(shelf(page, "Continue reading").get_by_role("checkbox", name="Plain")).to_be_checked()        # the same comic
    cover(shelf(page), "East 1").click()       # ticks, does not open
    expect(status).to_have_text("2 selected")
    expect(page.get_by_role("heading", name="Recently added")).to_be_visible()
    button(page, "Mark as finished").click()
    expect(shelf(page, "Read again")).to_be_visible()
    wait_until(lambda: finished(server, "Plain") and finished(server, "East 1"))
    assert not finished(server, "West 1")
    page.keyboard.press("Escape")
    expect(page.locator(".selecting")).to_have_count(0)
    expect(page.get_by_role("checkbox")).to_have_count(0)


def test_shift_selects_what_is_between(page, server):
    page.goto(server.url + "/#/library")
    button(page, "Select").click()
    boxes = page.get_by_role("checkbox")
    expect(boxes).to_have_count(5)
    page.locator(".holder").nth(1).click()
    page.locator(".holder").nth(3).click(modifiers=["Shift"])
    assert boxes.evaluate_all("all => all.map((b) => b.checked)") == [False, True, True, True, False]
    boxes.nth(4).click(modifiers=["Shift"])
    assert boxes.evaluate_all("all => all.map((b) => b.checked)") == [False, True, True, True, True]


def test_several_into_a_collection_and_unread(page, server):
    for title in ("West 1", "Plain"):
        server.store.set_finished("admin", row(server, title)["id"], True)
    before = finished(server, "Plain")
    page.goto(server.url + "/#/library")
    button(page, "Select").click()
    for title in ("West 1", "Plain", "East 1"):
        page.get_by_role("checkbox", name=title).check()
    button(page, "Mark as finished").click()
    wait_until(lambda: finished(server, "East 1"))
    assert finished(server, "Plain") == before       # it was finished already
    button(page, "Collections").click()
    page.get_by_label("New collection").fill("Best")
    page.get_by_role("group", name="Collections").get_by_role("button", name="Create and add").click()
    expect(page.get_by_role("group", name="Collections").get_by_label("Best")).to_be_checked()
    assert len(server.store.collections({"id": "admin", "all_libraries": 1, "tag_access": "all"})[0]["comics"]) == 3
    button(page, "Mark as unread").click()
    expect(page.get_by_text("This forgets your place in 3 comics.")).to_be_visible()
    page.locator(".selecting .asking").get_by_role("button", name="Mark as unread").click()
    wait_until(lambda: not any(finished(server, t) for t in ("West 1", "Plain", "East 1")))


def test_the_buttons_on_the_other_pages(page, server):
    key = server.store.name_collection("admin", "Best")
    server.store.collect(key, row(server, "Plain")["id"], True)
    for name, title in (("library", "Plain"), ("series/west", "West 2"), ("authors/Author", "Plain"), (f"collections/{key}", "Plain")):
        page.goto(f"{server.url}/#/{name}")
        point(cover(page.locator("main"), title))
        expect(button(page, f"Edit {title}")).to_be_visible()
        expect(button(page, f"More for {title}")).to_be_visible()
        page.mouse.move(2, 400)
    button(page, "Arrange").click()
    page.locator(".movable").hover()
    expect(button(page, "Edit Plain")).to_have_count(0)


def test_someone_who_may_not_edit(page, server):
    make_kid(server, "West 1")
    sign_out(page, server)
    sign_in(page, NEW, "Kid")
    more(page, "West 1")
    expect(button(page, "Edit West 1")).to_have_count(0)
    for name in ("Match", "Tags"):
        expect(button(page, name)).to_have_count(0)
    expect(button(page, "Collections")).to_be_visible()
    page.keyboard.press("Escape")
    point(cover(shelf(page), "West 1"))
    page.get_by_role("checkbox", name="West 1").first.click()
    expect(button(page, "Mark as finished")).to_be_visible()
    for name in ("Edit details", "Tags"):
        expect(button(page, name)).to_have_count(0)


def test_on_a_phone(browser, server):
    context = browser.new_context(viewport={"width": 375, "height": 667}, has_touch=True, is_mobile=True, reduced_motion="reduce")
    page = context.new_page()
    let_in(context, server)
    page.goto(server.url)
    button(page, "More for Plain").first.tap()
    for name in ("Edit details", "Select"):
        expect(menu(page).get_by_role("button", name=name)).to_be_visible()
    expect(menu(page).get_by_role("link", name="Read", exact=True)).to_be_visible()
    button(page, "Close").tap()
    expect(menu(page)).to_have_count(0)
    expect(page.get_by_role("checkbox")).to_have_count(0)       # only while selecting
    # Press and hold, as a finger does
    touch = context.new_cdp_session(page)
    spot = cover(shelf(page), "Plain")
    spot.scroll_into_view_if_needed()
    b = spot.bounding_box()
    point = {"x": b["x"] + 40, "y": b["y"] + 60}
    touch.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [point]})
    page.wait_for_timeout(700)
    touch.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    expect(page.locator(".selecting [role=status]")).to_have_text("1 selected")
    page.wait_for_timeout(300)
    expect(page.locator(".selecting [role=status]")).to_have_text("1 selected")
    assert soon(lambda: page.evaluate("document.documentElement.scrollWidth") <= 375)
    button(page, "Done").tap()
    expect(page.locator(".selecting")).to_have_count(0)
    context.close()


def test_the_first_tap_opens_a_comic_on_a_laptop_with_a_touchscreen(browser, server):
    context = browser.new_context(viewport={"width": 1200, "height": 800}, has_touch=True, reduced_motion="reduce")
    page = context.new_page()
    page.add_init_script("const real = matchMedia; window.matchMedia = (q) => q === '(hover: none)' ? { matches: false } : real(q);")
    let_in(context, server)
    page.goto(server.url + "/#/library")
    page.get_by_role("link", name="Plain").tap()
    expect(page.get_by_role("heading", name="Plain")).to_be_visible()
    context.close()


def test_marking_twice_counts_once(page, server):
    page.goto(server.url + "/#/library")
    button(page, "Select").click()
    page.get_by_role("checkbox", name="Plain").check()
    page.route("**/api/comics?library=*", lambda route: (page.wait_for_timeout(800), route.continue_()))
    button(page, "Mark as finished").click()
    page.wait_for_timeout(300)
    button(page, "Mark as finished").click(force=True)
    expect(button(page, "Mark as unread")).to_be_enabled()
    page.unroute_all(behavior="wait")
    with server.store.db() as db:
        assert db.execute("SELECT count(*) FROM finishes").fetchone()[0] == 1


def test_the_question_goes_with_what_it_is_about(page, server):
    server.store.set_finished("admin", row(server, "Plain")["id"], True)
    page.goto(server.url + "/#/library")
    button(page, "Select").click()
    page.get_by_role("checkbox", name="Plain").check()
    page.get_by_role("checkbox", name="East 1").check()
    button(page, "Mark as unread").click()
    page.get_by_role("checkbox", name="Plain").uncheck()
    expect(button(page, "Mark as unread")).to_be_disabled()
    page.get_by_role("checkbox", name="Plain").check()
    expect(button(page, "Mark as unread")).to_be_enabled()
    expect(page.locator(".selecting .asking")).to_have_count(0)


def test_a_cover_that_goes_while_it_is_held(page, server):
    page.goto(server.url + "/#/library")
    spot = cover(page.locator("main"), "Plain")
    spot.dispatch_event("pointerdown", {"pointerType": "touch", "clientX": 200, "clientY": 200, "bubbles": True})
    page.evaluate("location.hash = '#/stats'")
    expect(page.locator(".holder")).to_have_count(0)
    page.wait_for_timeout(600)       # the page fixture fails on an error


def test_a_cover_that_goes_before_it_could_say_how_to_clean_up(page, server):
    # Preact runs effects only after painting, which a slow device does late
    page.add_init_script("""const later = window.setTimeout, paint = window.requestAnimationFrame;
        window.requestAnimationFrame = (f) => window.slow ? 0 : paint(f);
        window.setTimeout = (f, ms, ...a) => later(f, window.slow && (ms === 35 || ms === 100) ? 3000 : ms, ...a);""")
    page.goto(server.url + "/#/library")
    page.reload()
    expect(cover(page.locator("main"), "Plain")).to_be_visible()
    page.evaluate("location.hash = '#/stats'")
    expect(page.locator(".holder")).to_have_count(0)
    page.wait_for_timeout(200)
    page.evaluate("window.slow = true; location.hash = '#/library'")
    cover(page.locator("main"), "Plain").dispatch_event("pointerdown", {"pointerType": "touch", "clientX": 200, "clientY": 200, "bubbles": True})
    page.evaluate("location.hash = '#/stats'")
    expect(page.locator(".holder")).to_have_count(0)
    page.wait_for_timeout(600)       # the page fixture fails on an error


def test_the_menu_after_a_collection(page, server):
    key = server.store.name_collection("admin", "Best")
    page.goto(server.url + "/#/library")
    more(page, "Plain", page.locator("main"))
    button(page, "Collections").click()
    page.get_by_role("group", name="Collections").get_by_label("Best").press("Space")
    expect(button(page, "Collections (1)")).to_be_visible()
    page.keyboard.press("Escape")
    expect(menu(page)).to_have_count(0)
    page.goto(f"{server.url}/#/collections/{key}")
    more(page, "Plain", page.locator("main"))
    button(page, "Collections (1)").click()
    page.get_by_role("group", name="Collections").get_by_label("Best").click()       # it leaves the page
    expect(menu(page)).to_have_count(0)
    expect(page.get_by_text("Nothing here yet")).to_be_visible()
    answered(page)
    server.store.collect(key, row(server, "Plain")["id"], True)
    page.evaluate("location.hash = '#/'")
    expect(shelf(page)).to_be_visible()
    page.evaluate(f"location.hash = '#/collections/{key}'")
    expect(page.locator(".holder")).to_have_count(1)
    expect(menu(page)).to_have_count(0)


def test_a_selected_cover_is_marked_all_around(page, server):
    page.goto(server.url + "/#/library")
    button(page, "Select").click()
    page.get_by_role("checkbox", name="Plain").check()
    page.mouse.move(2, 400)
    b = cover(page.locator("main"), "Plain").locator(".cover").bounding_box()
    shot = page.screenshot(clip={"x": b["x"], "y": b["y"] + 100, "width": 3, "height": 3})
    assert Image.open(io.BytesIO(shot)).convert("RGB").getpixel((1, 1)) == (143, 208, 234)


@pytest.mark.parametrize("size", [(1280, 800), (1000, 700), (700, 700), (850, 340)], ids=str)
def test_the_arrows_are_beside_the_edit_window(page, server, size):
    page.set_viewport_size({"width": size[0], "height": size[1]})
    point(cover(shelf(page), "Plain"))
    button(page, "Edit Plain").click()
    window = page.locator(".edit-window")
    expect(window.locator(".which")).to_be_visible()       # it moves things a little when it comes
    w = window.bounding_box()
    left, right = (page.get_by_role("button", name=n).bounding_box() for n in ("Previous comic", "Next comic"))
    assert 0 <= left["x"] and left["x"] + left["width"] <= w["x"] - 6
    assert w["x"] + w["width"] <= right["x"] - 6 and right["x"] + right["width"] <= size[0]
    for b in (left, right):
        assert abs(b["y"] + b["height"] / 2 - size[1] / 2) < 2
    first = window.locator(".which").text_content()
    page.get_by_role("button", name="Next comic").click()
    expect(window.locator(".which")).not_to_have_text(first)
    page.get_by_role("button", name="Previous comic").click()
    expect(window.locator(".which")).to_have_text(first)
    # Still reached by keyboard, in both directions
    page.get_by_role("button", name="Close the window").focus()
    page.keyboard.press("Shift+Tab")
    expect(page.get_by_role("button", name="Next comic")).to_be_focused()
    page.keyboard.press("Tab")
    expect(page.get_by_role("button", name="Close the window")).to_be_focused()


@pytest.mark.parametrize("size", [(700, 700), (1000, 700), (850, 340)], ids=str)
def test_the_arrows_leave_the_window_free(page, server, size):
    """Beside a notch, and with a title that is longer than the window."""
    page.context.new_cdp_session(page).send("Emulation.setSafeAreaInsetsOverride", {"insets": {"left": 44, "right": 44}})
    page.set_viewport_size({"width": size[0], "height": size[1]})
    point(cover(shelf(page), "Plain"))
    button(page, "Edit Plain").click()
    title = page.locator(".edit-window .which")
    expect(title).to_be_visible()
    title.evaluate("(p) => { p.textContent = 'A long title '.repeat(30); }")
    w = page.locator(".edit-window").bounding_box()
    left, right = (page.get_by_role("button", name=n).bounding_box() for n in ("Previous comic", "Next comic"))
    assert 44 <= left["x"] and left["x"] + left["width"] <= w["x"] - 6
    assert w["x"] + w["width"] <= right["x"] - 6 and right["x"] + right["width"] <= size[0] - 44


def test_the_arrows_stay_in_the_bar_on_a_phone(page, server):
    page.set_viewport_size({"width": 390, "height": 780})
    point(cover(shelf(page), "Plain"))
    button(page, "Edit Plain").click()
    expect(page.locator(".edit-window .which")).to_be_visible()
    w = page.locator(".edit-window").bounding_box()
    assert w["width"] == 390       # there is no room beside it
    b, close = page.get_by_role("button", name="Next comic").bounding_box(), page.get_by_role("button", name="Close the window").bounding_box()
    assert abs(b["y"] - close["y"]) < 2 and b["x"] + b["width"] <= close["x"]
