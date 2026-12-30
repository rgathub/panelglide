"""The menus over the library: what is shown, and in which order."""
import pytest
from screen import button, cards, chips, edit, expect, let_in, row, row_of, show, shows, soon, sort

pytestmark = pytest.mark.browser


def inside(page, box):
    size = page.viewport_size
    return box["x"] >= 0 and box["y"] >= 0 and box["x"] + box["width"] <= size["width"] and box["y"] + box["height"] <= size["height"]


@pytest.mark.parametrize("width", [1440, 760])
def test_a_row_leads_to_a_menu_beside_it(page, server, width):
    page.set_viewport_size({"width": width, "height": 600})
    page.goto(server.url + "/#/library")
    button(page, "Show: All comics").click()
    main, tags = page.get_by_role("menu", name="Show"), page.get_by_role("menu", name="Tag")
    main.get_by_role("menuitem", name="Tag").hover()       # pointing is enough
    expect(tags).to_be_visible()
    main.get_by_role("menuitem", name="Age rating").hover()
    ages = page.get_by_role("menu", name="Age rating")
    expect(ages).to_be_visible()
    expect(tags).to_have_count(0)
    one, two = main.bounding_box(), page.locator(".drop-panel").last.bounding_box()
    assert soon(lambda: inside(page, one) and inside(page, two))
    assert two["x"] >= one["x"] + one["width"] - 2 or two["x"] + two["width"] <= one["x"] + 2
    main.get_by_role("menuitem", name="Tag").click()
    tags.get_by_role("menuitemcheckbox", name="Manga").click()
    expect(main).to_have_count(0)
    expect(button(page, "Show: Manga")).to_be_focused()
    shows(page, ["East 1"])
    # Another of its kind takes its place, and one of another kind is added
    show(page, "label:Comics")
    expect(chips(page).get_by_role("listitem")).to_have_text(["Comics×"])
    show(page, "show:not started")
    button(page, "Show: 2 filters").click()
    expect(main.get_by_role("menuitem", name="Tag")).to_contain_text("Comics")
    page.mouse.click(5, 590)
    expect(main).to_have_count(0)
    # Once more takes it off
    show(page, "label:Comics")
    expect(button(page, "Show: Not started")).to_be_visible()
    show(page, "")
    expect(button(page, "Show: All comics")).to_be_visible()
    expect(page.locator("main .card")).to_have_count(5)


def test_the_menu_with_the_keyboard(page, server):
    page.goto(server.url + "/#/library")
    button(page, "Show: All comics").focus()
    page.keyboard.press("ArrowDown")
    expect(page.get_by_role("menuitemcheckbox", name="All comics")).to_be_focused()
    page.keyboard.press("t")
    tag = page.get_by_role("menuitem", name="Tag")
    expect(tag).to_be_focused()
    page.keyboard.press("ArrowRight")
    expect(row_of(page, "label:Comics")).to_be_focused()
    page.keyboard.press("ArrowLeft")
    expect(tag).to_be_focused()
    page.keyboard.press("Enter")
    page.keyboard.press("End")
    expect(row_of(page, "label:Manga")).to_be_focused()
    page.keyboard.press("Escape")
    expect(tag).to_be_focused()
    page.keyboard.press("Escape")
    expect(page.get_by_role("menu")).to_have_count(0)
    expect(button(page, "Show: All comics")).to_be_focused()
    page.keyboard.press("Enter")
    page.keyboard.press("Tab")
    expect(page.get_by_role("menu")).to_have_count(0)
    expect(button(page, "Sort by: Title")).to_be_focused()


