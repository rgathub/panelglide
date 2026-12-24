"""Star ratings, and the look of books."""
import pytest
from test_book_reader import books, opened, seen  # noqa: F401
from test_covers import button
from test_offline import keep
from test_reader import browser, expect, page, row, server, wait_until  # noqa: F401 (fixtures)
from test_users import cards

pytestmark = pytest.mark.browser
ADMIN = {"id": "admin"}


def own(server, title):
    return next(r["own_stars"] for r in server.store.library(ADMIN) if r["title"] == title)


def test_rate_on_the_page(page, server):
    with server.store.db() as db:
        db.execute("UPDATE comics SET stars=3.5 WHERE title='West 1'")
    page.goto(f"{server.url}/#/comic/{row(server, 'West 1')['id']}")
    stars = page.get_by_role("group", name="Your rating")
    expect(page.get_by_text("From the file")).to_be_visible()
    expect(page.get_by_role("img", name="3.5 of 5 stars")).to_be_visible()
    stars.get_by_role("button", name="4 stars").click()
    expect(stars.get_by_role("button", name="4 stars")).to_have_attribute("aria-pressed", "true")
    expect(stars.locator(".full")).to_have_count(4)
    wait_until(lambda: own(server, "West 1") == 4)
    expect(page.get_by_text("From the file")).to_have_count(0)
    page.reload()
    stars.get_by_role("button", name="4 stars").click()        # the same again takes it away
    wait_until(lambda: own(server, "West 1") is None)
    expect(page.get_by_text("From the file")).to_be_visible()


def test_rate_at_the_end(page, server):
    page.goto(f"{server.url}/#/read/{row(server, 'West 1')['id']}")
    expect(page.get_by_role("region", name="West 1")).to_be_visible()
    ended = page.get_by_role("dialog", name="Finished")
    for _ in range(30):
        if ended.count():
            break
        page.keyboard.press("ArrowRight")
        page.wait_for_timeout(60)
    ended.get_by_role("button", name="5 stars").click()
    expect(ended.locator(".rate .full")).to_have_count(5)
    wait_until(lambda: own(server, "West 1") == 5)
    ended.get_by_role("button", name="Back").click()
    expect(ended).to_have_count(0)
    page.keyboard.press("ArrowRight")
    expect(ended.locator(".rate .full")).to_have_count(5)       # it is still known


def test_sort_filter_and_rate_several(page, server):
    page.goto(server.url + "/#/library")
    expect(page.locator(".rated")).to_have_count(0)
    button(page, "Select").click()
    for title in ("Plain", "West 2"):
        page.get_by_role("checkbox", name=title).check()
    button(page, "Your rating").click()
    page.get_by_role("group", name="Your rating").get_by_role("button", name="3 stars").click()
    wait_until(lambda: (own(server, "Plain"), own(server, "West 2"), own(server, "West 1")) == (3, 3, None))
    button(page, "Done").click()
    server.store.give_stars(ADMIN, [row(server, "West 1")["id"]], 5)
    page.reload()
    page.get_by_label("Sort by").select_option("rating")
    expect(page.locator(".rated").first).to_have_text("★ 5")
    assert cards(page)[:3] == ["West 1", "Plain", "West 2"]
    page.get_by_label("Show", exact=True).select_option("stars:4")
    expect(page.get_by_role("heading", name="1 of 5 comics")).to_be_visible()
    expect(page.get_by_role("list", name="Filters")).to_contain_text("4 stars and up")
    page.get_by_label("Show", exact=True).select_option("stars:")
    expect(page.get_by_role("heading", name="2 of 5 comics")).to_be_visible()
    page.goto(server.url + "/#/stats")
    rated = page.get_by_role("region", name="Your year").locator("section", has_text="Rated highest")
    expect(rated.locator("li").first).to_have_text("West 1★ 5")
    assert sorted(rated.locator("li").all_text_contents()[1:]) == ["Plain★ 3", "West 2★ 3"]


