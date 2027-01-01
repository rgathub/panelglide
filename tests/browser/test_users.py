"""Several people, tags and libraries, in a real browser."""
import re

import pytest
from helpers import OPF, make_comic
from screen import BESIDE, NEW, answered, cards, expect, fact, make_kid, quiet, read, row, show, shows, sign_in, sign_out, soon, wait_until

from panelglide.scan import scan

pytestmark = pytest.mark.browser


def test_another_admin(page, server):
    page.goto(server.url + "/#/settings/users/new")
    page.get_by_label("Name").fill("Ann")
    page.get_by_label("Password").fill(NEW)
    page.get_by_label("Is an admin too").check()
    expect(page.get_by_role("heading", name="Rights")).to_have_count(0)      # an admin has them all
    page.get_by_role("button", name="Add user").click()
    expect(page.get_by_text("Added. Ann can sign in now")).to_be_visible()
    expect(page.get_by_label("Is an admin too")).to_be_checked()
    server.store.save_user(name="Bob", password=NEW, admin=True)
    make_kid(server, "West 1")
    sign_out(page, server)
    sign_in(page, NEW, "ann")
    expect(page.get_by_role("heading", name="Recently added")).to_be_visible()
    page.goto(server.url + "/#/settings/users")
    expect(page.get_by_text("Main admin, sees everything")).to_be_visible()
    expect(page.get_by_text("Admin, sees everything", exact=True)).to_have_count(2)
    expect(page.get_by_role("link", name="Change Bob")).to_have_count(0)
    page.get_by_role("link", name="Change Kid").click()
    expect(page.get_by_label("May edit details, for everyone")).to_be_visible()
    expect(page.get_by_label("Is an admin too")).to_have_count(0)
    page.get_by_label("May edit details, for everyone").check()
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_text("Saved")).to_be_visible()
    bob = next(u["id"] for u in server.store.users() if u["name"] == "Bob")
    page.goto(f"{server.url}/#/settings/users/{bob}")
    expect(page.get_by_text("Only the main admin can change another admin.")).to_be_visible()


def test_tag_a_series_and_make_a_child_profile(page, server):
    page.goto(server.url + "/#/series/west")
    page.get_by_role("button", name="More for West").click()
    page.get_by_role("button", name="Tags").click()
    page.get_by_label("New tag").fill("Kid")
    page.get_by_role("button", name="Create and add").click()
    expect(page.get_by_role("button", name="Tags (1)")).to_be_visible()
    page.goto(server.url + "/#/settings")
    page.get_by_role("link", name="Users").click()
    page.get_by_role("link", name="Add a user").click()
    page.get_by_label("Name").fill("admin")
    page.get_by_label("Password").fill(NEW)
    expect(page.get_by_text("they see nothing yet")).to_be_visible()
    page.get_by_role("group", name="Tags").get_by_label("Kid").check()
    page.get_by_role("button", name="Add user").click()
    expect(page.get_by_text("There is already a user with that name")).to_be_visible()
    page.get_by_label("Name").fill("Kid")
    page.get_by_role("button", name="Add user").click()
    expect(page.get_by_role("heading", name="Kid")).to_be_visible()
    page.get_by_text("Kid can see 2 comics").click()
    expect(page.get_by_role("link", name="West 2")).to_be_visible()
    page.problems.clear()       # the browser logs the refused name

    sign_out(page, server)
    sign_in(page, NEW, "kid")
    expect(page.get_by_role("heading", name="Recently added")).to_be_visible()
    assert "East" not in page.content() and "Plain" not in page.content()
    page.get_by_role("link", name="Library").click()
    shows(page, ["West 1", "West 2"])
    expect(page.get_by_role("button", name="Select")).to_be_visible()       # to mark and to collect
    page.get_by_role("button", name="Show: All comics").click()
    page.get_by_role("menuitem", name="Tag").click()
    expect(page.get_by_role("menu", name="Tag").get_by_role("menuitemcheckbox")).to_have_text(["Comics"])       # of the files, not the admin's
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    page.get_by_role("combobox", name="Search").fill("w")
    expect(page.locator("#found a").first).to_be_visible()
    assert "East" not in page.locator("#found").inner_text()
    page.keyboard.press("Escape")
    page.goto(server.url + "/#/stats")
    expect(page.locator(".figures").nth(1)).to_contain_text("Comics")
    assert soon(lambda: page.locator(".figures").nth(1).locator("dd").first.inner_text() == "2")
    page.goto(server.url + "/#/settings/account")
    expect(page.get_by_text("You are signed in as Kid")).to_be_visible()
    expect(page.get_by_role("heading", name="Panel finder")).to_have_count(0)
    page.goto(server.url + "/#/settings/users")
    expect(page.get_by_role("heading", name="Reading", exact=True)).to_be_visible()
    assert page.get_by_role("navigation", name="Settings").get_by_role("link").all_text_contents() == ["Reading", "Account"]


def test_a_child_reads_without_the_buttons_of_the_admin(page, server):
    make_kid(server, "West 1")
    sign_out(page, server)
    sign_in(page, NEW, "Kid")
    expect(page.get_by_role("heading", name="Recently added")).to_be_visible()
    page.goto(f"{server.url}/#/comic/{row(server, 'West 1')['id']}")
    expect(page.get_by_text("Left to right")).to_be_visible()
    expect(page.get_by_role("button", name="Left to right")).to_have_count(0)
    expect(page.get_by_role("button", name="Tags")).to_have_count(0)
    read(page, server, "West 1")
    assert soon(lambda: page.locator(".controls").get_by_text("Next", exact=True).count() == 1)
    assert page.locator(".controls").get_by_text("Fix panels").count() == page.locator(".controls").get_by_text("Left to right").count() == 0
    for _ in range(12):         # 3 pages of 4 panels
        page.keyboard.press("ArrowRight")
    expect(page.get_by_role("dialog", name="Finished")).to_be_visible()
    expect(page.get_by_role("link", name="Read next")).to_have_count(0)     # West 2 is hidden


def test_a_comic_hidden_while_it_is_open(page, server):
    key = make_kid(server, "West 1")
    sign_out(page, server)
    sign_in(page, NEW, "Kid")
    expect(page.get_by_role("heading", name="Recently added")).to_be_visible()
    read(page, server, "West 1")
    server.store.save_user(key, tags=[])
    page.keyboard.press("ArrowRight")
    expect(page.get_by_role("heading", name="This comic is no longer available")).to_be_visible()
    page.get_by_role("link", name="Home").click()
    expect(page.get_by_role("heading", name="No comics for you yet")).to_be_visible()
    page.problems.clear()