def test_on_a_phone_the_rows_take_the_place_of_the_menu(browser, server):
    context = browser.new_context(viewport={"width": 375, "height": 667}, has_touch=True, is_mobile=True)
    page = context.new_page()
    let_in(context, server)
    page.goto(server.url)
    page.goto(server.url + "/#/library")
    button(page, "Show: All comics").tap()
    main = page.get_by_role("menu", name="Show")
    assert soon(lambda: inside(page, main.bounding_box()))
    main.get_by_role("menuitem", name="Age rating").tap()
    expect(main).to_have_count(0)
    assert soon(lambda: inside(page, page.locator(".drop-panel").bounding_box()))
    button(page, "Back").tap()
    expect(main.get_by_role("menuitem", name="Age rating")).to_be_focused()
    main.get_by_role("menuitem", name="Tag").tap()
    row_of(page, "label:Manga").tap()
    expect(button(page, "Show: Manga")).to_be_visible()
    button(page, "Sort by: Title").tap()
    assert soon(lambda: inside(page, page.get_by_role("menu", name="Sort by").bounding_box()))
    assert soon(lambda: page.evaluate("document.documentElement.scrollWidth") <= 375)
    context.close()


def test_the_same_order_once_more_turns_it_round(page, server):
    page.goto(server.url + "/#/library")
    before = cards(page)
    sort(page, "title")
    expect(button(page, "Sorted high to low")).to_be_visible()
    shows(page, before[::-1])
    sort(page, "added")
    expect(button(page, "Sort by: Date added")).to_be_visible()
    button(page, "Sort by: Date added").click()
    expect(page.get_by_role("menuitemradio", name="Date added")).to_have_attribute("aria-checked", "true")


def test_genres_and_tags_as_the_files_have_them(page, server):
    edit(server, "West 1", genres=["War"])
    server.store.tag(server.store.save_tag("Kid"), [row(server, "East 1")["id"]], True)
    page.goto(server.url + "/#/library")
    button(page, "Show: All comics").click()
    page.get_by_role("menuitem", name="Genre").click()
    expect(page.get_by_role("menu", name="Genre").get_by_role("menuitemcheckbox")).to_have_text(["War"])
    page.get_by_role("menuitem", name="Tag").click()
    expect(page.get_by_role("menu", name="Tag").get_by_role("menuitemcheckbox")).to_have_text(["Comics", "Kid (your own)", "Manga", "No tag of your own"])
    row_of(page, "label:Comics").click()
    show(page, "genre:War")
    shows(page, ["West 1"])


def test_a_library_that_waits_for_its_scan_says_so(page, server):
    def first_scans(route):
        answer = route.fetch()
        found = answer.json()
        for n, one in enumerate(found["libraries"]):
            one.update(scanning=n < 2, in_line=n == 1)
        route.fulfill(response=answer, json=found)
    names = [one["name"] for one in server.store.libraries()]
    page.route("**/api/libraries", first_scans)
    page.route("**/api/status", first_scans)
    page.goto(server.url + "/#/settings/libraries")
    expect(page.get_by_text("Waiting for another library.")).to_be_visible()
    expect(page.get_by_text("Scanning", exact=True)).to_have_count(1)
    expect(page.get_by_text("Waiting", exact=True)).to_have_count(1)
    assert len(names) >= 2


