"""Editing details, in a real browser. The server fixture also checks that the comics folder did not change."""
import re

import pytest
from panelglide.details import change
from test_reader import BESIDE, add_comic, browser, page, row, server, sign_in  # noqa: F401 (fixtures)
from test_users import NEW, make_kid, sign_out

sync_api = pytest.importorskip("playwright.sync_api")
expect = sync_api.expect
pytestmark = pytest.mark.browser
SAVE = re.compile(r"^(Save and close|Save \d+ comics?)$")      # and leave


def details(server, title):
    return server.store.details(row(server, title)["id"])[0]


def for_all(page, column, value):
    page.get_by_label(f"{column} for all").fill(value)
    page.get_by_role("button", name=f"Apply {column.lower()} to all").click()


def box(page, name):
    return page.locator(f'input[aria-label="{name}"]')


def open_form(page, server, title):
    key = row(server, title)["id"]
    page.goto(f"{server.url}/#/comic/{key}")
    page.get_by_role("link", name="Edit details").click()
    expect(box(page, "Title")).to_be_visible()      # its details are there
    return key


def test_one_comic(page, server):
    key = open_form(page, server, "West 1")
    box(page, "Title").fill("Wild West")
    box(page, "Number in the series").fill("1.05")
    genres = page.get_by_role("group", name="Genres")
    genres.get_by_role("button", name="Remove Comics").click()
    genres.get_by_label("Add a genre").fill("Western, Dust")
    genres.get_by_label("Add a genre").press("Enter")
    expect(genres.locator("li")).to_have_count(2)
    genres.get_by_label("Add a genre").fill("Left in the box")
    box(page, "Year").fill("99999")
    page.get_by_role("button", name=SAVE).click()
    expect(page.get_by_role("heading", name="Edit details")).to_be_visible()    # the browser says why beside the field
    box(page, "Year").fill("1950")
    page.get_by_role("button", name=SAVE).click()
    expect(page.get_by_role("heading", name="Wild West")).to_be_visible()
    expect(page.get_by_text("Press, 1950")).to_be_visible()
    values, found = server.store.details(key)
    assert values["genres"] == ["Western", "Dust", "Left in the box"] and values["series_index"] == 1.05
    assert values["authors"] == ["Zoë Kravić"] and set(found) == {"title", "genres", "year", "series_index"}

    page.get_by_role("link", name="Edit details").click()
    title = page.get_by_role("group", name="Title")
    expect(title.get_by_text("Corrected. Found: West 1")).to_be_visible()
    title.get_by_role("button", name="Use the found title").click()
    expect(box(page, "Title")).to_have_value("West 1")
    page.get_by_role("button", name=SAVE).click()
    expect(page.get_by_role("heading", name="West 1")).to_be_visible()
    page.get_by_role("link", name="Edit details").click()
    page.get_by_role("button", name="Use all found details").click()
    page.get_by_role("button", name=SAVE).click()
    expect(window(page)).to_have_count(0)     # the form is gone, so it is saved
    expect(page.get_by_text("1950")).to_have_count(0)
    assert server.store.details(key)[1] == {}


def test_unsaved_changes_ask_before_they_are_lost(page, server):
    key = open_form(page, server, "West 1")
    here = page.url
    box(page, "Title").fill("Half")
    page.keyboard.press("Escape")
    ask = page.get_by_role("alertdialog")
    ask.get_by_role("button", name="Keep editing").click()
    assert page.url == here
    expect(box(page, "Title")).to_have_value("Half")
    page.go_back()
    expect(ask).to_be_visible()
    ask.get_by_role("button", name="Keep editing").click()
    expect(box(page, "Title")).to_have_value("Half")
    page.go_back()
    ask.get_by_role("button", name="Leave without saving").click()
    expect(page.get_by_role("heading", name="West 1")).to_be_visible()
    assert details(server, "West 1")["title"] == "West 1"
    page.goto(f"{server.url}/#/comic/{key}")
    page.get_by_role("link", name="Edit details").click()
    expect(box(page, "Title")).to_have_value("West 1")
    page.get_by_role("button", name="Close the window").click()       # nothing to ask
    expect(window(page)).to_have_count(0)


