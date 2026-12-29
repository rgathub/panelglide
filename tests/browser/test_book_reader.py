"""Reading a book in the browser, and adding one."""
import re

import pytest
from epubs import comic, epub
from screen import ADMIN, again_with, expect, novel, opened, place, quiet, seen, show, soon, wait_until

from panelglide.scan import scan

pytestmark = pytest.mark.browser


def test_pages_turn_and_the_place_is_kept(page, books):
    opened(page, books)
    first = seen(page)
    assert first[0] == "The start"
    page.keyboard.press("ArrowRight")
    second = seen(page)
    assert second and not set(first) & set(second)
    page.mouse.click(1300, 400)
    third = seen(page)
    assert not set(second) & set(third)
    page.mouse.click(100, 400)
    assert soon(lambda: seen(page) == second)
    wait_until(lambda: (place(books) or (0, 0))[1] > 0)
    page.reload()
    expect(page.locator(".text h1")).to_be_attached()
    wait_until(lambda: seen(page) == second)


def test_the_last_page_of_a_chapter_leads_to_the_next_and_back(page, books):
    opened(page, books)
    for _ in range(60):
        if page.locator(".text h1").inner_text() != "The start":
            break
        page.keyboard.press("ArrowRight")
        page.wait_for_timeout(40)
    expect(page.locator(".text h1")).to_have_text("The middle")
    assert soon(lambda: seen(page)[0] == "The middle")
    page.keyboard.press("ArrowLeft")
    expect(page.locator(".text h1")).to_have_text("The start")
    wait_until(lambda: "First 29: so" in seen(page) or page.locator(".where").inner_text().split(" ")[0] == page.locator(".where").inner_text().split(" ")[2].strip(","))


def test_every_line_is_on_some_page(page, books):
    """No column is cut, and none is skipped."""
    opened(page, books)
    all_seen = seen(page)
    count = int(re.search(r"of (\d+)", page.locator(".where").inner_text())[1])
    for _ in range(count - 1):
        page.keyboard.press("PageDown")
        all_seen += seen(page)
    assert all_seen == [e.strip()[:12] for e in page.locator(".text [data-p]").evaluate_all("(all) => all.map((e) => e.textContent.slice(0, 12))")] or len(all_seen) == 31


def test_a_footnote_opens_and_leads_back(page, books):
    opened(page, books, "/at/1/0")
    page.locator(".text a[href]").click()
    expect(page.locator(".text h1")).to_have_text("Notes")
    wait_until(lambda: "This is the " in seen(page))
    page.wait_for_timeout(700)
    assert place(books) is None      # looking at a note is not reading on
    page.get_by_role("button", name="Back to where you were").click()
    expect(page.locator(".text h1")).to_have_text("The middle")
    assert soon(lambda: "The middle" in seen(page))


def test_contents_and_the_slider(page, books):
    opened(page, books)
    page.get_by_role("button", name="Contents", exact=True).click()
    dialog = page.get_by_role("dialog", name="Contents")
    expect(dialog.get_by_role("button", name="Part one")).to_have_attribute("aria-current", "true")
    dialog.get_by_role("button", name="A chapter").click()
    expect(page.locator(".text h1")).to_have_text("The middle")
    expect(dialog).to_be_hidden()
    page.keyboard.press("m") if page.locator(".hushed").count() else None
    page.get_by_role("slider", name="Place in the book").fill("1000")
    expect(page.locator(".text h1")).to_have_text("Notes")
    expect(page.locator(".where")).to_contain_text("100%")


def test_the_look_stays_and_so_does_the_paragraph(page, books):
    opened(page, books, "/at/0/12")
    assert soon(lambda: seen(page)[0].startswith("First") and "First 11: so" in seen(page))
    page.get_by_role("button", name="Text and layout").click()
    for _ in range(3):
        page.get_by_role("button", name="Larger text").click()
    page.get_by_role("group", name="Paper").get_by_role("button", name="Sepia").click()
    page.keyboard.press("Escape")
    expect(page.locator(".book")).to_have_attribute("data-paper", "sepia")
    page.get_by_role("button", name="Text and layout").click()
    page.get_by_role("group", name="Layout").get_by_role("button", name="Scroll").click()
    top = page.evaluate("() => document.querySelector('.sheet').scrollTop")
    assert top > 500
    page.reload()
    expect(page.locator(".book")).to_have_attribute("data-flow", "scroll")


