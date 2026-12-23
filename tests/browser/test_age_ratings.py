"""Rating comics by age, and the limit of a user."""
import pytest

from test_covers import button, cover, menu, more, shelf
from test_reader import browser, expect, page, row, server, sign_in, wait_until  # noqa: F401
from test_users import NEW, cards, sign_out

pytestmark = pytest.mark.browser


def rate(server, age, *titles):
    server.store.rate([row(server, t)["id"] for t in titles], age)


def given(server, title):
    return server.store.comic(row(server, title)["id"])["age_set"]


def test_a_child_with_an_age_limit(page, server):
    rate(server, 17, "East 1")
    page.goto(server.url + "/#/series/west")
    button(page, "More for West").click()
    button(page, "Age rating").click()
    picker = page.get_by_role("group", name="Age rating")
    picker.get_by_role("button", name="10+", exact=True).click()
    expect(button(page, "Age rating: 10+")).to_be_visible()
    expect(picker.get_by_role("button", name="10+", exact=True)).to_have_attribute("aria-pressed", "true")
    assert [given(server, t) for t in ("West 1", "West 2", "Plain")] == [10, 10, None]
    page.goto(server.url + "/#/settings/users/new")
    page.get_by_label("Name").fill("Kid")
    page.get_by_label("Password").fill(NEW)
    page.get_by_role("group", name="Comics they see").get_by_role("button", name="All comics", exact=True).click()
    expect(page.get_by_label("Also show comics without a rating")).to_have_count(0)
    page.get_by_label("Age limit").select_option(label="Teen 13+")
    expect(page.get_by_label("Also show comics without a rating")).not_to_be_checked()
    button(page, "Add user").click()
    expect(page.get_by_role("heading", name="Kid")).to_be_visible()
    expect(page.get_by_text("Kid can see 2 comics")).to_be_visible()
    expect(page.get_by_text("2 more are hidden because they have no rating")).to_be_visible()
    page.get_by_label("Also show comics without a rating").check()
    button(page, "Save").click()
    expect(page.get_by_text("Kid can see 4 comics")).to_be_visible()
    page.goto(server.url + "/#/settings/users")
    expect(page.get_by_text("Sees all comics, up to Teen 13+: 4 comics")).to_be_visible()

    sign_out(page, server)
    sign_in(page, NEW, "Kid")
    page.goto(server.url + "/#/library")
    assert cards(page) == ["Plain", "Waiting", "West 1", "West 2"]
    page.goto(f"{server.url}/#/comic/{row(server, 'West 1')['id']}")
    expect(page.locator("dl").get_by_text("10+", exact=True)).to_be_visible()
    expect(page.get_by_role("button", name="Age rating")).to_have_count(0)


def test_no_limit_again(page, server):
    key = server.store.save_user(name="Kid", password=NEW, tag_access="all", age_limit=10)
    page.goto(f"{server.url}/#/settings/users/{key}")
    expect(page.get_by_label("Age limit")).to_have_value("10")
    page.get_by_label("Age limit").select_option(label="No limit")
    button(page, "Save").click()
    expect(page.get_by_text("Kid can see 5 comics")).to_be_visible()
    assert server.store.user(key)["age_limit"] is None


def test_work_through_the_comics_without_a_rating(page, server):
    rate(server, 0, "West 1")
    page.goto(server.url + "/#/library")
    page.get_by_label("Show", exact=True).select_option("age:")
    expect(page.get_by_role("heading", name="4 of 5 comics")).to_be_visible()
    button(page, "Select").click()
    for title in ("East 1", "Plain"):
        page.get_by_role("checkbox", name=title).check()
    bar = page.get_by_role("group", name="Selected comics")
    bar.get_by_role("button", name="Age rating").click()
    bar.get_by_role("group", name="Age rating").get_by_role("button", name="Mature 17+").click()
    expect(page.get_by_role("heading", name="2 of 5 comics")).to_be_visible()
    expect(bar).to_contain_text("0 selected")
    page.get_by_label("Show", exact=True).select_option("age:17")
    expect(page.get_by_role("heading", name="2 of 5 comics")).to_be_visible()
    assert cards(page) == ["East 1", "Plain"]


def test_go_back_to_what_the_file_says(page, server):
    with server.store.db() as db:
        db.execute("UPDATE comics SET age=13 WHERE title='Plain'")
    rate(server, 18, "Plain")
    page.goto(f"{server.url}/#/comic/{row(server, 'Plain')['id']}")
    button(page, "Age rating: Adults 18+").click()
    page.get_by_role("button", name="As the file says (Teen 13+)").click()
    expect(button(page, "Age rating: Teen 13+")).to_be_visible()
    assert given(server, "Plain") is None


def test_rate_from_a_cover_on_a_phone(browser, server):
    context = browser.new_context(viewport={"width": 375, "height": 667}, has_touch=True, is_mobile=True)
    page = context.new_page()
    page.goto(server.url)
    sign_in(page)
    button(page, "More for Plain").first.tap()
    menu(page).get_by_role("button", name="Age rating").tap()
    everyone = menu(page).get_by_role("button", name="Everyone", exact=True)
    everyone.scroll_into_view_if_needed()
    box = everyone.bounding_box()
    assert box["height"] >= 40 and box["x"] >= 0 and box["x"] + box["width"] <= 375
    everyone.tap()
    expect(menu(page).get_by_role("button", name="Age rating: Everyone")).to_be_visible()
    wait_until(lambda: given(server, "Plain") == 0)
    context.close()


def test_the_keyboard_goes_on_after_rating_what_then_leaves_the_list(page, server):
    page.goto(server.url + "/#/library")
    page.get_by_label("Show", exact=True).select_option("age:")
    button(page, "Select").click()
    page.get_by_role("checkbox", name="Plain").check()
    bar = page.get_by_role("group", name="Selected comics")
    bar.get_by_role("button", name="Age rating").click()
    bar.get_by_role("button", name="Teen 13+").focus()
    page.keyboard.press("Enter")
    expect(bar).to_contain_text("0 selected")
    expect(bar.get_by_role("button", name="Done")).to_be_focused()
    page.get_by_role("checkbox", name="East 1").check()
    expect(bar.get_by_role("button", name="Age rating")).to_have_attribute("aria-expanded", "false")