def test_a_failed_save_keeps_the_form(page, server):
    key = open_form(page, server, "West 1")
    box(page, "Publisher").fill("Mine")
    page.route("**/details", lambda r: r.abort() if r.request.method == "PUT" else r.continue_())
    page.get_by_role("button", name=SAVE).click()
    expect(page.get_by_role("alert")).to_be_visible()
    page.unroute("**/details")
    page.get_by_role("button", name="Try again").click()
    expect(page.get_by_role("alert")).to_have_count(0)
    expect(page.get_by_role("button", name="Save", exact=True)).to_be_enabled()
    page.wait_for_timeout(300)
    assert server.store.details(key)[0]["publisher"] == "Mine"
    page.problems.clear()       # the browser logs the lost request


def test_a_page_as_the_cover(page, server):
    key = open_form(page, server, "West 1")
    page.get_by_role("tab", name="Cover").click()
    page.get_by_role("button", name="Choose a page").click()
    page.get_by_label("Page 2").check()
    expect(page.get_by_role("group", name="Cover").get_by_text("Page 2.")).to_be_visible()
    page.get_by_role("button", name=SAVE).click()
    expect(window(page)).to_have_count(0)
    expect(page.locator(".item .cover .front")).to_have_attribute("src", f"/api/comics/{key}/cover?width=800&v=" + page.evaluate(
        f"fetch('/api/comics/{key}').then(r => r.json()).then(c => c.cover_version)"))
    assert server.store.comic(key)["cover_page"] == 1


def test_rename_and_number_a_series(page, server):
    page.goto(server.url + "/#/series")
    page.get_by_role("link", name="West").click()
    page.get_by_role("button", name="Edit details").click()
    expect(page.get_by_role("heading", name="Edit details of 2 comics")).to_be_visible()
    expect(page.get_by_text("Nothing changes yet")).to_be_visible()
    for_all(page, "Series", "Out West")
    page.get_by_label("Number from").fill("5")
    page.get_by_role("button", name="Number them in this order").click()
    expect(box(page, "Series of West 2")).to_have_value("Out West")
    expect(box(page, "Number of West 1")).to_have_value("5")
    expect(box(page, "Number of West 2")).to_have_value("6")
    expect(page.get_by_text("2 comics change")).to_be_visible()
    page.reload()               # the choice survives, the form does not
    expect(box(page, "Number of West 2")).to_have_value("2")
    for_all(page, "Series", "Out West")
    page.get_by_role("button", name="Save 2 comics").click()
    expect(page.get_by_role("heading", name="Out West, 2 volumes")).to_be_visible()
    assert page.url.endswith("/#/series/out%20west")
    assert [details(server, t)["series_index"] for t in ("West 1", "West 2")] == [1, 2]