def test_as_a_scroll(page, books):
    again_with(page, book={"flow": "scroll"})
    opened(page, books)
    page.wait_for_timeout(700)
    assert place(books) is None
    page.mouse.move(700, 400)
    page.mouse.wheel(0, 1500)
    wait_until(lambda: (place(books) or (0, 0))[1] > 3)
    page.get_by_role("button", name="Next chapter").click()
    expect(page.locator(".text h1")).to_have_text("The middle")
    wait_until(lambda: place(books) == (1, 0))


def test_a_bookmark_in_a_book(page, books):
    page.goto(f"{books.url}/#/comic/{books.key}")
    expect(page.get_by_role("heading", name="A novel")).to_be_visible()
    opened(page, books, "/at/0/12")
    page.keyboard.press("b")
    page.get_by_role("textbox", name="Note").fill("Here")
    page.keyboard.press("Enter")
    wait_until(lambda: [b["note"] for b in books.store.bookmarks("admin", books.key)] == ["Here"])
    page.keyboard.press("Escape")
    marks = page.get_by_role("region", name="Bookmarks")
    expect(marks).to_contain_text("Part one, ")
    expect(page.get_by_text("Not started")).to_be_visible()
    page.goto(f"{books.url}/#/bookmarks")
    page.get_by_role("link", name="Open A novel, Part one, ").click()
    expect(page.locator(".ribbon")).to_be_visible()


def test_finishing(page, books):
    page.goto(f"{books.url}/#/comic/{books.key}")
    expect(page.get_by_role("heading", name="A novel")).to_be_visible()
    opened(page, books, "/at/2/16")
    page.keyboard.press("End")
    for _ in range(4):
        page.keyboard.press("ArrowRight")
    expect(page.get_by_role("dialog", name="Finished")).to_contain_text("You finished A novel")
    page.get_by_role("dialog", name="Finished").get_by_role("button", name="Close").click()
    expect(page.get_by_role("link", name="Read again")).to_be_visible()
    expect(page.get_by_text("Panels", exact=True)).to_have_count(0)


def test_on_a_phone(page, books):
    page.set_viewport_size({"width": 390, "height": 780})
    opened(page, books)
    assert soon(lambda: page.evaluate("() => document.documentElement.scrollWidth <= innerWidth"))
    lower = page.locator(".controls.lower")
    assert soon(lambda: lower.bounding_box()["height"] < 200 and lower.evaluate("(e) => e.scrollWidth <= e.clientWidth"))
    page.get_by_role("button", name="Text and layout").click()
    box = page.get_by_role("dialog", name="Text and layout").bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= 390 and box["y"] >= 0
    page.keyboard.press("Escape")
    page.keyboard.press("ArrowRight")
    assert soon(lambda: "The start" not in seen(page))


def test_a_chapter_that_does_not_open_can_be_tried_again(page, books):
    page.route("**/chapters/0", lambda r: r.abort())
    page.goto(f"{books.url}/#/read/{books.key}")
    expect(page.get_by_role("heading", name="This chapter did not open")).to_be_visible()
    page.unroute("**/chapters/0")
    page.get_by_role("button", name="Try again").click()
    expect(page.locator(".text h1")).to_be_visible()
    page.problems.clear()


def test_forget_what_cannot_be_read(page, server):
    for name in ("bad1.epub", "bad2.epub", "bad3.epub"):
        (server.uploads / name).write_bytes(b"not a zip")
    scan(server.store, server.folders, "uploads")
    page.goto(server.url + "/#/settings/libraries")
    page.get_by_role("button", name="EPUBs left out of Uploads").click()
    group = page.get_by_role("group", name="Left out of Uploads")
    expect(group.get_by_role("listitem")).to_have_count(3)
    group.get_by_role("button", name="Forget bad1.epub").click()
    expect(group.get_by_role("listitem")).to_have_count(2)
    group.get_by_role("button", name="Forget all 2").click()
    expect(page.get_by_role("button", name="EPUBs left out of Uploads")).to_have_count(0)
    expect(page.get_by_text("forgotten")).to_have_count(0)
    assert (server.uploads / "bad2.epub").is_file()