def test_someone_else_signs_in_over_an_open_comic(page, server):
    make_kid(server, "East 1")
    read(page, server, "West 1")
    with server.store.db() as db:
        db.execute("DELETE FROM sessions")
    page.keyboard.press("ArrowRight")
    expect(page.get_by_role("dialog", name="Sign in")).to_be_visible()
    sign_in(page, NEW, "Kid")
    expect(page.get_by_role("heading", name="Recently added")).to_be_visible()
    shown = []      # the app loads itself again for another user, and cannot be read at that moment
    assert soon(lambda: shown.append(page.content()) or True) and "West" not in shown[0]
    page.wait_for_timeout(1500)
    with server.store.db() as db:
        assert not db.execute("SELECT 1 FROM progress").fetchone() and not db.execute("SELECT 1 FROM reading").fetchone()


def test_another_tab_left_open_by_someone_else_saves_nothing(page, server):
    make_kid(server, "West 1")
    read(page, server, "West 1")
    other = page.context.new_page()
    other.goto(server.url)
    expect(other.get_by_role("heading", name="Recently added")).to_be_visible()
    sign_out(other, server)
    sign_in(other, NEW, "Kid")
    expect(other.get_by_role("heading", name="Recently added")).to_be_visible()
    page.keyboard.press("ArrowRight")
    expect(page.get_by_role("dialog", name="Sign in")).to_be_visible()
    assert row(server, "West 1")["page"] is None
    sign_in(page)                                   # the same person again: what was waiting is saved
    wait_until(lambda: row(server, "West 1")["panel"] == 1)
    assert soon(lambda: row(server, "West 1")["user_id"] == "admin")


def test_the_standard_password_must_be_replaced(page, server):
    server.store.set_password("admin", "panelglide")
    page.reload()
    sign_in(page, "panelglide")
    expect(page.get_by_role("heading", name="Choose a new password")).to_be_visible()
    expect(page.get_by_label("New password", exact=True)).to_be_focused()
    page.goto(server.url + "/#/library")
    expect(page.get_by_role("heading", name="Choose a new password")).to_be_visible()
    page.get_by_label("New password", exact=True).fill(NEW)
    page.get_by_label("New password again").fill("something else")
    page.get_by_role("button", name="Save and start").click()
    expect(page.get_by_text("are not the same")).to_be_visible()
    page.get_by_label("New password again").fill(NEW)
    page.get_by_role("button", name="Save and start").click()
    expect(page.get_by_role("heading", name="5 comics")).to_be_visible()


def test_change_the_password_in_settings(page, server):
    page.goto(server.url + "/#/settings/account")
    page.get_by_text("Change password").first.click()
    page.get_by_label("Current password").fill("secret")
    page.get_by_label("New password", exact=True).fill(NEW)
    page.get_by_label("New password again").fill(NEW)
    page.get_by_role("button", name="Change password").click()
    expect(page.get_by_text("Your password is changed")).to_be_visible()
    sign_out(page, server)
    sign_in(page, NEW)
    expect(page.get_by_role("heading", name="Recently added")).to_be_visible()


def test_select_comics_in_the_library_and_tag_them(page, server):
    page.goto(server.url + "/#/library")
    page.get_by_role("button", name="Select").click()
    page.get_by_role("checkbox", name="Plain").check()
    page.get_by_role("checkbox", name="East 1").check()
    expect(page.get_by_text("2 selected")).to_be_visible()
    page.get_by_role("button", name="Tags").click()
    page.get_by_label("New tag").fill("Kid")
    page.get_by_role("button", name="Create and add").click()
    expect(page.get_by_role("group", name="Tags").get_by_label("Kid")).to_be_checked()
    page.get_by_role("checkbox", name="West 1").check()
    assert soon(lambda: page.get_by_role("group", name="Tags").get_by_label("Kid").evaluate("e => e.indeterminate"))
    page.set_viewport_size({"width": 375, "height": 500})       # the bar stays in reach
    page.evaluate("scrollTo(0, 0)")
    expect(page.get_by_text("3 selected")).to_be_in_viewport()
    page.set_viewport_size({"width": 1440, "height": 860})
    show(page, "tag:")
    expect(page.get_by_role("heading", name="3 of 5 comics")).to_be_visible()
    page.get_by_role("button", name="Group series").click()
    page.get_by_role("checkbox", name="West", exact=True).check()
    expect(page.get_by_text("2 selected")).to_be_visible()
    show(page, f"tag:{server.store.tags()[0]['id']}")
    expect(page.get_by_role("heading", name="2 of 5 comics")).to_be_visible()
    page.get_by_role("button", name="Select", exact=True).click()
    page.get_by_role("link", name="Plain").click(position=BESIDE)
    expect(page.get_by_role("heading", name="Plain")).to_be_visible()


def test_rename_and_delete_a_tag(page, server):
    make_kid(server, "Plain")
    page.goto(server.url + "/#/settings/tags")
    expect(page.get_by_text("1 comic, decides what Kid can see")).to_be_visible()
    page.get_by_role("button", name="Rename Kid").click()
    page.get_by_label("Name", exact=True).fill("Child")
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_role("link", name="Child")).to_be_visible()
    page.get_by_role("button", name="Delete").click()
    expect(page.get_by_text("This changes what Kid can see")).to_be_visible()
    page.get_by_role("button", name="Delete Child").click()
    expect(page.get_by_role("link", name="Child")).to_have_count(0)


@pytest.mark.parametrize("fix", [False, True])
def test_a_user_who_may_fix_panels_can_find_them_again(page, server, fix):
    make_kid(server, "West 1", fix=fix)
    sign_out(page, server)
    sign_in(page, NEW, "Kid")
    expect(page.get_by_role("heading", name="Recently added")).to_be_visible()
    page.goto(f"{server.url}/#/comic/{row(server, 'West 1')['id']}")
    expect(page.get_by_role("link", name="Read", exact=True)).to_be_visible()
    again = page.get_by_role("button", name="Find panels again")
    expect(again).to_have_count(int(fix))
    if fix:
        again.click()
        expect(page.get_by_text("Waiting to find panels. The ones from before are used meanwhile.")).to_be_visible()