def test_justified_text(page, books):  # noqa: F811
    opened(page, books)
    align = lambda what: page.locator(what).first.evaluate("(e) => getComputedStyle(e).textAlign")
    assert align(".text p") == "start"
    button(page, "Text and layout").click()
    page.get_by_role("group", name="Alignment").get_by_role("button", name="Justified").click()
    assert (align(".text p"), align(".text h1")) == ("justify", "start")
    page.evaluate("() => { document.querySelector('.text p').className = 'b-c'; }")
    assert align(".text p") == "center"         # as the book has it
    page.reload()
    expect(page.locator(".book")).to_have_attribute("data-align", "justify")


@pytest.mark.parametrize("name, family", [("Literata", "Literata Variable"), ("Lora", "Lora Variable"), ("Atkinson Hyperlegible", "Atkinson Hyperlegible Next Variable"), ("OpenDyslexic", "OpenDyslexic")])
def test_fonts_come_when_they_are_chosen(page, books, name, family):  # noqa: F811
    asked = []
    page.on("request", lambda r: asked.append(r.url) if ".woff" in r.url and "barlow" not in r.url else None)
    opened(page, books, "/at/0/12")
    assert not asked and "First 11: so" in seen(page)
    button(page, "Text and layout").click()
    page.get_by_label("Font", exact=True).select_option(label=name)
    page.wait_for_function("(f) => [...document.fonts].some((x) => x.family.replaceAll('\"', '') === f && x.status === 'loaded')", arg=family)
    page.wait_for_timeout(200)
    assert asked and page.locator(".text p").first.evaluate("(e) => getComputedStyle(e).fontFamily").replace('"', "").startswith(family)
    screens = page.evaluate("""() => { const s = document.querySelector('.sheet'); return Math.round((s.scrollWidth + 48) / (s.clientWidth + 48)); }""")
    expect(page.locator("p.unseen[role=status]")).to_contain_text(f"of {screens} in this chapter")       # counted with the new font
    assert "First 11: so" in seen(page)
    page.keyboard.press("Escape")
    page.reload()
    expect(page.locator(".book")).to_have_attribute("data-font", {"Atkinson Hyperlegible": "atkinson", "OpenDyslexic": "dyslexic"}.get(name, name.lower()))


def test_other_fonts_do_not_move_the_text(page, books):  # noqa: F811
    page.evaluate("() => localStorage.setItem('panelglide', JSON.stringify({ ...JSON.parse(localStorage.panelglide ?? '{}'), book: { flow: 'scroll' } }))")
    page.reload()
    opened(page, books)
    page.wait_for_timeout(500)
    page.mouse.move(700, 400)
    page.mouse.wheel(0, 437)
    page.wait_for_timeout(500)
    top = page.evaluate("() => document.querySelector('.sheet').scrollTop")
    assert top > 300
    page.evaluate("() => document.fonts.load('600 16px Barlow', '\u1ea1')")      # as for a name in the bar
    page.wait_for_timeout(400)
    assert page.evaluate("() => document.querySelector('.sheet').scrollTop") == top


def test_a_chosen_font_is_there_without_a_connection(page, books):  # noqa: F811
    saved = "async () => (await (await caches.open('app')).keys()).map((r) => new URL(r.url).pathname).filter((p) => /literata|lora|dyslexic|atkinson/.test(p))"
    keep(page, books, "A novel")
    page.reload()
    wait_until(lambda: page.evaluate("navigator.serviceWorker.controller !== null"))
    assert page.evaluate(saved) == []       # not all of them for everyone
    expect(page.get_by_role("button", name="Remove from this device")).to_be_visible()      # else the app, still starting, saves its own settings over these
    page.evaluate("() => localStorage.setItem('panelglide', JSON.stringify({ ...JSON.parse(localStorage.panelglide ?? '{}'), book: { font: 'literata' } }))")
    page.reload()
    opened(page, books)
    wait_until(lambda: any("literata-latin-wght-normal" in p for p in page.evaluate(saved)))
    assert not any("lora" in p for p in page.evaluate(saved))
    page.context.set_offline(True)
    page.reload()
    expect(page.locator(".text h1")).to_be_visible(timeout=15_000)
    page.wait_for_function("() => [...document.fonts].some((f) => f.family.includes('Literata') && f.status === 'loaded')")
    page.problems.clear()
