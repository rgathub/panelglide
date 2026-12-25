"""Settings, Names: another name for an author, a series or a publisher. And in Check-up, names in several spellings."""
import pytest

from test_covers import button
from test_deleting import add_comic, browser, page, server  # noqa: F401
from test_reader import expect

from panelglide.scan import scan

pytestmark = pytest.mark.browser


@pytest.fixture
def mine(server):
    for folder, author in (("One", "Brian K Vaughan"), ("Two", "Brian K. Vaughan"), ("Three", "Fiona Staples")):
        add_comic(server.uploads, folder, pages=len(folder), series=folder)
        opf = server.uploads / "Author" / folder / "metadata.opf"
        text = opf.read_text("utf-8")
        assert "<dc:creator" in text
        start = text.index(">", text.index("<dc:creator")) + 1
        opf.write_text(text[:start] + author + text[text.index("</dc:creator"):], "utf-8")
    scan(server.store, server.folders.mount, "uploads")
    return server


@pytest.mark.parametrize("width", [1440, 375])
def test_rename_merge_and_undo(page, mine, width):
    page.set_viewport_size({"width": width, "height": 800})
    page.goto(mine.url + "/#/settings/names")
    names = page.get_by_role("list", name="Authors")
    expect(names).to_contain_text("Fiona Staples")
    page.get_by_label("Find an author").fill("fiona")
    expect(names.get_by_role("listitem")).to_have_count(1)
    button(names, "Rename Fiona Staples").click()
    page.get_by_label("New name for Fiona Staples").fill("Fiona S.")
    button(names, "Save").click()
    expect(names).to_contain_text("Fiona S.")
    changed = page.get_by_role("list", name="Changed names")
    expect(changed).to_contain_text("Shown as Fiona S.")
    page.get_by_label("Find an author").fill("brian")
    button(names, "Rename Brian K Vaughan").click()
    page.get_by_label("New name for Brian K Vaughan").fill("brian k. vaughan")
    button(names, "Save").click()
    button(names, "Merge into Brian K. Vaughan").click()       # it says so first
    expect(names.get_by_role("listitem")).to_have_count(1)
    expect(names).to_contain_text("2 titles")
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    button(changed, "Undo Fiona Staples").click()
    expect(changed).not_to_contain_text("Fiona")
    page.get_by_label("Kind").select_option("series")
    expect(page.get_by_role("list", name="Series")).to_contain_text("Three")


def test_several_spellings_in_the_check_up(page, mine):
    page.goto(mine.url + "/#/settings/checkup")
    spelled = page.get_by_role("group", name="Spelled in different ways")
    expect(spelled).to_contain_text("Brian K Vaughan")
    spelled.get_by_label("Brian K. Vaughan", exact=False).check()
    button(spelled, "Use Brian K. Vaughan").click()
    expect(spelled).to_have_count(0)
    page.goto(mine.url + "/#/settings/names")
    expect(page.get_by_role("list", name="Changed names")).to_contain_text("Shown as Brian K. Vaughan")


def test_three_spellings_become_one(page, mine):
    with mine.store.db() as db:
        for folder, name in (("One", "D.C. Comics"), ("Two", "DC Comics"), ("Three", "DC comics")):
            db.execute("UPDATE comics SET publisher=? WHERE title=?", (name, folder))
    page.goto(mine.url + "/#/settings/checkup")
    spelled = page.get_by_role("group", name="Spelled in different ways")
    spelled.get_by_label("D.C. Comics", exact=False).check()
    button(spelled, "Use D.C. Comics").click()
    expect(spelled).not_to_contain_text("DC Comics")
    assert {c["publisher"] for c in mine.store.library(mine.store.user("admin")) if c["title"] in ("One", "Two", "Three")} == {"D.C. Comics"}
    expect(page.get_by_text("No title has this name")).to_have_count(0)


def test_keep_both(page, mine):
    page.goto(mine.url + "/#/settings/checkup")
    spelled = page.get_by_role("group", name="Spelled in different ways")
    button(spelled, "Keep them apart").click()
    expect(spelled).to_have_count(0)