def test_change_and_delete_a_user(page, server):
    key = make_kid(server, "Plain")
    page.goto(f"{server.url}/#/settings/users/{key}")
    page.get_by_role("button", name="All comics").click()
    page.get_by_label("May find a comic’s panels again, fix them, and set the reading direction, for everyone").check()
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_text("Saved")).to_be_visible()
    expect(page.get_by_text("Kid can see 5 comics")).to_be_visible()
    kid = server.store.user(key)
    assert (kid["tag_access"], kid["fix"]) == ("all", 1)
    page.get_by_role("button", name="Delete user").click()
    page.get_by_role("button", name="Delete Kid").click()
    expect(page.get_by_role("link", name="Add a user")).to_be_visible()
    expect(page.get_by_role("link", name="Kid")).to_have_count(0)


def test_add_switch_and_remove_a_library(page, server):
    server.store.remove_library("uploads")      # so that there is one library
    page.reload()
    expect(page.get_by_label("Library", exact=True)).to_have_count(0)
    expect(page.get_by_role("banner").get_by_title("Library", exact=True)).to_have_text("Comics")      # the only one, named in the top bar
    page.goto(server.url + "/#/settings/libraries")
    expect(page.get_by_label("Folder", exact=True)).to_have_value("manga")      # the only folder
    page.get_by_label("Name", exact=True).fill("Manga")
    page.get_by_role("button", name="Add library").click()
    expect(page.locator("form.add-library").get_by_role("status")).to_have_text("Added Manga. Its comics appear as the folder is scanned. Panels are not found in it until you switch that on under Panel finder.")
    expect(page.get_by_role("listitem").filter(has_text="Manga")).to_contain_text("1 comic", timeout=12_000)
    expect(page.get_by_text("Folder comics")).to_have_count(0)      # named as its folder
    switch = page.get_by_role("combobox", name="Library")
    page.get_by_role("link", name="Library", exact=True).click()
    expect(page.get_by_role("heading", name="5 comics")).to_be_visible()
    switch.select_option("Manga")
    expect(page.get_by_role("heading", name="1 comic")).to_be_visible()
    page.goto(f"{server.url}/#/comic/{row(server, 'West 1')['id']}")        # opening a comic goes to its library
    expect(switch.locator("option:checked")).to_have_text("Comics")
    page.reload()
    expect(switch.locator("option:checked")).to_have_text("Comics")
    page.goto(server.url + "/#/settings/libraries")
    page.get_by_role("button", name="Remove").nth(1).click()
    page.get_by_role("button", name="Remove Manga").click()
    expect(switch).to_have_count(0)
    expect(page.get_by_label("Folder", exact=True)).to_have_value("manga")


@pytest.mark.parametrize("width", [375, 1440])
def test_nothing_sticks_out(page, server, width, tmp_path):
    make_kid(server, "West 1", "West 2", all_libraries=False)
    server.store.name_library("The library with quite a long name", folder="manga")     # after Comics, which opens first
    page.set_viewport_size({"width": width, "height": 812})
    page.reload()
    kid = server.store.user_named("Kid")["id"]
    for name in ("library", "series/west", "settings", "settings/reading", "settings/account", "settings/panels", "settings/match", "settings/users", f"settings/users/{kid}", "settings/users/new", "settings/tags", "settings/libraries"):
        page.goto(f"{server.url}/#/{name}")
        expect(page.locator("main nav h2" if width < 720 and name == "settings" else "main h1")).to_be_visible()       # on a phone, Settings is its menu
        if name == "library":
            page.get_by_role("button", name="Select").click()
        page.wait_for_timeout(300)
        assert page.evaluate("document.documentElement.scrollWidth") <= width, name
        page.screenshot(path=tmp_path / f"{name.replace('/', '-').replace(kid, 'kid')}-{width}.png")


def test_the_tag_boxes_are_not_covered_by_the_comics_behind(page, server):
    for n in range(6):
        server.store.save_tag(f"Tag {n}")
    page.set_viewport_size({"width": 375, "height": 667})
    page.goto(server.url + "/#/library")
    page.get_by_role("button", name="Select").click()
    page.get_by_role("checkbox", name="East 1").check()
    page.get_by_role("button", name="Tags").click()
    expect(page.get_by_role("group", name="Tags")).to_be_visible()
    covering = page.evaluate("""() => {
        const bar = document.querySelector(".selecting"), b = bar.getBoundingClientRect();
        let n = 0;
        for (let x = b.left + 2; x < b.right; x += 6) for (let y = b.top + 2; y < b.bottom; y += 6)
            if (!bar.contains(document.elementFromPoint(x, y))) n++;
        return n;
    }""")
    assert covering == 0


def test_switching_the_library_keeps_a_half_filled_form(page, server):
    page.goto(server.url + "/#/settings/users/new")
    page.get_by_label("Name").fill("Half")
    page.get_by_label("Library", exact=True).select_option("Uploads")
    page.wait_for_timeout(300)
    expect(page.get_by_label("Name")).to_have_value("Half")
    expect(page.get_by_label("Library", exact=True).locator("option:checked")).to_have_text("Uploads")


def test_back_to_a_series_or_author_of_another_library(page, server):
    key = server.store.name_library("Manga", folder="manga")
    scan(server.store, server.folders, key)
    far = row(server, "Far 1")["id"]
    with server.store.db() as db:
        db.execute("UPDATE comic_authors SET name='Someone' WHERE comic_id=?", (far,))
    for place, heading in (("series/west", "West, 2 volumes"), ("authors/Zoë Kravić", "Zoë Kravić, 3 comics")):
        page.goto(f"{server.url}/#/{place}")
        expect(page.get_by_role("heading", name=heading)).to_be_visible()
        page.goto(f"{server.url}/#/comic/{far}")
        switch = page.get_by_label("Library", exact=True).locator("option:checked")
        expect(switch).to_have_text("Manga")
        page.go_back()
        expect(page.get_by_role("heading", name=heading)).to_be_visible()
        expect(switch).to_have_text("Comics")
    page.goto(f"{server.url}/#/series/none")
    expect(page.get_by_role("heading", name="There is no such series")).to_be_visible()