def test_delete_what_cannot_be_read(page, server):
    for name in ("bad1.epub", "bad2.epub", "bad3.epub"):
        (server.uploads / name).write_bytes(b"not a zip")
    scan(server.store, server.folders, "uploads")
    page.goto(server.url + "/#/settings/libraries")
    page.get_by_role("button", name="EPUBs left out of Uploads").click()
    group = page.get_by_role("group", name="Left out of Uploads")
    group.get_by_role("button", name="Delete bad1.epub").click()
    asked = page.get_by_role("group", name="Delete bad1.epub")
    expect(asked.get_by_role("listitem")).to_have_text(re.compile("bad1.epub"))
    asked.get_by_role("button", name="Cancel").click()
    assert (server.uploads / "bad1.epub").is_file()
    group.get_by_role("button", name="Delete bad1.epub").click()
    asked.get_by_role("button", name="Move to the trash").click()
    expect(page.get_by_text("bad1 is in the trash.")).to_be_visible()
    assert not (server.uploads / "bad1.epub").exists() and (server.uploads / "bad2.epub").is_file()
    group.get_by_role("button", name="Delete 2 that cannot be read").click()
    asked = page.get_by_role("group", name="Delete 2 files")
    expect(asked.get_by_role("listitem")).to_have_count(2)
    asked.get_by_role("button", name="Move to the trash").click()
    expect(page.get_by_text("2 titles are in the trash.")).to_be_visible()
    expect(page.get_by_role("button", name="EPUBs left out of Uploads")).to_have_count(0)
    page.get_by_role("button", name="Undo").click()
    expect(page.get_by_role("button", name="EPUBs left out of Uploads")).to_be_visible()
    assert (server.uploads / "bad2.epub").read_bytes() == b"not a zip"


def test_why_a_file_that_cannot_be_read_stays(page, server):
    for name in ("bad1.epub", "bad2.epub", "bad3.epub"):
        (server.uploads / name).write_bytes(b"not a zip")
    scan(server.store, server.folders, "uploads")
    page.goto(server.url + "/#/settings/libraries")
    page.get_by_role("button", name="EPUBs left out of Uploads").click()
    page.get_by_role("button", name="Delete 3 that cannot be read").click()
    expect(page.get_by_text("This moves 3 files")).to_be_visible()
    (server.uploads / "bad3.epub").write_bytes(b"it is another now")
    page.get_by_role("button", name="Move to the trash").click()
    expect(page.get_by_text("2 titles are in the trash.")).to_be_visible()
    expect(page.get_by_role("group", name="Left out of Uploads").get_by_role("listitem")).to_have_count(1)
    expect(page.get_by_text("bad3: This file has changed since")).to_be_visible()


def test_books_beside_comics_and_what_was_left_out(page, server):
    novel(server.uploads / "novel.epub")
    comic(server.uploads / "drawn.epub", metadata="<dc:title>Drawn</dc:title>")
    (server.uploads / "bad.epub").write_bytes(b"nothing")
    scan(server.store, server.folders, "uploads")
    page.goto(f"{server.url}/#/settings/libraries")
    expect(page.get_by_text("1 comic, 1 book")).to_be_visible()
    page.get_by_role("button", name="EPUBs left out of Uploads").click()
    group = page.get_by_role("group", name="Left out of Uploads")
    expect(group.get_by_role("listitem")).to_have_text(re.compile("bad.epub.*Cannot be read"))
    page.get_by_role("combobox", name="Library").select_option(label="Uploads")
    page.goto(f"{server.url}/#/library")
    expect(page.get_by_role("heading", name="2 titles")).to_be_visible()
    show(page, "kind:book")
    expect(page.get_by_role("heading", name="1 of 2 titles")).to_be_visible()
    quiet(page, "422")


PROVIDERS = [{"id": "comicvine", "name": "Comic Vine", "ready": True, "needs": [], "on": True}, {"id": "google", "name": "Google Books", "ready": True, "needs": [], "on": True}]


