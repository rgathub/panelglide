"""Finding chapters, searching, highlighting and keeping a book, in the browser."""
import pytest
from epubs import epub
from test_book_reader import ADMIN, books, novel, opened, place, quiet, seen  # noqa: F401
from test_chapters import NCX
from test_reader import browser, expect, page, server, wait_until  # noqa: F401

from panelglide.scan import scan

pytestmark = pytest.mark.browser

SELECT = """(words) => { const all = document.createTreeWalker(document.querySelector('.text'), NodeFilter.SHOW_TEXT);
  for (let n = all.nextNode(); n; n = all.nextNode()) { const i = n.data.indexOf(words); if (i < 0) continue;
    const r = document.createRange(); r.setStart(n, i); r.setEnd(n, i + words.length); getSelection().removeAllRanges(); getSelection().addRange(r); return; } }"""
DRAWN = "(name) => [...CSS.highlights.get(name) ?? []].map((r) => r.toString())"


def drawn(page, name):
    return page.evaluate(DRAWN, name)


def middle(page, name):
    """The middle of what is drawn, on the screen."""
    return page.evaluate("(name) => { const r = [...CSS.highlights.get(name)][0].getClientRects()[0]; return [r.x + r.width / 2, r.y + r.height / 2]; }", name)


def test_searching_goes_there_and_back(page, books):
    opened(page, books)
    page.keyboard.press("/")
    field = page.get_by_label("Words to find")
    expect(field).to_be_focused()
    field.fill("SECOND 17")
    panel = page.get_by_role("dialog", name="Search in the book")
    expect(panel.get_by_role("status")).to_have_text("1 place")
    expect(panel.locator("li")).to_contain_text("Second 17: other words")
    panel.locator("li button").click()
    expect(page.locator(".text h1")).to_have_text("The middle")
    wait_until(lambda: any(s.startswith("Second 17") for s in seen(page)))
    assert drawn(page, "lit-found") == ["Second 17"]
    page.wait_for_timeout(700)
    assert place(books) is None
    # What was found is still there
    page.get_by_role("button", name="Search in the book").click()
    expect(panel.locator("li")).to_have_count(1)
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Back to where you were").click()
    expect(page.locator(".text h1")).to_have_text("The start")
    assert drawn(page, "lit-found") == []


def test_searching_for_what_is_not_there(page, books):
    opened(page, books)
    page.get_by_role("button", name="Search in the book").click()
    page.get_by_label("Words to find").fill("zebra")
    page.keyboard.press("Enter")
    expect(page.get_by_text("Nothing found")).to_be_visible()


def test_highlighting_with_a_note(page, books):
    opened(page, books)
    page.evaluate(SELECT, "First 1: some words")
    page.get_by_role("button", name="Highlight in green").click()
    box = page.get_by_role("dialog", name="Highlight")
    box.get_by_role("button", name="Add note").click()
    page.get_by_label("Note", exact=True).fill("Remember this")
    page.get_by_role("button", name="Save note").click()
    expect(box).to_contain_text("Remember this")
    box.get_by_role("button", name="Done").click()
    assert drawn(page, "lit-green") == ["First 1: some words"]
    wait_until(lambda: [(h["text"], h["color"], h["note"], h["chapter"], h["panel"]) for h in books.store.highlights("admin")] == [("First 1: some words", "green", "Remember this", 0, 2)])

    page.reload()
    wait_until(lambda: drawn(page, "lit-green") == ["First 1: some words"])
    before = seen(page)
    page.mouse.click(*middle(page, "lit-green"))
    expect(box).to_contain_text("Remember this")
    box.get_by_role("button", name="Blue").click()
    wait_until(lambda: drawn(page, "lit-blue") == ["First 1: some words"] and not drawn(page, "lit-green"))
    page.keyboard.press("Escape")
    expect(box).to_have_count(0)
    assert seen(page) == before      # no page was turned

    page.goto(f"{books.url}/#/comic/{books.key}")
    marks = page.get_by_role("region", name="Highlights")
    expect(marks).to_contain_text("First 1: some words")
    expect(page.get_by_label("Library", exact=True).locator("option:checked")).to_have_text("Uploads")      # that of the book
    page.goto(f"{books.url}/#/bookmarks")
    expect(page.get_by_role("heading", name="1 highlight")).to_be_visible()
    page.get_by_role("link", name="Open “First 1: some words” in A novel").click()
    wait_until(lambda: drawn(page, "lit-blue") == ["First 1: some words"])
    page.mouse.click(*middle(page, "lit-blue"))
    box.get_by_role("button", name="Remove").click()
    wait_until(lambda: books.store.highlights("admin") == [] and drawn(page, "lit-blue") == [])