def test_deleting_by_keyboard(page, server):
    make_kid(server, "Plain")
    server.store.save_tag("Other")
    page.goto(server.url + "/#/settings/tags")
    button = page.get_by_role("button", name="Delete Kid")
    button.focus()
    page.keyboard.press("Enter")
    cancel = page.get_by_role("button", name="Cancel")
    expect(cancel).to_be_focused()              # so that Enter twice deletes nothing
    page.keyboard.press("Enter")
    expect(button).to_be_focused()
    page.keyboard.press("Enter")
    expect(cancel).to_be_focused()
    page.keyboard.press("Shift+Tab")
    page.keyboard.press("Enter")
    expect(page.get_by_role("link", name="Kid")).to_have_count(0)
    expect(page.get_by_role("heading", name="Tags")).to_be_focused()
    page.goto(server.url + "/#/settings/libraries")
    expect(page.get_by_role("button", name="Remove Comics")).to_be_visible()
    server.store.set_finished("admin", row(server, "Plain")["id"], True)
    page.goto(f"{server.url}/#/comic/{row(server, 'Plain')['id']}")
    unread = page.get_by_role("button", name="Mark as unread")
    unread.focus()
    page.keyboard.press("Enter")
    expect(page.get_by_role("button", name="Keep it")).to_be_focused()
    page.keyboard.press("Enter")
    expect(unread).to_be_focused()
    page.keyboard.press("Enter")
    page.keyboard.press("Shift+Tab")
    page.keyboard.press("Enter")
    expect(page.get_by_role("heading", name="Plain")).to_be_focused()


def test_a_series_renamed_to_one_that_another_library_has_too(page, server):
    scan(server.store, server.folders, server.store.name_library("Manga", folder="manga"))
    key = row(server, "West 1")["id"]
    page.goto(server.url + "/#/series/west")
    page.get_by_role("link", name="West 1").click(position=BESIDE)
    page.get_by_role("link", name="Edit details").click()
    page.locator('input[aria-label="Series"]').fill("Far")
    page.get_by_role("button", name="Save and close").click()
    page.locator(".item").get_by_role("link", name="Far", exact=True).click()
    expect(page.get_by_role("heading", name="Far, 1 volume")).to_be_visible()
    page.wait_for_load_state("networkidle")
    expect(page.locator(f'main a[href="#/comic/{key}"]').first).to_be_visible()
    expect(page.get_by_label("Library", exact=True).locator("option:checked")).to_have_text("Comics")


def test_long_names_on_a_phone(page, server):
    long = "Longname" * 12
    server.store.save_tag(long)
    server.store.name_library(long, "main")
    with server.store.db() as db:
        db.execute("UPDATE comics SET title=?, series_index=NULL, state='failed' WHERE title='West 1'", (long,))
    page.set_viewport_size({"width": 375, "height": 667})
    for place, button in (("settings/tags", "Delete"), ("settings/libraries", "Remove"), ("settings", None), ("settings/panels", None), ("series/west", None)):
        page.goto(f"{server.url}/#/{place}")
        expect(page.locator("main nav h2" if place == "settings" else "main h1")).to_be_visible()
        if button:
            page.get_by_role("button", name=f"{button} {long}").click()
            expect(page.get_by_role("button", name="Cancel")).to_be_visible()
        page.wait_for_load_state("networkidle")
        assert page.evaluate("document.documentElement.scrollWidth") <= 375, place


def test_a_library_in_a_new_folder(page, server):
    page.goto(server.url + "/#/settings/libraries")
    page.get_by_label("Folder", exact=True).select_option(label="New folder…")
    page.get_by_label("Name of the new folder").fill("Kids")
    expect(page.get_by_label("Name", exact=True)).to_have_value("Kids")       # the folder's, until another is typed
    page.get_by_label("Name", exact=True).fill("For the kids")
    page.get_by_role("button", name="Add library").click()
    expect(page.get_by_text("Folder Kids, 0 comics")).to_be_visible()
    expect(page.locator("form.add-library").get_by_role("status")).to_have_text("Added For the kids, in the new folder Kids. Put comics in it, or upload them. Panels are not found in it until you switch that on under Panel finder.")
    assert (server.folders.mount / "Kids").is_dir()
    expect(page.get_by_label("Folder", exact=True)).to_have_value("manga")      # the form starts again
    page.get_by_label("Folder", exact=True).select_option(label="New folder…")
    page.get_by_label("Name of the new folder").fill("comics")
    page.get_by_label("Name", exact=True).fill("Old ones")
    page.get_by_role("button", name="Add library").click()
    expect(page.get_by_role("alert")).to_have_text("There is already something with that name in the comics folder")
    page.problems.clear()       # the browser logs the refusal


def test_the_panel_finder_of_one_library(page, server):
    (server.library.parent / "manga").mkdir(exist_ok=True)
    key = server.store.name_library("Manga", folder="manga")
    server.store.set_finding(False)
    page.goto(server.url + "/#/settings/panels")
    row = page.get_by_role("group", name="Manga")
    expect(row.get_by_text("No comics yet.")).to_be_visible()
    switch = row.get_by_role("switch", name="Find panels in new comics")
    expect(switch).not_to_be_checked()
    switch.click()
    expect(switch).to_be_checked()
    wait_until(lambda: server.store.finding(key))
    assert server.store.finding(key) and not server.store.finding("main")
    row.get_by_text("Find panels in new comics").click()
    expect(switch).not_to_be_checked()
    wait_until(lambda: not server.store.finding())
    with page.expect_response(lambda r: r.url.endswith(f"/api/libraries/{key}/scan")) as asked:
        page.get_by_role("button", name="Rescan Manga", exact=True).click()
    assert asked.value.status == 202
    page.set_viewport_size({"width": 375, "height": 900})
    assert soon(lambda: page.evaluate("document.documentElement.scrollWidth") <= 375)


def test_choose_how_often_libraries_are_scanned(page, server):
    page.goto(server.url + "/#/settings/libraries")
    often = page.get_by_label("Scan all libraries")
    expect(often).to_have_value("24")
    often.select_option("Every 6 hours")
    wait_until(lambda: server.store.get("scan_hours") == 6)
    page.reload()
    expect(often).to_have_value("6")
    often.select_option("Never")
    wait_until(lambda: server.store.get("scan_hours") == 0)