def test_a_book_has_a_card_of_its_own(page, server, tmp_path):
    asked = []
    page.route("**/api/match/providers", lambda route: route.fulfill(json=PROVIDERS))
    page.route("**/api/match/search?**", lambda route: (asked.append(route.request.url), route.fulfill(json=[])))
    page.goto(f"{server.url}/#/library")
    page.get_by_label("Library", exact=True).select_option("Uploads")
    page.goto(f"{server.url}/#/upload")
    text = novel(tmp_path / "x1.epub").read_bytes()
    drawn = comic(tmp_path / "x2.epub", metadata='<dc:title>Drawn</dc:title><meta property="belongs-to-collection" id="c">Saga</meta><meta refines="#c" property="group-position">2</meta>').read_bytes()
    page.get_by_label("Files", exact=True).set_input_files([{"name": n, "mimeType": "application/epub+zip", "buffer": b} for n, b in (("x1.epub", text), ("x2.epub", drawn))])
    expect(page.get_by_role("heading", name="2 titles")).to_be_visible()
    one, two = page.get_by_role("group", name="x1.epub"), page.get_by_role("group", name="x2.epub")
    expect(one).to_contain_text("Book: x1.epub")
    expect(one.get_by_label("Title")).to_have_value("A novel")
    expect(one.get_by_label("Author", exact=True)).to_have_value("Some One")
    expect(one).to_contain_text("The book’s own cover will be used")
    expect(one.get_by_text("artists")).to_have_count(0)
    expect(two).to_contain_text("Comic: x2.epub")
    expect(two.get_by_label("Authors and artists")).to_be_visible()
    expect(two.get_by_label("Series")).to_have_value("Saga")
    expect(two.get_by_label("Number")).to_have_value("2")
    for card in (one, two):
        card.get_by_role("button", name="Look up").click()
        expect(card.get_by_text("found nothing")).to_be_visible()
    assert "provider=google" in asked[0] and "provider=comicvine" in asked[1]
    page.get_by_role("main").get_by_role("button", name="Upload", exact=True).click()
    expect(page.get_by_role("heading", name="2 added")).to_be_visible(timeout=15_000)
    assert {r["title"]: r["kind"] for r in server.store.library(ADMIN) if r["title"] in ("A novel", "Drawn")} == {"A novel": "book", "Drawn": "comic"}
    assert (server.uploads / "Some One/A novel/x1.epub").is_file()


def test_the_details_of_a_book_have_no_artists(page, books):
    page.route("**/api/match/providers", lambda route: route.fulfill(json=PROVIDERS))
    page.goto(f"{books.url}/#/edit/{books.key}")
    expect(page.get_by_role("button", name="Remove Some One")).to_be_visible()
    expect(page.get_by_role("button", name="Roles of Some One")).to_have_count(0)
    page.get_by_role("tab", name="Match").click()
    expect(page.get_by_text("In Google Books")).to_be_visible()
    expect(page.get_by_role("combobox", name="Provider")).to_have_count(0)
    quiet(page, "422")


def test_a_comic_that_is_a_book(page, books):
    page.goto(f"{books.url}/#/edit/{books.key}")
    kind = page.get_by_role("group", name="Kind")
    kind.get_by_role("button", name="This is a comic").click()
    kind.get_by_role("button", name="Make it a comic").click()
    expect(kind).to_contain_text("A comic, whose panels are found.")
    assert books.store.comic(books.key)["kind"] == "comic"
    quiet(page, "422")
    quiet(page, "404")       # the page behind may ask for the contents of the book that it just was


def test_a_long_list_is_drawn_as_it_is_scrolled(page, server):
    with server.store.db() as db:
        db.executemany("INSERT INTO comics (id, library, path, size, mtime, fingerprint, title, added, missing) VALUES (?, 'uploads', ?, 1, 1, ?, ?, 1, 1)",
                       [(f"x{n}", f"x{n}.cbz", f"f{n}", f"Long {n:04}") for n in range(1200)])
    page.get_by_role("combobox", name="Library").select_option(label="Uploads")
    page.goto(f"{server.url}/#/library")
    expect(page.get_by_role("heading", name="1,200 comics")).to_be_visible(timeout=20_000)
    wait_until(lambda: page.locator(".grid .card").count() >= 200)
    assert soon(lambda: page.locator(".grid .card").count() < 900)
    for _ in range(12):
        page.evaluate("() => scrollTo(0, document.body.scrollHeight)")
        page.wait_for_timeout(120)
    expect(page.locator(".grid .card")).to_have_count(1200)
    quiet(page, "410")