def test_letting_go_of_selected_text_turns_no_page(page, books):
    opened(page, books)
    before = seen(page)
    page.evaluate(SELECT, "First 2: some")
    expect(page.get_by_role("group", name="Selected text")).to_be_visible()
    page.mouse.click(1300, 400)
    expect(page.get_by_role("group", name="Selected text")).to_have_count(0)
    assert seen(page) == before
    page.mouse.click(1300, 400)
    wait_until(lambda: seen(page) != before)


@pytest.fixture
def plain(server):
    text = "".join(f"<p>Chapter {n}</p>" + f"<p>Words of chapter {n}. {'More of them. ' * 60}</p>" * 6 for n in range(1, 6))
    epub(server.uploads / "bare.epub", {"a.xhtml": text}, metadata="<dc:title>Bare book</dc:title>")
    scan(server.store, server.folders, "uploads")
    server.key = next(r["id"] for r in server.store.library(ADMIN) if r["title"] == "Bare book")
    return server


def test_finding_the_chapters_of_a_book(page, plain):
    page.goto(f"{plain.url}/#/read/{plain.key}")
    page.get_by_role("button", name="Contents", exact=True).click()
    panel = page.get_by_role("dialog", name="Contents")
    expect(panel.locator("li")).to_have_count(1)
    panel.get_by_role("button", name="Find chapters").click()
    expect(panel.locator("li")).to_have_count(5)
    expect(panel).to_contain_text("PanelGlide made this list")
    panel.get_by_role("button", name="Chapter 4").click()
    wait_until(lambda: "Chapter 4" in seen(page))
    expect(page.get_by_role("status").filter(has_text="Chapter 4, page")).to_be_attached()
    page.get_by_role("button", name="Contents", exact=True).click()
    expect(panel.locator("[aria-current]")).to_have_text("Chapter 4")
    panel.get_by_role("button", name="Remove this list").click()
    expect(panel.locator("li")).to_have_count(1)
    expect(panel.get_by_role("button", name="Find chapters")).to_be_visible()


def test_finding_them_on_the_page_of_the_book(page, plain):
    page.goto(f"{plain.url}/#/comic/{plain.key}")
    page.get_by_role("button", name="Find chapters").click()
    expect(page.get_by_text("5 chapters, found by PanelGlide")).to_be_visible()
    page.get_by_role("button", name="Remove this list").click()
    expect(page.get_by_text("None in the book, or a very short one")).to_be_visible()
    page.problems.clear()       # it has no cover


def test_a_book_with_a_good_table_offers_nothing(page, books):
    longer = NCX.replace("</navMap>", '<navPoint id="z"><navLabel><text>More</text></navLabel><content src="c2.xhtml"/></navPoint></navMap>')
    epub(books.uploads / "good.epub", {f"c{n}.xhtml": f"<h1>Part {n}</h1><p>{'Some words. ' * 300}</p>" for n in range(3)}, {"toc.ncx": longer}, metadata="<dc:title>Good book</dc:title>")
    scan(books.store, books.folders, "uploads")
    key = next(r["id"] for r in books.store.library(ADMIN) if r["title"] == "Good book")
    with page.expect_event("console", lambda m: "422" in m.text), page.expect_response(lambda r: r.url.endswith("/contents")):      # it has no cover
        page.goto(f"{books.url}/#/comic/{key}")
    expect(page.get_by_role("button", name="Keep on this device")).to_be_visible()
    expect(page.get_by_role("button", name="Find chapters")).to_have_count(0)
    page.problems.clear()


def test_finding_the_chapters_of_a_library(page, plain):
    page.goto(f"{plain.url}/#/settings/libraries")
    page.get_by_role("button", name="Find chapters in").first.click()
    expect(page.get_by_text("Chapters found in 1 book")).to_be_visible(timeout=15_000)


def test_keeping_a_book_that_shows_code(page, server):
    code = '<pre>&lt;img src="https://example.com/logo.png"&gt; and src="x.js" or src="http://["</pre>'
    epub(server.uploads / "code.epub", {"a.xhtml": f"<h1>Code</h1>{code}<p>{'Some words. ' * 300}</p>"}, metadata="<dc:title>Code book</dc:title>")
    scan(server.store, server.folders, "uploads")
    key = next(r["id"] for r in server.store.library(ADMIN) if r["title"] == "Code book")
    page.goto(f"{server.url}/#/comic/{key}")
    page.get_by_role("button", name="Keep on this device").click()
    expect(page.get_by_role("button", name="Remove from this device")).to_be_visible(timeout=20_000)
    page.problems.clear()       # it has no cover