def test_choose_how_large_a_page_may_be(page, server):
    page.goto(server.url + "/#/settings/libraries")
    largest = page.get_by_label("Largest page, in megapixels")
    expect(largest).to_have_value("100")
    largest.fill("1500")
    largest.press("Enter")
    expect(page.get_by_text("Saved", exact=True)).to_be_visible()
    assert server.store.largest_page() == 1_500_000_000
    page.reload()
    expect(largest).to_have_value("1500")
    page.set_viewport_size({"width": 375, "height": 900})
    assert soon(lambda: page.evaluate("document.documentElement.scrollWidth") <= 375)


def test_rescanned_is_not_said_without_knowing(page, server):
    page.goto(server.url + "/#/settings/libraries")
    there = page.get_by_role("region", name="Libraries").get_by_role("listitem").filter(has_text=re.compile("^Uploads"))
    expect(there).to_be_visible()
    page.route("**/api/libraries", lambda r: r.abort())
    with page.expect_response(lambda r: r.url.endswith("/scan")):
        there.get_by_role("button", name="Rescan Uploads", exact=True).click()
    page.wait_for_timeout(500)
    expect(there.get_by_text("Rescanned.")).to_have_count(0)
    page.problems.clear()


def test_rescan_a_library_for_changed_details(page, server):
    folder = server.uploads / "Changing"
    make_comic(folder / "Changing.cbz")
    (folder / "metadata.opf").write_text(OPF, "utf-8")
    scan(server.store, server.folders, "uploads")
    publisher = lambda: next(r["publisher"] for r in server.store.library({"id": "admin"}) if r["path"].endswith("Changing.cbz"))
    assert not publisher()
    page.goto(server.url + "/#/settings/libraries")
    there = page.get_by_role("region", name="Libraries").get_by_role("listitem").filter(has_text=re.compile("^Uploads"))
    (folder / "metadata.opf").write_text(OPF.replace("</metadata>", "<dc:publisher>Changed House</dc:publisher></metadata>"), "utf-8")
    there.get_by_role("button", name="Rescan Uploads", exact=True).click()
    expect(there.get_by_text("Rescanned.")).to_be_visible(timeout=15_000)
    assert publisher() == "Changed House"


def test_a_problem_with_a_library_leads_to_where_it_can_be_solved(page, server):
    (server.library.parent / "manga").mkdir(exist_ok=True)
    key = server.store.name_library("Manga", folder="manga")
    server.store.set("scan", {"active": False, "errors": {key: "The folder A/B cannot be read: Access is denied. Nothing was changed"}})
    page.goto(server.url + "/#/settings/panels")
    row = page.get_by_role("group", name="Manga")
    expect(row.get_by_text("The folder A/B cannot be read")).to_be_visible()
    row.get_by_role("link", name="See Manga in Libraries").click()
    there = page.get_by_role("region", name="Libraries").get_by_role("listitem").filter(has_text="Manga")
    expect(there).to_be_focused()
    expect(there).to_be_in_viewport()
    expect(there.get_by_text("The folder A/B cannot be read")).to_be_visible()
    there.get_by_role("button", name="Rescan Manga", exact=True).click()
    expect(there).to_be_focused()       # the button cannot be pressed for now
    expect(there.get_by_text("cannot be read")).to_have_count(0)
    expect(there.get_by_text("Rescanned.")).to_be_visible(timeout=15_000)
    expect(there.get_by_role("button", name="Rescan Manga", exact=True)).to_be_enabled()
    page.go_back()
    expect(page.get_by_role("heading", name="Panel finder")).to_be_visible()
    expect(row.get_by_role("link", name="See Manga in Libraries")).to_have_count(0)


def test_a_link_to_a_library_on_a_phone(page, server):
    server.store.set("scan", {"active": False, "errors": {"main": "The library folder is empty, so nothing was changed. Is it mounted?"}})
    page.set_viewport_size({"width": 375, "height": 700})
    page.goto(server.url + "/#/settings/libraries")
    expect(page.get_by_text("Is it mounted?", exact=False)).to_be_visible()     # what it shows is known from now on
    page.goto(server.url + "/#/settings/panels")
    expect(page.get_by_text("Is it mounted?.")).to_have_count(0)
    page.get_by_role("link", name="See Comics in Libraries").click()
    expect(page.get_by_role("region", name="Libraries").get_by_role("listitem").filter(has_text="Is it mounted?")).to_be_focused()


def test_how_sure_the_finder_must_be(page, server):
    server.store.set_finding(True)
    page.goto(server.url + "/#/settings/panels")
    row = page.get_by_role("group", name="Comics", exact=True)
    slider = row.get_by_role("slider", name="How sure the finder must be in Comics")
    expect(slider).to_have_value("85")
    expect(row.get_by_role("switch")).to_have_count(1)          # Find panels in new comics
    expect(row.get_by_text("85%", exact=True)).to_be_visible()
    slider.press("ArrowLeft")
    expect(row.get_by_text("80%", exact=True)).to_be_visible()
    wait_until(lambda: server.store.sureness("main", "pair") == 80)
    slider.press("Home")
    wait_until(lambda: server.store.sureness("main", "pair") == 70)
    slider.press("End")
    wait_until(lambda: server.store.sureness("main", "pair") == 90)
    # Dragged away and back, which is no change: what is set elsewhere still shows
    box = slider.bounding_box()
    page.mouse.move(box["x"] + box["width"] - 6, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=4)
    expect(row.get_by_text("80%", exact=True)).to_be_visible()
    page.mouse.move(box["x"] + box["width"] - 6, box["y"] + box["height"] / 2, steps=4)
    page.mouse.up()
    expect(row.get_by_text("90%", exact=True)).to_be_visible()
    server.store.set_sureness("main", "pair", 75)
    expect(slider).to_have_value("75")
    server.store.set_sureness("main", "pair", 90)
    expect(slider).to_have_value("90")


