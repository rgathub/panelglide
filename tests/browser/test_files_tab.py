"""The Files tab of Edit details, in a real browser."""
import pytest
from test_editing import box, open_form, window
from test_reader import browser, page, server, sign_in  # noqa: F401 (fixtures)
from test_users import NEW, make_kid, sign_out

sync_api = pytest.importorskip("playwright.sync_api")
expect = sync_api.expect
pytestmark = pytest.mark.browser


def files(page):
    window(page).get_by_role("tab", name="Files").click()
    group = window(page).get_by_role("group", name="Files")
    expect(group.get_by_text("West 1.cbz")).to_be_visible()
    return group


@pytest.mark.parametrize("wide", [1280, 375])
def test_a_supporting_file_is_deleted(page, server, tmp_path, wide):
    page.set_viewport_size({"width": wide, "height": 800})
    folder = tmp_path / "mount" / "comics" / "Author" / "West 1"
    note = folder / ("A long name for notes " * 6 + "#1 100%.txt")
    note.write_text("notes")
    open_form(page, server, "West 1")
    box(page, "Title").fill("Half")
    group = files(page)
    expect(group.locator("li")).to_have_count(4)
    expect(group.get_by_text("Author/West 1")).to_be_visible()
    assert group.get_by_role("button").count() == 3        # not the comic
    assert page.evaluate("() => { const p = document.querySelector('.pane'); return p.scrollWidth <= p.clientWidth; }")
    group.get_by_role("button", name="Delete cover.jpg").click()
    expect(group.get_by_text("then the comic’s first page")).to_be_visible()
    expect(group.get_by_role("button", name="Cancel")).to_be_focused()
    page.keyboard.press("Enter")
    expect(group.get_by_role("button", name="Delete cover.jpg")).to_be_focused()
    group.get_by_role("button", name=f"Delete {note.name}").click()
    group.get_by_role("button", name="Delete the file").click()
    expect(group.locator("li")).to_have_count(3)
    expect(group.get_by_role("heading", name="Files")).to_be_focused()
    assert not note.exists() and (folder / "cover.jpg").exists()
    window(page).get_by_role("tab", name="Details").click()     # what was typed is still there
    expect(box(page, "Title")).to_have_value("Half")


def test_a_file_that_changed_meanwhile_stays(page, server, tmp_path):
    note = tmp_path / "mount" / "comics" / "Author" / "West 1" / "notes.txt"
    note.write_text("notes")
    open_form(page, server, "West 1")
    group = files(page)
    note.write_text("more notes")
    group.get_by_role("button", name="Delete notes.txt").click()
    group.get_by_role("button", name="Delete the file").click()
    expect(group.get_by_role("alert")).to_contain_text("has changed")
    assert note.exists()
    note.unlink()
    page.problems.clear()


def test_who_may_edit_only_looks(page, server):
    make_kid(server, "West 1", edit=True)
    sign_out(page, server)
    sign_in(page, NEW, "Kid")
    expect(page.get_by_role("heading", name="Recently added")).to_be_visible()
    open_form(page, server, "West 1")
    group = files(page)
    expect(group.locator("li")).to_have_count(3)
    assert not group.get_by_role("button").count()