def test_a_book_without_a_connection(page, books):
    page.goto(f"{books.url}/#/comic/{books.key}")
    page.get_by_role("button", name="Keep on this device").click()
    expect(page.get_by_role("button", name="Remove from this device")).to_be_visible(timeout=20_000)
    page.context.set_offline(True)
    page.goto("about:blank")
    page.goto(f"{books.url}/")
    expect(page.get_by_role("heading", name="No connection")).to_be_visible(timeout=15_000)
    page.get_by_role("link", name="Read A novel").click()
    expect(page.locator(".text h1")).to_have_text("The start")
    page.keyboard.press("/")
    page.get_by_label("Words to find").fill("look at the note")
    page.locator(".searching li button").click()
    expect(page.locator(".text h1")).to_have_text("The middle")
    picture = page.get_by_alt_text("A house")
    wait_until(lambda: picture.evaluate("(i) => i.complete && i.naturalWidth > 0"))
    page.get_by_role("button", name="Contents", exact=True).click()
    expect(page.get_by_role("dialog", name="Contents").locator("li").first).to_be_visible()
    page.keyboard.press("Escape")
    page.evaluate(SELECT, "Second 0: other")
    page.get_by_role("button", name="Highlight in pink").click()
    page.goto("about:blank")
    page.goto(f"{books.url}/#/read/{books.key}/at/1/0")
    wait_until(lambda: drawn(page, "lit-pink") == ["Second 0: other"])
    assert books.store.highlights("admin") == []
    page.context.set_offline(False)
    page.goto("about:blank")
    page.goto(f"{books.url}/")
    wait_until(lambda: [h["text"] for h in books.store.highlights("admin")] == ["Second 0: other"])
    page.problems.clear()       # requests that failed without a connection


@pytest.mark.parametrize("flow", ["pages", "scroll"])
def test_progress_agrees_with_the_chapters_that_were_found(page, plain, flow):
    page.goto(f"{plain.url}/#/read/{plain.key}")
    if flow == "scroll":
        page.get_by_role("button", name="Text and layout").click()
        page.get_by_text("Scroll", exact=True).click()
        page.keyboard.press("Escape")
    page.get_by_role("button", name="Contents", exact=True).click()
    panel = page.get_by_role("dialog", name="Contents")
    panel.get_by_role("button", name="Find chapters").click()
    panel.get_by_role("button", name="Chapter 4").click()
    expect(page.get_by_role("status").filter(has_text="Chapter 4")).to_be_attached()
    share = page.locator(".where").inner_text().split(" ")[-1]
    page.keyboard.press("b")
    page.keyboard.press("Enter")
    wait_until(lambda: page.wait_for_timeout(20) or next(r for r in plain.store.library({"id": "admin"}) if r["id"] == plain.key)["share"])
    page.goto(f"{plain.url}/#/comic/{plain.key}")
    expect(page.locator("dt", has_text="Progress").locator("+ dd")).to_have_text(f"{share}, Chapter 4 (4 of 5)")
    expect(page.locator("dt", has_text="Chapters").locator("+ dd")).to_have_text("5")
    expect(page.get_by_role("region", name="Bookmarks")).to_contain_text("Chapter ")
    page.get_by_role("button", name="Remove this list").click()
    expect(page.locator("dt", has_text="Progress").locator("+ dd")).to_have_text(share)
    page.goto(f"{plain.url}/#/")
    expect(page.get_by_role("link", name=f"Continue reading Bare book, {share} read")).to_be_visible()
    quiet(page, "422")


def test_scrolling_names_the_chapter_the_reader_names(page, plain):
    plain.store.keep_contents(plain.store.comic(plain.key)["fingerprint"], [{"title": f"Chapter {n + 1}", "chapter": 0, "to": "", "panel": n * 7, "depth": 0} for n in range(5)])
    page.goto(f"{plain.url}/#/read/{plain.key}")
    page.get_by_role("button", name="Text and layout").click()
    page.get_by_text("Scroll", exact=True).click()
    page.keyboard.press("Escape")
    page.wait_for_timeout(700)      # it goes back to the place once the new layout is there
    # The next heading is on the screen, a little below its top
    page.evaluate("""() => { const s = document.querySelector('.sheet'), h = document.querySelector('.text [data-p="14"]');
      s.scrollTop += h.getBoundingClientRect().top - s.getBoundingClientRect().top - 150; }""")
    wait_until(lambda: page.wait_for_timeout(20) or place(plain))
    expect(page.get_by_role("status").filter(has_text="Chapter 2")).to_be_attached()
    page.goto(f"{plain.url}/#/comic/{plain.key}")
    expect(page.locator("dt", has_text="Progress").locator("+ dd")).to_contain_text("Chapter 2 (2 of 5)")
    quiet(page, "422")


def test_contents_pressed_as_the_controls_leave_stays_open(page, plain):
    page.goto(f"{plain.url}/#/read/{plain.key}")
    contents = page.locator(".controls.lower button", has_text="Contents")
    expect(contents).to_be_visible()
    expect(page.locator(".hushed")).to_be_attached(timeout=8000)       # they leave by themselves
    contents.dispatch_event("click")                                   # and were still fading when it was pressed
    expect(page.locator(".book-panel")).to_be_visible()
    expect(page.locator(".hushed")).not_to_be_attached()
    quiet(page, "422")