def test_choosing_the_panel_finder(page, server):
    models = server.store.data / "models"
    page.goto(server.url + "/#/settings/panels")
    choice = page.get_by_role("group", name="Find panels with")
    own, pair = choice.get_by_role("radio", name="PanelGlide’s own model"), choice.get_by_role("radio", name="Inkwell and Koharu")
    expect(pair).to_be_checked()
    if own.is_disabled():           # else this copy of the code has the model
        expect(choice.get_by_text("Missing from the models folder: panelglide.onnx.")).to_be_visible()
        expect(choice.get_by_role("link", name="How to get the models")).to_have_attribute("href", "https://github.com/rgathub/panelglide#panel-models")
    (models / "panelglide.onnx").touch()
    expect(own).to_be_enabled()
    expect(choice.get_by_text("Ready, from the models folder.")).to_have_count(2)
    slider = page.get_by_role("group", name="Comics", exact=True).get_by_role("slider")
    expect(slider).to_have_value("85")
    own.check()
    expect(own).to_be_checked()
    expect(slider).to_have_value("60")
    slider.press("Home")
    wait_until(lambda: server.store.sureness("main", "own") == 50)
    assert server.store.sureness("main", "pair") == 85 and server.store.get("finder") == "own"
    expect(page.get_by_role("group", name="Comics", exact=True).get_by_text("comics have the panels of another finder and do not follow this.")).to_be_visible()
    (models / "koharu.onnx").unlink()
    expect(pair).to_be_disabled()
    expect(choice.get_by_text("Missing from the models folder: koharu.onnx.")).to_be_visible()


def test_a_rescan_brings_older_comics_in_line(page, server):
    server.store.set_finding(True)
    page.goto(server.url + "/#/settings/panels")
    row = page.get_by_role("group", name="Comics", exact=True)
    expect(row.get_by_role("slider")).to_be_visible()
    expect(row.get_by_text("panels of another finder")).to_have_count(0)
    with server.store.db() as db:         # as a comic from an older version
        one = db.execute("UPDATE comics SET splits=NULL, finder=NULL WHERE id=(SELECT id FROM comics WHERE state='done' AND missing=0 AND kind='comic' LIMIT 1) RETURNING id").fetchone()[0]
    expect(row.get_by_text("1 comic has the panels of another finder and does not follow this. Rescan finds its panels again.")).to_be_visible()
    row.get_by_role("switch", name="Find panels in new comics").click()
    expect(row.get_by_text("1 comic has the panels of another finder and does not follow this. Switch on Find panels in new comics, then press Rescan to find its panels again.")).to_be_visible()
    row.get_by_role("switch", name="Find panels in new comics").click()
    expect(row.get_by_text("Rescan finds its panels again.")).to_be_visible()
    row.get_by_role("button", name="Rescan Comics", exact=True).click()
    wait_until(lambda: server.store.comic(one)["state"] != "done")
    expect(row.get_by_text("panels of another finder")).to_have_count(0)
    again = row.get_by_role("button", name="Rescan Comics", exact=True)
    expect(again).to_have_text("Waiting")       # until their panels are found, not only until its files were looked through
    expect(again).to_be_disabled()
    row.get_by_role("switch", name="Find panels in new comics").click()
    expect(again).to_have_text("Rescan")
    expect(again).to_be_enabled()


def test_the_panel_finder_says_if_it_is_off(page, server):
    server.store.set_finding(False)
    page.goto(server.url + "/#/settings/panels")
    row = page.get_by_role("group", name="Comics")
    expect(row.get_by_text("4 of 5 comics done. Off, 1 comic without panels.")).to_be_visible()
    with server.store.db() as db:
        db.execute("UPDATE comics SET state='done' WHERE title='Waiting'")
    expect(row.get_by_text("5 of 5 comics done. Off, so new comics get no panels.")).to_be_visible()
    server.store.set_finding(True)
    expect(row.get_by_text("5 of 5 comics done. Nothing left to do.")).to_be_visible()
    expect(row.get_by_role("switch", name="Find panels")).to_be_checked()


def test_the_panel_finder_switch_stays_while_it_is_saved(page, server):
    server.store.set_finding(False)
    page.goto(server.url + "/#/settings/panels")
    switch = page.get_by_role("switch", name="Find panels in new comics of Comics")
    held = []
    page.route("**/finding", held.append)
    switch.click()
    with page.expect_response(lambda r: r.url.endswith("/api/status")):
        pass        # the page asks every few seconds how things are
    page.wait_for_timeout(200)
    expect(switch).to_be_checked()
    held[0].continue_()
    wait_until(lambda: server.store.finding("main"))
    page.wait_for_timeout(500)
    expect(switch).to_be_checked()


def test_the_panel_finder_switch_goes_back_when_refused(page, server):
    server.store.set_finding(False)
    page.goto(server.url + "/#/settings/panels")
    switch = page.get_by_role("group", name="Comics").get_by_role("switch", name="Find panels")
    page.route("**/finding", lambda route: route.fulfill(status=500, json={"detail": "No"}))
    switch.click()
    expect(page.get_by_role("alert")).to_have_text("No")
    expect(switch).not_to_be_checked()
    page.problems.clear()       # the browser logs the refusal


def test_the_panel_finder_when_every_file_is_missing(page, server):
    with server.store.db() as db:
        db.execute("UPDATE comics SET missing=1")
    page.goto(server.url + "/#/settings")
    expect(page.get_by_role("group", name="Comics", exact=True).locator("small").first).to_have_text("No comics here now. 5 files missing.")
    page.get_by_role("link", name="5 files missing").click()
    expect(page.get_by_role("heading", name="5 comics")).to_be_visible()
    quiet(page, "410")


ALL = {"Reading": "reading", "Account": "account", "Libraries": "libraries", "Panel finder": "panels", "Match": "match", "Look-up": "lookup", "Users": "users", "Tags": "tags", "Languages": "languages", "Names": "names", "Check-up": "checkup", "Trash": "trash", "Activity": "activity"}


def test_the_settings_menu(page, server):
    page.goto(server.url + "/#/settings")
    menu = page.get_by_role("navigation", name="Settings")
    expect(page.get_by_role("heading", name="Panel finder")).to_be_visible()
    assert soon(lambda: menu.get_by_role("link").all_text_contents() == list(ALL))
    for name, place in ALL.items():
        menu.get_by_role("link", name=name).click()
        expect(page.locator("main h1")).to_have_text(name)
        expect(menu.locator("[aria-current]")).to_have_text(name)
        assert soon(lambda: page.url.endswith(f"/#/settings/{place}"))
        expect(page.get_by_role("link", name="Settings", exact=True)).to_have_count(1)      # the one at the top
    page.go_back()
    expect(page.locator("main h1")).to_have_text("Trash")
    page.reload()
    expect(page.locator("main h1")).to_have_text("Trash")
    menu.get_by_role("link", name="Users").click()
    page.get_by_role("link", name="Add a user").click()
    expect(menu.locator("[aria-current]")).to_have_text("Users")
    expect(page.locator("main h1")).to_have_text("Add a user")


