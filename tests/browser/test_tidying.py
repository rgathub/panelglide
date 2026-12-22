"""Several filters, more ways to sort, genres with another name, and clearing comics whose files are gone."""
import pytest

from test_covers import button
from test_reader import browser, expect, page, row, server, sign_in, wait_until  # noqa: F401
from test_users import cards

from panelglide.scan import scan

pytestmark = pytest.mark.browser


def show(page, value):
    page.get_by_label("Show", exact=True).select_option(value)


def chips(page):
    return page.get_by_role("list", name="Filters")


def edit(server, title, **values):
    assert server.store.edit(server.store.user("admin"), [row(server, title)["id"]], lambda i, now: values)


@pytest.mark.parametrize("width", [1440, 375])
def test_several_filters(page, server, width):
    page.set_viewport_size({"width": width, "height": 800})
    edit(server, "West 1", genres=["War"], year=1994)
    edit(server, "West 2", genres=["War"])
    page.goto(server.url + "/#/library/genre/War")
    expect(chips(page).get_by_role("listitem")).to_have_text(["War×"])
    show(page, "decade:1990")
    assert cards(page) == ["West 1"]
    page.goto(server.url + "/#/library")
    expect(page.get_by_role("heading", name="1 of 5 comics")).to_be_visible()        # remembered
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    chips(page).get_by_role("button", name="Remove filter 1990s").click()
    expect(page.get_by_role("heading", name="2 of 5 comics")).to_be_focused()
    show(page, "lacks:year")
    assert cards(page) == ["West 2"]
    chips(page).get_by_role("button", name="Clear all").click()
    expect(chips(page)).to_have_count(0)
    expect(page.get_by_role("heading", name="5 comics")).to_be_visible()


def test_the_filter_from_before_stays(page, server):
    page.evaluate("localStorage.setItem('panelglide', JSON.stringify({ ...JSON.parse(localStorage.getItem('panelglide')), filters: undefined, filter: { kind: 'genre', value: 'Manga' } }))")
    page.goto(server.url + "/#/library")
    page.reload()
    expect(chips(page).get_by_role("listitem")).to_have_text(["Manga×"])
    assert cards(page) == ["East 1"]


def test_shuffle(page, server):
    page.goto(server.url + "/#/library")
    page.get_by_label("Sort by").select_option("random")
    expect(button(page, "Shuffle")).to_be_visible()
    titles = lambda: page.locator("main .card").evaluate_all("all => all.map((c) => c.title)")
    first = titles()
    page.reload()
    expect(page.locator("main .card")).to_have_count(5)
    assert titles() == first
    for _ in range(20):
        button(page, "Shuffle").click()
        if titles() != first:
            break
    assert titles() != first and sorted(titles()) == sorted(first)


def genres(server, title):
    return [c["genres"] for c in server.store.library(server.store.user("admin")) if c["title"] == title][0]


def test_rename_merge_remove_and_undo_a_genre(page, server):
    edit(server, "West 1", genres=["War"])
    page.goto(server.url + "/#/settings/tags")
    button(page, "Rename Manga").click()
    field = page.get_by_label("New name for Manga")
    expect(field).to_be_focused()
    field.fill("Tales")
    button(page, "Save").click()
    expect(page.get_by_role("link", name="Tales", exact=True)).to_be_visible()
    expect(page.get_by_text("Shown as Tales")).to_be_visible()
    button(page, "Rename War").click()
    page.get_by_label("New name for War").fill("tales")
    button(page, "Save").click()
    expect(page.get_by_text("There is already a genre Tales")).to_be_visible()
    assert genres(server, "West 1") == ["War"]
    button(page, "Merge into Tales").click()
    expect(page.get_by_role("link", name="War", exact=True)).to_have_count(0)
    assert genres(server, "West 1") == genres(server, "East 1") == ["Tales"]
    page.locator("section", has=page.locator("#from-genres")).get_by_role("button", name="Remove Tales").click()
    button(page, "Remove Tales").click()
    expect(page.get_by_text("Left out")).to_have_count(3)      # also under the name it had for a while
    assert genres(server, "East 1") == []
    button(page, "Undo Manga").click()
    expect(page.get_by_text("Manga comes back")).to_be_visible()
    wait_until(lambda: genres(server, "East 1") == ["Manga"])


@pytest.mark.parametrize("width", [1440, 375])
def test_clear_missing_comics(page, server, width):
    page.set_viewport_size({"width": width, "height": 800})
    file = next((server.config.app.state.library / "comics").rglob("*Plain*.cbz"))
    away = file.rename(server.store.data / file.name)
    scan(server.store, server.config.app.state.library)
    page.goto(server.url + "/#/settings/libraries")
    page.get_by_role("link", name="1 comic missing").click()
    expect(page.get_by_role("heading", name="1 of 5 comics")).to_be_visible()
    button(page, "Clear missing comics").click()
    expect(page.get_by_text("This comic leaves the library Comics")).to_be_visible()
    page.wait_for_load_state("networkidle")
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    page.screenshot(path=server.store.data / f"clear-{width}.png")
    button(page, "Clear 1").click()
    expect(page.get_by_text("Nothing matches")).to_be_visible()
    button(page, "Show all comics").click()
    expect(page.get_by_role("heading", name="4 comics")).to_be_visible()
    away.rename(file)
    page.wait_for_load_state("networkidle")
    page.problems.clear()       # the cover of a comic without a file