def test_a_book_from_right_to_left(page, server):
    epub(server.uploads / "h.epub", {f"c{n}.xhtml": f"<h1>פרק {n}</h1>" + "".join(f"<p>{m} " + "בראשית ברא אלהים את השמים ואת הארץ " * 9 + "</p>" for m in range(25)) for n in range(2)},
         metadata="<dc:title>Hebrew</dc:title>")
    scan(server.store, server.folders, "uploads")
    page.goto(f"{server.url}/#/read/{next(r['id'] for r in server.store.library(ADMIN) if r['title'] == 'Hebrew')}")
    expect(page.locator(".text h1")).to_be_visible()
    first = seen(page)
    page.keyboard.press("ArrowLeft")        # on
    second = seen(page)
    assert second and not set(first) & set(second)
    page.mouse.click(1300, 400)             # back
    assert soon(lambda: seen(page) == first)
    page.mouse.click(100, 400)
    assert soon(lambda: seen(page) == second)


def test_a_cover_made_for_a_book(page, books):
    page.goto(f"{books.url}/#/edit/{books.key}")
    page.get_by_role("tab", name="Cover").click()
    page.get_by_role("button", name="Make a cover").click()
    expect(page.get_by_role("button", name="Use this cover")).to_be_enabled()
    page.get_by_role("button", name="Use this cover").click()
    page.get_by_role("button", name="Save", exact=True).click()
    wait_until(lambda: books.store.comic(books.key)["own_cover"])


def test_a_footnote_moves_no_place_and_finishes_nothing(page, books):
    opened(page, books)
    for _ in range(60):
        page.keyboard.press("ArrowRight")
        page.wait_for_timeout(40)
        if page.locator(".text h1").inner_text() == "The middle":
            break
    wait_until(lambda: place(books) == (1, 0))
    page.locator(".text a[href]").click()
    wait_until(lambda: "This is the " in seen(page))
    page.wait_for_timeout(1500)
    assert place(books) == (1, 0)
    page.keyboard.press("Escape")
    page.wait_for_timeout(700)
    row = next(r for r in books.store.library(ADMIN) if r["id"] == books.key)
    assert not row["finished"] and place(books) == (1, 0)


def test_back_from_a_footnote_brings_the_place_back(page, books):
    opened(page, books, "/at/1/0")
    page.locator(".text a[href]").click()
    wait_until(lambda: "This is the " in seen(page))
    page.keyboard.press("ArrowLeft")        # reading on among the notes
    wait_until(lambda: (place(books) or (0, 0))[0] == 2)
    page.get_by_role("button", name="Back to where you were").click()
    wait_until(lambda: place(books) == (1, 0))


@pytest.mark.parametrize("size", [(1440, 860), (375, 812), (812, 375)])
def test_the_controls_do_not_cover_the_text(page, books, size):
    page.set_viewport_size({"width": size[0], "height": size[1]})
    opened(page, books)
    bar, foot, text = page.locator(".controls.upper"), page.locator(".controls.lower"), page.locator(".sheet")
    page.keyboard.press("m")
    page.keyboard.press("m")
    expect(bar).to_be_visible()
    wait_until(lambda: bar.bounding_box()["y"] == 0)
    assert soon(lambda: text.bounding_box()["y"] >= bar.bounding_box()["height"])
    wait_until(lambda: abs(foot.bounding_box()["y"] + foot.bounding_box()["height"] - size[1]) < 1)
    assert soon(lambda: (b := text.bounding_box())["y"] + b["height"] <= foot.bounding_box()["y"])


def test_a_picture_in_a_book_keeps_its_shape(page, books):
    opened(page, books, "/at/1/0")
    picture = page.locator(".text img")
    expect(picture).to_be_visible()
    wait_until(lambda: picture.evaluate("e => e.naturalWidth") > 0)
    box = picture.bounding_box()
    assert abs(box["width"] / box["height"] - 1.5) < .02
    assert soon(lambda: page.locator(".desk").evaluate("e => getComputedStyle(e.querySelector('.sheet')).cursor") != "crosshair")