def test_a_selection_at_phone_width(page, server):
    page.set_viewport_size({"width": 375, "height": 667})
    page.goto(server.url + "/#/library")
    page.get_by_role("button", name="Select").click()
    page.get_by_role("checkbox", name="East 1").check()
    page.get_by_role("checkbox", name="West 2").check()
    page.get_by_role("button", name="Edit details").click()
    page.get_by_label("How to change genres").select_option("Add")
    for_all(page, "Genres", "Shared")
    expect(box(page, "Genres of East 1")).to_have_value("Manga, Shared")
    expect(page.get_by_text("2 comics change")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")      # the grid scrolls on its own
    page.get_by_role("button", name="Save 2 comics").click()
    expect(page.get_by_role("button", name="Select")).to_be_visible()
    assert details(server, "East 1")["genres"] == ["Manga", "Shared"] and details(server, "West 2")["genres"] == ["Comics", "Shared"]
    assert details(server, "West 1")["genres"] == ["Comics"]


def test_an_editor_with_limited_access(page, server):
    make_kid(server, "West 1", edit=True)
    sign_out(page, server)
    sign_in(page, NEW, "Kid")
    expect(page.get_by_role("heading", name="Recently added")).to_be_visible()
    page.goto(server.url + "/#/series/west")
    page.get_by_role("button", name="Edit details").click()
    expect(page.get_by_role("heading", name="Edit details of 1 comic")).to_be_visible()
    assert "West 2" not in page.content() and "East" not in page.content()
    for_all(page, "Publisher", "Kid press")
    page.get_by_role("button", name="Save 1 comic").click()
    expect(page.get_by_role("heading", name="West, 1 volume")).to_be_visible()
    assert [details(server, t)["publisher"] for t in ("West 1", "West 2")] == ["Kid press", "Press"]
    page.goto(server.url + "/#/library")
    page.get_by_role("button", name="Select").click()
    expect(page.locator(".selecting")).to_be_visible()
    expect(page.get_by_role("button", name="Tags")).to_have_count(0)


def test_someone_else_signing_in_over_unsaved_changes(page, server):
    make_kid(server, "West 1")
    open_form(page, server, "West 1")
    box(page, "Title").fill("Half")
    page.wait_for_load_state("networkidle")      # so that only saving finds out
    with server.store.db() as db:
        db.execute("DELETE FROM sessions")
    page.get_by_role("button", name=SAVE).click()
    sign_in(page, NEW, "Kid")
    expect(page.get_by_role("heading", name="Recently added")).to_be_visible()
    assert details(server, "West 1")["title"] == "West 1"


def test_saving_in_a_tab_that_started_with_the_form(page, server):
    key = row(server, "West 1")["id"]
    tab = page.context.new_page()
    tab.goto(f"{server.url}/#/edit/{key}")
    expect(tab.get_by_role("button", name="Next comic")).to_have_count(0)        # no list to step through
    box(tab, "Title").fill("New name")
    tab.get_by_role("button", name=SAVE).click()
    expect(tab.get_by_role("heading", name="New name")).to_be_visible()          # the comic, as there was no page before


def test_back_after_saving_does_not_show_the_form(page, server):
    page.goto(server.url + "/#/library")
    key = open_form(page, server, "West 1")
    box(page, "Title").fill("New name")
    page.keyboard.press("Escape")
    page.get_by_role("alertdialog").get_by_role("button", name="Keep editing").click()
    page.get_by_role("button", name=SAVE).click()
    expect(page.get_by_role("heading", name="New name")).to_be_visible()
    page.get_by_role("link", name="Edit details").click()
    page.get_by_role("button", name="Close the window").click()
    expect(page.get_by_role("heading", name="New name")).to_be_visible()
    assert page.url.endswith(key)


def test_leaving_while_it_is_being_saved(page, server):
    open_form(page, server, "West 1")
    box(page, "Title").fill("Slow")
    page.evaluate("""() => { const real = window.fetch; window.fetch = async (url, o) => {
        if (o?.method === "PUT") await new Promise((r) => setTimeout(r, 1500));
        return real(url, o); }; }""")
    page.get_by_role("button", name=SAVE).click()
    page.go_back()
    page.get_by_role("alertdialog").get_by_role("button", name="Leave").click()
    expect(page.get_by_role("heading", name="West 1")).to_be_visible()
    here = page.url
    page.wait_for_timeout(2000)
    assert page.url == here and details(server, "Slow")["title"] == "Slow"


def test_typing_on_while_it_asks(page, server):
    open_form(page, server, "West 1")
    box(page, "Title").fill("Half")
    page.keyboard.press("Escape")
    ask = page.get_by_role("alertdialog")
    expect(ask.get_by_role("button", name="Keep editing")).to_be_focused()
    box(page, "Publisher").click()
    page.keyboard.press("Control+a")
    page.keyboard.type("abc def")
    expect(box(page, "Publisher")).to_have_value("abc def")
    expect(ask).to_be_visible()


def test_an_odd_number_that_was_found_does_not_block_the_rest(page, server):
    with server.store.db() as db:
        db.execute("UPDATE comics SET series_index=20240131 WHERE title='West 1'")
    key = open_form(page, server, "West 1")
    box(page, "Publisher").fill("Mine")
    page.get_by_role("button", name=SAVE).click()
    expect(page.get_by_text("Mine")).to_be_visible()
    assert server.store.details(key)[0]["series_index"] == 20240131


def test_enter_in_an_empty_box_saves_nothing(page, server):
    page.goto(server.url + "/#/series/west")
    page.get_by_role("button", name="Edit details").click()
    page.get_by_label("Genres for all").press("Enter")        # applies the empty box, and does not save
    expect(box(page, "Genres of West 1")).to_have_value("")
    expect(page.get_by_text("2 comics change")).to_be_visible()
    page.wait_for_timeout(300)
    assert details(server, "West 1")["genres"] == ["Comics"]
    expect(page.get_by_role("button", name="Save 2 comics")).to_be_visible()


def test_a_refused_year_is_forgotten_once_it_is_changed(page, server):
    open_form(page, server, "West 1")
    page.evaluate("document.querySelector('form.profile').noValidate = true")
    box(page, "Year").fill("99999")
    page.get_by_role("button", name=SAVE).click()
    said = page.get_by_role("group", name="Year").get_by_role("alert")
    expect(said).to_contain_text("between 1000 and 9999")
    box(page, "Year").fill("1999")
    expect(said).to_have_count(0)
    page.problems.clear()       # the browser logs the refusal


def test_a_long_list_of_genres_is_pasted_whole(page, server):
    key = open_form(page, server, "West 1")
    many = [f"Genre number {n}" for n in range(40)]
    field = page.get_by_role("group", name="Genres").get_by_label("Add a genre")
    field.focus()
    page.evaluate("text => navigator.clipboard && document.execCommand('insertText', false, text)", ", ".join(many))
    page.get_by_role("button", name=SAVE).click()
    expect(window(page)).to_have_count(0)
    assert server.store.details(key)[0]["genres"] == ["Comics", *many]


def test_removing_names_keeps_the_keyboard_there(page, server):
    open_form(page, server, "West 1")
    genres = page.get_by_role("group", name="Genres")
    genres.get_by_label("Add a genre").fill("B, C")
    genres.get_by_label("Add a genre").press("Enter")
    genres.get_by_role("button", name="Remove B").click()
    expect(genres.get_by_role("button", name="Remove C", exact=True)).to_be_focused()
    page.keyboard.press("Enter")
    expect(genres.get_by_role("button", name="Remove Comics")).to_be_focused()
    page.keyboard.press("Enter")
    expect(genres.get_by_label("Add a genre")).to_be_focused()


def test_the_found_cover_is_the_one_there_is_now(page, server):
    key = open_form(page, server, "West 1")
    page.get_by_role("tab", name="Cover").click()
    page.get_by_role("button", name="Choose a page").click()
    found = page.locator(".page", has_text="Found").locator("img")
    first = found.get_attribute("src")
    page.get_by_role("button", name="Close the window").click()
    page.get_by_role("link", name="Edit details").click()
    page.get_by_role("tab", name="Cover").click()
    page.get_by_role("button", name="Choose a page").click()
    expect(found).to_have_attribute("src", re.compile(f"^/api/comics/{key}/cover.*found=true"))
    assert found.get_attribute("src") != first      # else the browser would show the one it kept


def test_a_long_title_without_spaces_on_a_phone(page, server):
    key, long = row(server, "West 1")["id"], "Longtitle" * 30
    with server.store.db() as db:
        db.execute("UPDATE comics SET title=?, series=?, publisher=? WHERE id=?", (long, long + "s", long, key))
        db.execute("UPDATE comic_authors SET name=? WHERE comic_id=?", (long, key))
        db.execute("UPDATE comic_tags SET tag=? WHERE comic_id=?", (long, key))
    page.set_viewport_size({"width": 375, "height": 667})
    page.reload()

    def fits(where):
        page.wait_for_load_state("networkidle")
        assert page.evaluate("document.documentElement.scrollWidth") <= 375, where
    for place in ("", "library", "series", f"series/{long.lower()}s", "authors", f"authors/{long}", "stats", f"comic/{key}"):
        page.goto(f"{server.url}/#/{place}")
        expect(page.locator("main :is(h1, h2)").first).to_be_visible()
        fits(place)
    page.get_by_role("button", name="Delete").click()
    expect(page.get_by_text("to the trash. You can put")).to_be_visible()
    fits("deleting")
    page.get_by_role("link", name="Edit details").click()
    expect(page.get_by_role("heading", name="Edit details")).to_be_visible()
    fits("the form")
    page.goto(f"{server.url}/#/series/{long.lower()}s")
    page.get_by_role("button", name="Edit details").click()
    expect(page.get_by_role("heading", name="Edit details of 1 comic")).to_be_visible()
    for_all(page, "Publisher", long + "x")
    fits("the form for several")
    page.problems.clear()       # its file is not in that library, so there is no cover


def test_the_comic_page_says_what_each_creator_did(page, server):
    key = row(server, "West 1")["id"]
    with server.store.db() as db:
        db.executemany("INSERT INTO comic_roles VALUES (?,?,?)", [(key, "Zoë Kravić", "Writer"), (key, "Zoë Kravić", "Penciller")])
    page.goto(f"{server.url}/#/comic/{key}")
    credits = page.locator("dl.credits")
    expect(credits).to_contain_text("Writer")
    expect(credits).to_contain_text("Pencils")
    expect(credits.get_by_role("link", name="Zoë Kravić")).to_have_count(2)
    expect(page.get_by_text("by Zoë Kravić")).to_have_count(0)
    with server.store.db() as db:
        db.execute("DELETE FROM comic_roles")


def window(page):
    return page.get_by_role("dialog", name="Edit details")


def test_the_window_steps_through_the_library(page, server):
    page.goto(f"{server.url}/#/library")
    page.get_by_role("link", name="West 1").first.click(position=BESIDE)
    page.get_by_role("link", name="Edit details").click()
    edit = window(page)
    expect(edit).to_be_visible()
    expect(page.locator(".pagecover, .item").first).to_be_attached()       # the page it came from stays beneath
    expect(box(page, "Title")).to_have_value("West 1")
    edit.get_by_role("button", name="Next comic").click()
    expect(box(page, "Title")).not_to_have_value("West 1")
    edit.get_by_role("button", name="Previous comic").click()
    expect(box(page, "Title")).to_have_value("West 1")
    box(page, "Title").fill("Changed")
    edit.get_by_role("button", name="Next comic").click()
    page.get_by_role("alertdialog", name="Leave without saving?").get_by_role("button", name="Keep editing").click()
    expect(box(page, "Title")).to_have_value("Changed")
    edit.get_by_role("button", name="Save", exact=True).click()
    expect(edit.locator(".which")).to_have_text("Changed")                 # saved, and still open
    expect(box(page, "Title")).to_have_value("Changed")
    box(page, "Title").fill("West 1")
    edit.get_by_role("button", name="Save and close").click()
    expect(edit).to_have_count(0)
    expect(page.get_by_role("heading", name="West 1")).to_be_visible()


def test_a_comic_gone_from_the_list_says_so(page, server):
    key = row(server, "West 1")["id"]
    page.goto(f"{server.url}/#/library")
    page.get_by_role("link", name="West 1").first.click(position=BESIDE)
    page.get_by_role("link", name="Edit details").click()
    edit = window(page)
    edit.get_by_role("button", name="Next comic").click()
    following = page.url.rsplit("/", 1)[1]
    edit.get_by_role("button", name="Previous comic").click()
    with server.store.db() as db:
        before = db.execute("SELECT library FROM comics WHERE id=?", (following,)).fetchone()[0]
        db.execute("UPDATE comics SET missing=2 WHERE id=?", (following,))
    edit.get_by_role("button", name="Next comic").click()
    expect(edit.get_by_text("This comic is not available")).to_be_visible()
    edit.get_by_role("button", name="Previous comic").click()
    expect(box(page, "Title")).to_have_value("West 1")
    with server.store.db() as db:
        db.execute("UPDATE comics SET missing=0, library=? WHERE id=?", (before, following))
    assert key
    page.problems.clear()       # the browser logs the comic that was not found


def test_escape_closes_and_asks_first_when_changed(page, server):
    open_form(page, server, "West 1")
    box(page, "Title").fill("Half")
    page.keyboard.press("Escape")
    page.get_by_role("alertdialog", name="Leave without saving?").get_by_role("button", name="Leave without saving").click()
    expect(window(page)).to_have_count(0)
    expect(page.get_by_role("heading", name="West 1")).to_be_visible()
    open_form(page, server, "West 1")
    page.keyboard.press("Escape")
    expect(window(page)).to_have_count(0)


def test_an_author_from_a_suggestion_keeps_a_role(page, server):
    key = row(server, "West 1")["id"]
    with server.store.db() as db:      # a name used on another comic, to be suggested
        other = db.execute("SELECT id FROM comics WHERE id<>? LIMIT 1", (key,)).fetchone()[0]
        change(db, other, {"authors": ["Cy Three"]})
    open_form(page, server, "West 1")
    authors = page.get_by_role("group", name="Authors")
    authors.get_by_label("Add an author").fill("cy t")
    authors.get_by_role("option", name="Cy Three").click()
    authors.get_by_role("button", name="Roles of Cy Three").click()
    authors.get_by_role("checkbox", name="Inks").check()
    page.get_by_role("button", name=SAVE).click()
    expect(window(page)).to_have_count(0)
    expect(page.get_by_text("Inks")).to_be_visible()
    assert ["Cy Three", "Inker"] in details(server, "West 1")["roles"]
    page.get_by_role("link", name="Edit details").click()
    authors.get_by_role("button", name="Remove Cy Three").click()
    page.get_by_role("button", name=SAVE).click()
    expect(window(page)).to_have_count(0)
    assert details(server, "West 1")["roles"] == []


def test_a_cover_from_a_link(page, server):
    import io

    from PIL import Image
    shot = io.BytesIO()
    Image.new("RGB", (300, 450), (0, 0, 250)).save(shot, "JPEG")
    sent = []

    def pictures(route):
        url = route.request.post_data_json["url"]
        sent.append(url)
        if url.endswith(".jpg"):
            route.fulfill(status=200, content_type="image/jpeg", body=shot.getvalue())
        else:
            route.fulfill(status=422, content_type="application/json", json={"detail": "That link is not to a picture."})
    page.route("**/api/pictures", pictures)
    key = open_form(page, server, "West 1")
    page.get_by_role("tab", name="Cover").click()
    cover = page.get_by_role("group", name="Cover")
    cover.get_by_label("Picture from a link").fill("https://example.com/page.html")
    cover.get_by_role("button", name="Use the link").click()
    expect(cover.get_by_role("alert")).to_have_text("That link is not to a picture.")
    expect(page.get_by_alt_text("The new cover")).to_have_count(0)
    cover.get_by_label("Picture from a link").fill("https://example.com/cover.jpg")
    cover.get_by_role("button", name="Use the link").click()
    expect(page.get_by_alt_text("The new cover")).to_be_visible()
    expect(cover.get_by_role("alert")).to_have_count(0)
    page.get_by_role("button", name=SAVE).click()
    expect(window(page)).to_have_count(0)
    assert sent == ["https://example.com/page.html", "https://example.com/cover.jpg"]
    assert server.store.details(key)[0] and list(server.store.covers.iterdir())
    page.problems.clear()       # the browser logs the refused link


def choose_three(page, server):
    page.goto(server.url + "/#/library")
    page.get_by_role("button", name="Select").click()
    for title in ("East 1", "West 1", "West 2"):
        page.get_by_role("checkbox", name=title).check()
    page.get_by_role("button", name="Edit details").click()
    expect(page.get_by_role("heading", name="Edit details of 3 comics")).to_be_visible()


def test_the_grid_saves_a_column_and_a_cell(page, server):
    choose_three(page, server)
    for_all(page, "Publisher", "Big House")
    box(page, "Title of West 2").fill("West Two")
    page.get_by_role("button", name="Save 3 comics").click()
    expect(page.get_by_role("button", name="Select")).to_be_visible()
    assert [details(server, t)["publisher"] for t in ("East 1", "West 1", "West Two")] == ["Big House"] * 3
    assert details(server, "West 1")["title"] == "West 1"


def test_a_name_with_a_comma_stays_one_name_in_the_grid(page, server):
    server.store.edit({"id": "admin", "all_libraries": 1, "tag_access": "all"}, [row(server, "West 1")["id"]], lambda i, now: {"authors": ["Moore, Alan", "Bo"]})
    choose_three(page, server)
    expect(box(page, "Authors of West 1")).to_have_value('"Moore, Alan", Bo')
    page.get_by_label("How to change authors").select_option("Add")
    for_all(page, "Authors", "Cy")
    page.get_by_role("button", name="Save 3 comics").click()
    expect(page.get_by_role("button", name="Select")).to_be_visible()
    assert details(server, "West 1")["authors"] == ["Moore, Alan", "Bo", "Cy"]


def test_one_bad_cell_in_the_grid_saves_nothing(page, server):
    choose_three(page, server)
    for_all(page, "Publisher", "Big House")
    box(page, "Year of West 1").fill("99999")
    page.get_by_role("button", name="Save 3 comics").click()
    expect(page.get_by_role("alert")).to_contain_text("West 1")
    expect(box(page, "Year of West 1")).to_have_attribute("aria-invalid", "true")
    expect(box(page, "Year of East 1")).not_to_have_attribute("aria-invalid", "true")
    assert [details(server, t)["publisher"] for t in ("East 1", "West 1", "West 2")] != ["Big House"] * 3
    box(page, "Year of West 1").fill("1999")
    expect(page.get_by_role("alert")).to_have_count(0)
    page.problems.clear()       # the browser logs the refusal


@pytest.mark.parametrize("width", [1400, 375])
def test_the_batch_table_is_laid_out_as_one(page, server, width):
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(server.url + "/#/series/west")
    page.get_by_role("button", name="Edit details").click()
    table = page.get_by_role("table")
    expect(table).to_be_visible()
    assert table.evaluate("(e) => getComputedStyle(e).display") == "table"
    around, note, save = (page.locator(".grid-scroll").bounding_box(), page.get_by_text("Nothing changes yet").bounding_box(),
                          page.get_by_role("button", name="Save 2 comics").bounding_box())
    assert around["width"] > width * .8
    assert around["y"] + around["height"] <= note["y"] and note["y"] + note["height"] <= save["y"]
    first, second = page.get_by_label("Title of West 1").bounding_box(), page.get_by_label("Series of West 1").bounding_box()
    assert first["y"] == second["y"] and first["x"] + first["width"] <= second["x"]
    assert page.evaluate("document.documentElement.scrollWidth") <= width

def test_chips_have_no_dots(page, server):
    open_form(page, server, "West 1")
    chips = page.locator(".chips").first
    expect(chips).to_be_visible()
    assert chips.evaluate("(e) => getComputedStyle(e).listStyleType + getComputedStyle(e).paddingLeft") == "none0px"


@pytest.mark.parametrize("size, place", [((1280, 800), "beside"), ((390, 780), "above"), ((850, 340), "hidden")], ids=str)
def test_the_note_about_the_files_is_by_the_save_buttons(page, server, size, place):
    page.set_viewport_size({"width": size[0], "height": size[1]})
    page.goto(f"{server.url}/#/edit/{row(server, 'West 1')['id']}")
    edit = window(page)
    expect(box(page, "Title")).to_be_visible()
    save, note = edit.get_by_role("button", name="Save", exact=True), edit.get_by_text("Your files aren't changed.")
    if place == "hidden":
        expect(note).to_be_hidden()
        return
    expect(note).to_be_visible()
    n, s = note.bounding_box(), save.bounding_box()
    if place == "beside":
        assert n["x"] > s["x"] + s["width"] and s["y"] < n["y"] + n["height"] / 2 < s["y"] + s["height"]
    else:
        assert n["y"] + n["height"] <= s["y"]
    # The form starts with the title, right under the tabs
    tabs, title = edit.get_by_role("tablist").bounding_box(), edit.get_by_role("heading", name="Title", exact=True).bounding_box()
    assert title["y"] - (tabs["y"] + tabs["height"]) < 30


def test_a_correction_says_that_scans_keep_it(page, server):
    page.goto(f"{server.url}/#/edit/{row(server, 'West 1')['id']}")
    box(page, "Title").fill("Another")
    window(page).get_by_role("button", name="Save", exact=True).click()
    expect(window(page).get_by_text("Corrected. Found: West 1")).to_have_attribute("title", "Scans keep your correction")
    window(page).get_by_role("button", name="Use the found title").click()
    window(page).get_by_role("button", name="Save", exact=True).click()
    expect(window(page).get_by_text("Corrected. Found: West 1")).to_have_count(0)


def test_the_grid_starts_from_what_is_saved_now(page, server):
    """Not from the list as an earlier screen had it, or saving would write that back."""
    page.goto(server.url + "/#/collections")
    expect(page.get_by_role("heading", name="0 collections")).to_be_visible()
    page.wait_for_load_state("networkidle")
    page.goto(server.url + "/#/library")
    page.get_by_role("button", name="Select").click()
    for title in ("East 1", "West 1"):
        page.get_by_role("checkbox", name=title).check()
    server.store.edit({"id": "admin", "all_libraries": 1, "tag_access": "all"}, [row(server, "West 1")["id"]], lambda i, now: {"publisher": "Set elsewhere"})
    page.route("**/api/comics", lambda route: (page.wait_for_timeout(700), route.continue_()))
    page.get_by_role("button", name="Edit details").click()
    expect(box(page, "Publisher of West 1")).to_have_value("Set elsewhere")
    expect(page.get_by_text("Nothing changes yet.")).to_be_visible()
    box(page, "Title of East 1").fill("East One")
    page.get_by_role("button", name=re.compile("^Save ")).click()
    expect(page.get_by_role("button", name="Select")).to_be_visible()
    assert details(server, "West 1")["publisher"] == "Set elsewhere" and details(server, "East One")


def test_the_grid_of_very_many_titles_draws_some_at_a_time(page, server):
    page.route("**/api/comics/many*/cover*", lambda route: route.fulfill(body=""))       # they have none
    first = row(server, "West 1")["id"]
    with server.store.db() as db:
        names = [r[1] for r in db.execute("PRAGMA table_info(comics)")]
        for n in range(250):
            values = ", ".join({"id": f"'many{n:03}'", "path": f"'many/{n}.cbz'", "title": f"'Many {n:03}'", "fingerprint": f"'many{n}'"}.get(c, c) for c in names)
            db.execute(f"INSERT INTO comics ({', '.join(names)}) SELECT {values} FROM comics WHERE id=?", (first,))
    page.goto(server.url + "/#/library")
    page.get_by_role("button", name="Select").click()
    page.get_by_role("button", name="Select all").click()
    page.get_by_role("button", name="Edit details").click()
    rows = page.locator(".batch tbody tr")
    expect(rows).to_have_count(100)
    expect(page.get_by_text("100 of 255")).to_be_visible()
    page.get_by_role("button", name="More", exact=True).click()
    expect(rows).to_have_count(200)
    for_all(page, "Publisher", "Big House")
    page.get_by_role("button", name="Save 255 comics").click()
    expect(page.get_by_role("button", name="Select")).to_be_visible(timeout=20_000)
    with server.store.db() as db:       # those that were not drawn too
        assert db.execute("SELECT count(*) FROM comics WHERE publisher='Big House'").fetchone()[0] == 255