def test_the_settings_menu_on_a_phone(page, server):
    page.set_viewport_size({"width": 375, "height": 812})
    page.goto(server.url + "/#/more")
    page.get_by_role("link", name="Settings").click()
    menu = page.get_by_role("navigation", name="Settings")
    expect(menu).to_be_visible()
    expect(page.get_by_role("heading", name="Panel finder")).to_be_hidden()
    for name in ALL:
        menu.get_by_role("link", name=name).click()
        expect(page.get_by_role("heading", name=name, exact=True)).to_be_visible()
        expect(menu).to_be_hidden()
        assert soon(lambda: page.evaluate("document.documentElement.scrollWidth") <= 375)
        page.locator("main").get_by_role("link", name="Settings", exact=True).click()
        expect(menu).to_be_visible()


def phone_menu(page, server):
    page.set_viewport_size({"width": 375, "height": 812})
    page.goto(server.url + "/#/more")
    page.locator("main").get_by_role("link", name="Settings").click()
    menu = page.get_by_role("navigation", name="Settings")
    expect(menu).to_be_visible()
    return menu


def test_back_from_a_part_of_settings_on_a_phone(page, server):
    menu, up = phone_menu(page, server), page.locator("main").get_by_role("link", name="Settings", exact=True)
    menu.get_by_role("link", name="Reading").click()
    expect(page.get_by_role("region", name="Reading")).to_be_focused()
    up.click()
    expect(menu.get_by_role("link", name="Reading")).to_be_focused()
    page.go_back()
    expect(page.get_by_role("navigation", name="More")).to_be_visible()       # not Reading again
    # From elsewhere, there is no menu behind it
    page.goto(server.url + "/#/library")
    page.goto(server.url + "/#/settings/users")
    page.get_by_role("link", name="Add a user").click()
    page.get_by_role("link", name="Users", exact=True).click()
    up.click()
    expect(menu).to_be_visible()


def test_the_menu_on_a_phone_asks_for_nothing(page, server):
    menu, asked = phone_menu(page, server), []
    page.on("request", lambda r: asked.append(r.url) if r.url.endswith("/api/status") else None)
    page.wait_for_timeout(3500)
    assert not asked
    with page.expect_request("**/api/status"):
        menu.get_by_role("link", name="Panel finder").click()


def test_a_way_back_from_an_address_that_is_not_for_them(page, server):
    make_kid(server, "West 1")
    sign_out(page, server)
    sign_in(page, NEW, "Kid")
    page.set_viewport_size({"width": 375, "height": 812})
    page.goto(server.url + "/#/settings/users/new")
    expect(page.get_by_role("heading", name="Reading", exact=True)).to_be_visible()
    page.locator("main").get_by_role("link", name="Settings", exact=True).click()
    expect(page.get_by_role("navigation", name="Settings")).to_be_visible()


def test_a_short_part_of_settings_does_not_scroll(page, server):
    page.set_viewport_size({"width": 1280, "height": 860})
    page.goto(server.url + "/#/settings/trash")
    expect(page.locator("main h1")).to_have_text("Trash")
    answered(page)      # what is still to come makes a page taller
    assert soon(lambda: page.evaluate("document.documentElement.scrollHeight") == 860)


def test_tags_of_files_beside_the_admins_own(page, server):
    key = make_kid(server, "Plain")
    server.store.tag(server.store.save_tag("comics"), [row(server, "West 2")["id"]], True)       # its file has the tag Comics
    west = f"{server.url}/#/comic/{row(server, 'West 1')['id']}"
    page.goto(west)
    expect(fact(page, "Tags")).to_have_text("Comics")
    server.store.tag(server.store.tags()[1]["id"], [row(server, "West 1")["id"]], True)
    page.reload()
    expect(fact(page, "Tags")).to_have_text("Kid, Comics")
    fact(page, "Tags").get_by_role("link", name="Comics").click()
    expect(page.get_by_role("link", name="West 2").first).to_be_visible()
    assert set(cards(page)) == {"West 1", "West 2"}
    page.goto(f"{server.url}/#/comic/{row(server, 'West 2')['id']}")
    expect(fact(page, "Tags")).to_have_text("comics")       # once, as the admin's own
    # Beside the admin's own under Settings, and only those can be chosen for a user
    page.goto(server.url + "/#/settings/tags")
    found = page.get_by_role("region", name="From your files")
    expect(found.get_by_role("listitem")).to_have_text(["Comics2 comicsRenameRemove", "Manga1 comicRenameRemove"])
    page.goto(f"{server.url}/#/settings/users/{key}")
    expect(page.get_by_role("group", name="Tags").get_by_label("Kid")).to_be_checked()
    expect(page.get_by_role("group", name="Tags").get_by_label("Manga")).to_have_count(0)


def test_a_tag_of_a_file_opens_nothing_to_a_child(page, server):
    make_kid(server, "West 1")
    sign_out(page, server)
    sign_in(page, NEW, "Kid")
    page.goto(f"{server.url}/#/comic/{row(server, 'West 1')['id']}")
    expect(fact(page, "Tags")).to_have_text("Comics")       # not Kid: only the admin sees that
    fact(page, "Tags").get_by_role("link", name="Comics").click()
    expect(page.get_by_role("heading", name="1 of 1 comic")).to_be_visible()       # West 2 has the tag, and stays hidden


def test_tags_of_files_are_about_the_library_in_the_top_bar(page, server):
    page.goto(server.url + "/#/settings/tags")
    found = page.get_by_role("region", name="From your files")
    expect(found.get_by_text("Listed are those in Comics.")).to_be_visible()
    found.get_by_role("link", name="Comics").click()
    expect(page.get_by_role("link", name="West 2").first).to_be_visible()
    assert set(cards(page)) == {"West 1", "West 2"}       # as many as it said
    page.go_back()
    expect(found).to_be_visible()
    page.get_by_label("Library", exact=True).select_option(label="Uploads")
    page.goto(server.url + "/#/settings/tags")
    expect(page.get_by_role("heading", name="Tags", exact=True)).to_be_visible()
    expect(found).to_have_count(0)       # it has no comics


