"""Libraries with very many titles, and what helps to find one there."""
import pytest
from screen import expect, soon, wait_until

pytestmark = pytest.mark.browser


def written(server, authors):
    """`authors` by title. Others have none."""
    with server.store.db() as db:
        db.execute("DELETE FROM comic_authors")
        for title, names in authors.items():
            key = db.execute("SELECT id FROM comics WHERE title=?", (title,)).fetchone()[0]
            db.executemany("INSERT INTO comic_authors (comic_id, position, name) VALUES (?, ?, ?)", [(key, n, name) for n, name in enumerate(names)])


def test_an_author_among_many_is_found_by_typing(page, server):
    written(server, {"Plain": [f"Writer {n}" for n in range(70)] + ["Élan Vital"]})
    page.goto(server.url + "/#/library")
    expect(page.get_by_role("heading", name="5 comics")).to_be_visible()
    page.get_by_role("button", name="Show: All comics").click()
    page.get_by_role("menuitem", name="Author").click()
    field = page.get_by_label("Find an author")
    expect(field).to_be_focused()
    field.fill("elan")
    expect(page.get_by_role("menu", name="Author").get_by_role("menuitemcheckbox")).to_have_text(["Élan Vital"])
    page.keyboard.press("Enter")
    expect(page.get_by_role("button", name="Remove filter Élan Vital")).to_be_visible()
    expect(field).to_have_count(0)
    page.get_by_role("button", name="Show: Élan Vital").click()
    page.get_by_role("menuitem", name="Tag").click()
    expect(page.get_by_role("menuitemcheckbox", name="Manga")).to_be_visible()
    expect(page.locator(".drop-find")).to_have_count(0)       # not for a few
    page.get_by_role("menuitemcheckbox", name="Manga").click()
    expect(page.get_by_role("button", name="Remove filter Manga")).to_be_visible()


def test_authors_by_letter_and_by_number_of_titles(page, server):
    written(server, {"Plain": ["“Zed”", "Ann Bee"], "West 1": ["“Zed”"]})
    page.goto(server.url + "/#/authors")
    names = page.locator(".fan-card > .name")
    order = names.all_text_contents
    expect(names.first).to_have_text("Ann Bee")
    assert order().index("Ann Bee") < order().index("“Zed”")
    page.get_by_label("Sort by").select_option("titles")
    expect(names.first).to_have_text("“Zed”")
    page.get_by_label("Letter").select_option("Z")
    wait_until(lambda: all(n.lstrip("“").startswith("Z") for n in order()))
    expect(page.get_by_role("heading", name=" authors")).to_contain_text(" of ")


def test_home_does_not_wait_for_the_list_of_every_title(page, server):
    asked = []
    page.on("request", lambda r: asked.append(r.url.split("/api/")[-1]) if "/api/" in r.url else None)
    held = []
    page.route("**/api/home*", lambda route: held.append(route))
    page.goto("about:blank")
    page.goto(server.url + "/#/")
    expect(page.get_by_text("Loading", exact=True)).to_be_visible()
    assert not [u for u in asked if u.startswith("comics?")]
    wait_until(lambda: page.wait_for_timeout(20) or held)
    held[0].continue_()
    expect(page.locator(".shelves")).to_be_visible()
    page.get_by_role("combobox", name="Search").fill("west")
    expect(page.get_by_role("option", name="West 1")).to_be_visible()


def test_a_screen_opened_while_scrolled_down_starts_at_the_top(page, server):
    page.set_viewport_size({"width": 375, "height": 420})
    page.goto(server.url + "/#/library")
    expect(page.get_by_role("heading", name="5 comics")).to_be_visible()
    # A screen goes to its top once it is painted, which would undo this
    page.evaluate("() => new Promise((done) => requestAnimationFrame(() => setTimeout(done, 50)))")
    page.evaluate("scrollTo(0, 9999)")
    wait_until(lambda: page.evaluate("scrollY") > 60)
    page.get_by_role("combobox", name="Search").evaluate("e => e.focus({ preventScroll: true })")
    page.keyboard.type("west")
    page.keyboard.press("Enter")
    expect(page.get_by_role("heading", name="2 for “west”")).to_be_visible()
    page.wait_for_timeout(200)
    assert soon(lambda: page.evaluate("scrollY") == 0)
    page.go_back()
    expect(page.get_by_role("heading", name="5 comics")).to_be_visible()
    wait_until(lambda: page.evaluate("scrollY") > 60)


def test_grouped_series_take_the_room_they_need(page, server):
    page.set_viewport_size({"width": 1440, "height": 860})
    page.goto(server.url + "/#/library")
    page.get_by_role("button", name="Group series").click()
    expect(page.get_by_role("heading", name="5 comics, 2 series")).to_be_visible()
    west, east = (page.locator(".fan-card").filter(has_text=name).bounding_box()["width"] for name in ("West", "East"))
    single = page.locator(".grid > .holder.one").first.bounding_box()["width"]
    assert abs(east - single) <= 1 and west > 1.9 * single