def test_the_panel_finder_tells_finding_panels_from_looking_for_files(page, server):
    """Panels are found in a library while its folder waits to be looked through."""
    older, away = [0], [False]

    def busy(route):
        answer = route.fetch()
        found = answer.json()
        first, second = found["libraries"][:2]
        third = {**second, "id": "third", "name": "Third"}
        found["libraries"].append(third)
        first.update(scanning=True, in_line=False, running=True, counts={}, missing=0, later=0)
        third.update(scanning=False, in_line=False, running=True, counts={"queued": 635}, missing=0, later=0, older=older[0], away=away[0])
        second.update(scanning=True, in_line=True, running=True, counts={"done": 3, "queued": 631, "processing": 1}, missing=0, later=0)
        found["current"] = {"id": "x", "title": "Stray", "page_count": 202, "pages_done": 60, "library": second["id"]}
        route.fulfill(response=answer, json=found)
    page.route("**/api/comics", lambda route: route.fulfill(json=[]))
    page.route("**/api/status", busy)
    page.clock.install()
    page.goto(server.url + "/#/settings/panels")
    first, second, third = (page.get_by_role("group", name=name, exact=True) for name in (*(one["name"] for one in server.store.libraries()[:2]), "Third"))
    expect(second.get_by_text("3 of 635 comics done. Stray: page 60 of 202.")).to_be_visible()
    expect(second.get_by_text("New files are looked for after those of another library.")).to_be_visible()
    expect(first.get_by_text("Looking for new, changed and moved files.")).to_be_visible()
    expect(page.get_by_text("No comics yet.")).to_have_count(0)       # nobody knows yet
    for one, says in ((first, "Scanning"), (second, "Finding panels"), (third, "Waiting")):
        expect(one.get_by_role("button", name="Rescan")).to_have_text(says)
        expect(one.get_by_role("button", name="Rescan")).to_be_disabled()
    older[0] = 14       # others that only a Rescan takes
    page.clock.fast_forward(5000)
    expect(third.get_by_role("button", name="Rescan")).to_have_text("Rescan")
    expect(third.get_by_role("button", name="Rescan")).to_be_enabled()
    older[0] = 0
    page.clock.fast_forward(5000)
    expect(third.get_by_role("button", name="Rescan")).to_have_text("Waiting")
    away[0] = True      # nothing goes on while its folder is not there
    page.clock.fast_forward(5000)
    expect(third.get_by_role("button", name="Rescan")).to_have_text("Rescan")
    expect(third.get_by_role("button", name="Rescan")).to_be_enabled()


def test_a_library_with_all_panels_is_not_finished_while_files_are_looked_for(page, server):
    scanning = [True]
    def done(route):
        answer = route.fetch()
        found = answer.json()
        found["libraries"][0].update(scanning=scanning[0], in_line=False, running=True, counts={"done": 12}, missing=0, later=0)
        route.fulfill(response=answer, json=found)
    page.route("**/api/status", done)
    page.goto(server.url + "/#/settings/panels")
    row = page.get_by_role("group", name=server.store.libraries()[0]["name"], exact=True)
    expect(row.get_by_text("Looking for new, changed and moved files.")).to_be_visible()
    expect(row.get_by_text("12 of 12 comics done.")).to_be_visible()
    expect(row.get_by_text("Nothing left to do.")).to_have_count(0)
    scanning[0] = False
    expect(row.get_by_text("12 of 12 comics done. Nothing left to do.")).to_be_visible()


def test_escape_closes_the_menu_from_its_button(page, server):
    """Shift and Tab lead there from a box to type in."""
    page.goto(server.url + "/#/library")
    button(page, "Show: All comics").click()
    menu = page.get_by_role("menu", name="Show")
    expect(menu).to_be_visible()
    button(page, "Show: All comics").focus()
    expect(menu).to_be_visible()
    page.keyboard.press("Escape")
    expect(menu).to_have_count(0)
    expect(button(page, "Show: All comics")).to_be_focused()


def test_a_name_that_is_a_genre_and_a_tag_says_that_both_change(page, server):
    edit(server, "West 1", genres=["manga"])        # "Manga" is a tag in the file of East 1
    page.goto(server.url + "/#/settings/tags")
    said = page.get_by_text("There is a genre and a tag with this name. Both change.")
    files = page.get_by_role("region", name="From your files")
    button(files, "Remove Manga").click()
    expect(said).to_be_visible()
    button(files, "Cancel").click()
    button(files, "Rename Manga").click()
    expect(said).to_be_visible()
    button(files, "Cancel").click()
    button(files, "Rename Comics").click()
    expect(said).to_have_count(0)


def test_capitals_make_no_other_genre(page, server):
    edit(server, "West 1", genres=["War"])
    edit(server, "West 2", genres=["war"])
    edit(server, "East 1", genres=["war"])
    page.goto(server.url + "/#/library/genre/War")
    expect(page.get_by_role("heading", name="3 of 5 comics")).to_be_visible()
    button(page, "Show: War").click()
    row_of(page, "genre").click()
    expect(row_of(page, "genre:war")).to_have_attribute("aria-checked", "true")
    expect(row_of(page, "genre:War")).to_have_count(0)
    row_of(page, "genre:war").click()
    expect(page.get_by_role("heading", name="5 comics", exact=True)).to_be_visible()