def test_genres_that_do_not_load_say_so(page, server):
    page.route("**/api/comics*", lambda route: route.fulfill(status=500, json={"detail": "Broken"}))
    page.goto(server.url + "/#/settings/tags")
    page.reload()       # Home had them already
    expect(page.get_by_role("alert").filter(has_text="did not load")).to_be_visible()
    page.problems.clear()       # the browser logs the refused request


def test_the_tags_line_follows_the_picker(page, server):
    server.store.tag(server.store.save_tag("Kid"), [row(server, "West 1")["id"]], True)
    page.goto(f"{server.url}/#/comic/{row(server, 'West 2')['id']}")
    expect(fact(page, "Tags")).to_have_text("Comics")
    page.get_by_role("button", name="Tags").click()
    page.get_by_role("group", name="Tags").get_by_label("Kid").check()       # its first
    expect(fact(page, "Tags")).to_have_text("Kid, Comics")
    slow = []
    page.route("**/api/tags", lambda route: (slow.append(1), page.wait_for_timeout(600), route.continue_()) if route.request.method == "GET" else route.continue_())
    page.get_by_label("New tag").fill("Later")
    page.get_by_role("button", name="Create and add").click()
    expect(fact(page, "Tags")).to_have_text("Kid, Later, Comics")
    assert slow


def test_the_form_of_a_user_starts_from_what_is_saved_now(page, server):
    kid = make_kid(server, "West 1")
    page.goto(server.url + "/#/settings/users")
    expect(page.get_by_role("link", name="Kid", exact=True)).to_be_visible()
    with server.store.db() as db:       # on another device
        db.execute("UPDATE users SET disabled=1 WHERE id=?", (kid,))
    page.route("**/api/users", lambda route: (page.wait_for_timeout(700), route.continue_()))
    page.get_by_role("link", name="Kid", exact=True).click()
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.get_by_text("Saved", exact=True)).to_be_visible()
    with server.store.db() as db:
        assert db.execute("SELECT disabled FROM users WHERE id=?", (kid,)).fetchone()[0] == 1


def test_the_keyboard_works_in_the_sign_in_over_an_open_menu(page, server):
    page.goto(server.url + "/#/series/west")
    more = page.get_by_role("button", name="More for West", exact=True)
    expect(more).to_be_visible()
    with server.store.db() as db:
        db.execute("DELETE FROM sessions")
    more.click()
    form = page.get_by_role("dialog", name="Sign in")
    expect(form).to_be_visible()
    form.get_by_label("Name").focus()
    page.keyboard.press("Tab")
    expect(form.get_by_label("Password")).to_be_focused()
    page.problems.clear()       # the browser logs the refusal


def test_rescan_without_finding_panels(page, server):
    """What is new can be read whole, and its panels are found when one asks for it."""
    page.goto(server.url + "/#/settings/libraries")
    row = page.get_by_role("region", name="Libraries").get_by_role("listitem").filter(has_text=re.compile("^Uploads"))
    quiet = row.get_by_role("button", name="Rescan Uploads without finding panels")
    expect(row).to_be_visible()
    library = next(one["id"] for one in server.store.libraries() if one["name"] == "Uploads")
    server.store.set_finding(False)
    page.reload()
    expect(row).to_be_visible()
    expect(quiet).to_have_count(0)      # it is what Rescan does then
    server.store.set_finding(True, library)
    page.reload()
    try:
        make_comic(server.uploads / "Quiet" / "Quiet.cbz", colour=33)
        quiet.click()
        expect(row.get_by_text("Rescanned. New and changed files are in.")).to_be_visible(timeout=15_000)
        assert server.store.claim() is None

        page.goto(server.url + "/#/settings/panels")
        finder = page.get_by_role("group", name="Uploads")
        expect(finder).to_contain_text("1 comic waits until you press Rescan.")
        expect(finder).not_to_contain_text("Getting ready.")
        page.goto(server.url + "/#/comic/" + next(r["id"] for r in server.store.library({"id": "admin"}) if r["title"] == "Quiet"))
        expect(page.get_by_role("button", name="Find panels", exact=True)).to_be_visible()

        page.goto(server.url + "/#/settings/libraries")
        row.get_by_role("button", name="Rescan Uploads", exact=True).click()
        expect(row.get_by_text("Rescanned. New and changed files are in.")).to_be_visible(timeout=15_000)
        assert server.store.claim()["title"] == "Quiet"
        page.set_viewport_size({"width": 375, "height": 900})
        assert soon(lambda: page.evaluate("document.documentElement.scrollWidth") <= 375)
    finally:
        server.store.set_finding(False)


def test_seeing_scan_progress_without_being_the_admin(page, server):
    key = make_kid(server, "Plain")
    page.goto(f"{server.url}/#/settings/users/{key}")
    page.get_by_role("button", name="All comics").click()
    page.get_by_label("May see scan progress, of the libraries they see").check()
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_text("Saved")).to_be_visible()
    # The admin has the same under Panel finder
    page.goto(server.url + "/#/settings")
    expect(page.get_by_role("link", name="Panel finder")).to_be_visible()
    expect(page.get_by_role("link", name="Scan progress")).to_have_count(0)
    sign_out(page, server)
    sign_in(page, NEW, "Kid")
    page.set_viewport_size({"width": 403, "height": 860})
    page.goto(server.url + "/#/settings")
    page.get_by_role("link", name="Scan progress").click()
    expect(page.get_by_role("heading", name="Scan progress", level=1)).to_be_visible()
    row = page.get_by_role("group", name="Comics", exact=True)
    expect(row.get_by_text(re.compile(r"\d+ of \d+ comics done\."))).to_be_visible()
    expect(row.get_by_role("progressbar")).to_be_visible()
    region = page.get_by_role("region", name="Scan progress")
    for role in ("button", "switch", "slider"):
        expect(region.get_by_role(role)).to_have_count(0)
    # What is worked on can be hidden from them
    expect(row.get_by_text("4 of 5 comics done. Waiting for its turn.")).to_be_visible()
    # Without the right it is gone
    server.store.save_user(key, watch=False)
    page.goto(server.url + "/#/settings")
    page.reload()
    expect(page.get_by_role("link", name="Account")).to_be_visible()
    expect(page.get_by_role("link", name="Scan progress")).to_have_count(0)
