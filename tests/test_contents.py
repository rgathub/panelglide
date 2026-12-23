"""Finding the chapters of books that have no contents table."""
import time

import pytest
from epubs import book, epub
from test_access import kid  # noqa: F401
from test_books import client, store, titles  # noqa: F401 (fixtures)
from test_chapters import NCX

from panelglide.contents import blocks, found_in, look, number, whereabouts

LONG = "<p>" + "Some words that go on for a while. " * 60 + "</p>"
READ = LONG * 3


def names(path):
    return [(e["title"], e["chapter"], e["depth"]) for e in found_in(path)]


def test_headings_come_first(tmp_path):
    text = {"a.xhtml": f"<h1>Part One</h1><h2>The river</h2>{READ}<p>Chapter 9</p><h2>The hill</h2>{READ}", "b.xhtml": f"<h2>The sea</h2>{READ}"}
    found = found_in(epub(tmp_path / "a.epub", text))
    assert [(e["title"], e["chapter"], e["depth"]) for e in found] == [("Part One: The river", 0, 0), ("The hill", 0, 1), ("The sea", 1, 1)]
    assert found[1]["panel"] == 6       # its heading, after two headings and four paragraphs
    assert all(e["to"] == "" for e in found)


def test_lines_that_begin_a_chapter(tmp_path):
    body = "".join(f"<p>{line}</p>{READ}" for line in ("Prologue", "Chapter One", "CHAPTER 2: The hill", "Chapter III", "Epilogue"))
    assert [n for n, *_ in names(epub(tmp_path / "a.epub", {"a.xhtml": body}))] == ["Prologue", "Chapter One", "CHAPTER 2: The hill", "Chapter III", "Epilogue"]


def test_the_name_on_the_next_line_belongs_to_it(tmp_path):
    body = "".join(f"<p>Chapter {n}</p><p>The {n}th river</p>{READ}" for n in range(1, 5))
    assert names(epub(tmp_path / "a.epub", {"a.xhtml": body}))[0] == ("Chapter 1: The 1th river", 0, 0)
    talk = "".join(f"<p>Chapter {n}</p><p>“Run!”</p>{READ}" for n in range(1, 5))
    assert names(epub(tmp_path / "b.epub", {"a.xhtml": talk}))[0] == ("Chapter 1", 0, 0)


def test_chapters_belong_to_their_part(tmp_path):
    body = f"<p>Part One</p><p>Chapter 1</p>{READ}<p>Chapter 2</p>{READ}<p>Part Two</p><p>Chapter 1</p>{READ}"
    assert names(epub(tmp_path / "a.epub", {"a.xhtml": body})) == [("Part One", 0, 0), ("Chapter 1", 0, 1), ("Chapter 2", 0, 1), ("Part Two", 0, 0), ("Chapter 1", 0, 1)]


@pytest.mark.parametrize("line", ["Chapter 3 was the hardest of all to write", "Part of the plan", "Book one of the series", "Act I thought was over", "Section"])
def test_sentences_are_no_chapters(tmp_path, line):
    assert names(epub(tmp_path / "a.epub", {"a.xhtml": f"<p>{line}</p>{READ}" * 5})) == []


def test_a_list_of_chapters_in_the_text_is_not_them(tmp_path):
    listed = "".join(f"<p>Chapter {n}</p>" for n in range(1, 8))
    body = listed + READ + "".join(f"<p>Chapter {n}</p>{READ}" for n in range(1, 8))
    found = found_in(epub(tmp_path / "a.epub", {"a.xhtml": body}))
    assert [e["title"] for e in found] == [f"Chapter {n}" for n in range(1, 8)] and found[0]["panel"] > 7
    at_once = listed + "".join(f"<p>Chapter {n}</p>{READ}" for n in range(1, 8))
    assert [e["title"] for e in found_in(epub(tmp_path / "b.epub", {"a.xhtml": at_once}))] == [f"Chapter {n}" for n in range(1, 8)]


def test_plain_numbers_only_when_they_count_up_and_are_far_apart(tmp_path):
    body = "".join(f"<p>{n}</p>{READ}" for n in ("I", "II", "III", "IV"))
    assert [n for n, *_ in names(epub(tmp_path / "a.epub", {"a.xhtml": body}))] == ["I", "II", "III", "IV"]
    page_numbers = "".join(f"{LONG}<p>{n}</p>" for n in range(1, 90))
    assert names(epub(tmp_path / "b.epub", {"a.xhtml": page_numbers})) == []
    assert names(epub(tmp_path / "c.epub", {"a.xhtml": "".join(f"<p>{n}</p>{READ}" for n in (1984, 12, 7, 300))})) == []


def test_the_title_at_the_top_of_each_file(tmp_path):
    text = {f"c{n}.xhtml": f"<div><p>{name}</p></div>{READ}" for n, name in enumerate(("The river", "A hill", "To the sea"))}
    assert [n for n, *_ in names(epub(tmp_path / "a.epub", text))] == ["The river", "A hill", "To the sea"]
    same = {f"c{n}.xhtml": f"<p>THE BOOK</p>{READ}" for n in range(5)}
    assert names(epub(tmp_path / "b.epub", same)) == []
    cut = {f"c{n}.xhtml": f"<p>and then it ended.</p>{READ}" for n in range(5)}
    assert names(epub(tmp_path / "c.epub", cut)) == []


def test_fewer_than_three_are_no_table(tmp_path):
    assert names(epub(tmp_path / "a.epub", {"a.xhtml": f"<h1>One</h1>{READ}<h1>Two</h1>{READ}"})) == []


def test_decoration_is_no_heading(tmp_path):
    assert names(epub(tmp_path / "a.epub", {"a.xhtml": f"<h2>* * *</h2>{READ}" * 6})) == []


@pytest.mark.parametrize("said, value", [("12", 12), ("XIV", 14), ("iv", 4), ("twenty-one", 21), ("Twenty one", 21), ("ninety", 90), ("Eleven", 11),
                                         ("IIII", None), ("mix", None), ("", None), ("one two", None)])
def test_numbers(said, value):
    assert number(said) == value


def test_text_belongs_to_the_innermost_block():
    assert [(b.panel, b.text) for b in blocks('<div data-p="0">a<p data-p="1">b <i>c</i><br>d</p>e</div><p data-p="2">f</p>')] == [(0, "ae"), (1, "b c d"), (2, "f")]


@pytest.mark.parametrize("piece", ["<p>Chapter 1</p>", "<h1>x</h1>", "<div>", "<p>1</p>", "<p>" + "I" * 79 + "</p>"])
def test_a_hostile_book_does_not_hold_the_server_up(tmp_path, piece):
    begun = time.time()
    found = found_in(epub(tmp_path / "a.epub", {"a.xhtml": piece * 60_000}))
    assert time.time() - begun < 20 and len(found) <= 5000


# --- through the server ---

def bare(tmp_path, name="plain"):
    return epub(tmp_path / "comics" / f"{name}.epub", {"a.xhtml": f"<p>{name}</p>" + "".join(f"<p>Chapter {n}</p>{READ}" for n in range(1, 5))},
                metadata=f"<dc:title>{name}</dc:title>")


@pytest.fixture
def plain(client, tmp_path):  # noqa: F811
    bare(tmp_path)
    client.post("/api/scan")
    return titles(client)["plain"]["id"]


def test_finding_and_removing_the_table_of_a_book(client, plain, tmp_path):  # noqa: F811
    url, data = f"/api/comics/{plain}/contents", (tmp_path / "comics" / "plain.epub").read_bytes()
    before = client.get(url).json()
    assert [e["title"] for e in before["contents"]] == ["Part 1"] and (before["few"], before["made"]) == (True, False)
    made = client.post(url).json()
    assert [e["title"] for e in made["contents"]] == ["Chapter 1", "Chapter 2", "Chapter 3", "Chapter 4"] and made["made"]
    assert client.get(url).json() == made
    assert (tmp_path / "comics" / "plain.epub").read_bytes() == data
    assert client.delete(url).status_code == 204 and client.get(url).json() == before


def test_a_book_with_a_table_of_its_own_keeps_it(client, tmp_path):  # noqa: F811
    text = {f"c{n}.xhtml": f"<h1>Heading {n}</h1>{READ}" for n in range(3)}
    epub(tmp_path / "comics" / "good.epub", text, {"toc.ncx": NCX.replace("</navMap>", '<navPoint id="z"><navLabel><text>More</text></navLabel><content src="c2.xhtml"/></navPoint></navMap>')},
         metadata="<dc:title>good</dc:title>")
    client.post("/api/scan")
    url = f"/api/comics/{titles(client)['good']['id']}/contents"
    assert not client.get(url).json()["few"] and client.post(url).status_code == 409


def test_only_editors_find_chapters(client, plain, kid):  # noqa: F811
    assert kid.post(f"/api/comics/{plain}/contents").status_code in (403, 404)
    assert kid.delete(f"/api/comics/{plain}/contents").status_code in (403, 404)
    assert kid.post("/api/libraries/main/contents").status_code == 403


def done(client):  # noqa: F811
    for _ in range(200):
        state = client.get("/api/libraries").json()["libraries"][0]["chapters"]
        if state and not state["active"]:
            return state
        time.sleep(.05)
    raise AssertionError("still looking")


def test_a_whole_library(client, plain, tmp_path):  # noqa: F811
    bare(tmp_path, "other")
    client.post("/api/scan")
    assert client.get("/api/libraries").json()["libraries"][0]["chapters"] is None
    assert client.post("/api/libraries/main/contents").status_code == 202
    state = done(client)
    assert (state["of"], state["done"], state["made"]) == (3, 3, 3)       # these two, and "Novel", which has headings and no table
    assert client.get(f"/api/comics/{plain}/contents").json()["made"]
    # What was removed is not made again, nor is anything looked at twice
    client.delete(f"/api/comics/{plain}/contents")
    client.post("/api/libraries/main/contents")
    assert done(client)["of"] == 0 and not client.get(f"/api/comics/{plain}/contents").json()["made"]


def test_a_table_goes_with_its_book(client, plain, store, tmp_path):  # noqa: F811
    client.post(f"/api/comics/{plain}/contents")
    book(tmp_path / "comics" / "plain.epub", 4, metadata="<dc:title>plain</dc:title>")       # another file in its place
    client.post("/api/scan")
    assert not client.get(f"/api/comics/{plain}/contents").json()["made"]
    with store.db() as db:
        assert db.execute("SELECT count(*) FROM made_contents").fetchone()[0] == 0


def test_numbers_beside_a_prologue_and_an_epilogue(tmp_path):
    body = "".join(f"<p>{line}</p>{READ}" for line in ("Introduction", "Prologue", "1", "2", "3", "Epilogue"))
    assert [n for n, *_ in names(epub(tmp_path / "a.epub", {"a.xhtml": body}))] == ["Introduction", "Prologue", "1", "2", "3", "Epilogue"]
    ends = "".join(f"<p>{line}</p>{READ}" for line in ("Introduction", "Prologue", "Epilogue"))
    assert names(epub(tmp_path / "b.epub", {"a.xhtml": ends})) == []        # that says nothing of the chapters


def test_lines_that_were_broken_are_no_names(tmp_path):
    body = "".join(f'<p>{n}</p><p>The gnome said, "So this is</p>{READ}' for n in range(1, 5))
    assert names(epub(tmp_path / "a.epub", {"a.xhtml": body}))[0][0] == "1"
    cut = {f"c{n}.xhtml": f"<p>{word} on his task until</p>{READ}" for n, word in enumerate(("worked", "went", "slept", "ate"))}
    assert names(epub(tmp_path / "b.epub", cut)) == []


def test_many_far_apart_lines_do_not_hold_the_server_up(tmp_path):
    begun = time.time()
    found = found_in(epub(tmp_path / "a.epub", {f"c{n}.xhtml": f"<p>Chapter 1</p><p>{'word ' * 42}</p>" * 7500 for n in range(14)}))
    assert time.time() - begun < 20 and len(found) == 5000


def test_a_run_does_not_bring_back_what_was_removed_meanwhile(client, plain, store, tmp_path):  # noqa: F811
    waiting = next(b for b in store.books_to_look_at("main") if b["path"] == "plain.epub")
    client.post(f"/api/comics/{plain}/contents")
    client.delete(f"/api/comics/{plain}/contents")
    look(store, tmp_path / "comics" / "plain.epub", waiting["fingerprint"], again=False)
    assert store.made_contents(waiting["fingerprint"]) == []


def test_numbers_with_a_name(tmp_path):
    lines = ("I. Lisele", "II. Tregare", "III.IVAN", "IV Elzh", "V.", "VI. Lisele")
    body = "<p>A Bantam Book I June 1984</p>" + READ + "".join(f"<p>{line}</p>{READ}" for line in lines)
    assert [n for n, *_ in names(epub(tmp_path / "a.epub", {"a.xhtml": body}))] == list(lines)
    listed = "".join(f"<p>{line}</p>" for line in lines)
    found = found_in(epub(tmp_path / "b.epub", {"a.xhtml": listed + body}))
    assert [e["title"] for e in found] == list(lines) and found[0]["panel"] > len(lines)
    files = {f"c{n}.xhtml": body for n, body in enumerate((f"<p>A Bantam Book</p>{READ}", *(f"<p>{line}</p>{READ}" for line in lines), f"<p>A last word</p>{READ}"))}
    assert [n for n, *_ in names(epub(tmp_path / "c.epub", files))] == list(lines)


def test_a_stray_number_does_not_end_the_count(tmp_path):
    lines = ("I. Lisele", "II. Tregare", "III. Ivan", "I. Asimov", "IV. Elzh", "V. Lisele", "VI. Ivan")
    body = "".join(f"<p>{line}</p>{READ}" for line in lines)
    assert [n for n, *_ in names(epub(tmp_path / "a.epub", {"a.xhtml": body}))] == [line for line in lines if "Asimov" not in line]


@pytest.mark.parametrize("lines", [("1. Preheat the oven", "2. Add the eggs", "3. Serve it"), ("1.5 Million", "2.5 Million", "3.5 Million")])
def test_steps_are_no_chapters(tmp_path, lines):
    near = "".join(f"<p>{line}</p>{LONG}" for line in lines)
    assert names(epub(tmp_path / "a.epub", {"a.xhtml": near})) == []


def test_the_page_numbers_of_a_scanned_book_are_not_mixed_in(tmp_path):
    lines, page, body = ("I. Lisele", "II Rissa", "III. Lisele", "IV. Tregare", "V. IVAN"), 0, ""
    for line in lines:
        body += f"<p>{line}</p>"
        for _ in range(4):
            page += 1
            body += f"<p>{'word ' * 400}</p><p>{page}</p>"
    assert [n for n, *_ in names(epub(tmp_path / "a.epub", {"a.xhtml": body}))] == list(lines)


def test_where_one_is_in_a_book_of_a_single_file(tmp_path):
    body = "".join(f'<p><a id="c{n}"></a>The {n}th</p>{READ}' for n in range(1, 5))       # four paragraphs each
    path = epub(tmp_path / "a.epub", {"a.xhtml": body})
    made = [{"title": f"Hill {n}", "chapter": 0, "to": "", "panel": n * 4, "depth": 0} for n in range(4)]
    first, third, before = whereabouts(path, made, [(0, 1, 1), (0, 8, 8), (0, 7, 8)])["places"]
    assert (first["entry"], first["title"]) == (0, "Hill 0") and first["share"] < .1
    assert (third["entry"], third["title"]) == (2, "Hill 2") and .49 < third["share"] < .51
    assert before["entry"] == 2         # the heading is on the screen, below the paragraph it opens at


def test_where_one_is_follows_the_books_own_table(tmp_path):
    points = "".join(f'<navPoint><navLabel><text>{t}</text></navLabel><content src="{to}"/></navPoint>' for t, to in (("One", "a.xhtml"), ("Two", "a.xhtml#two"), ("Lost", "b.xhtml#gone")))
    ncx = f'<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/"><navMap>{points}</navMap></ncx>'
    path = tmp_path / "a.epub"
    epub(path, {"a.xhtml": f'{READ}<p id="two">x</p>{READ}', "b.xhtml": READ}, {"toc.ncx": ncx})
    found = whereabouts(path, None, [(0, 0, 0), (0, 3, 3), (1, 0, 0), (7, 0, 0)])
    assert found["entries"] == 3 and [p and p["title"] for p in found["places"]] == ["One", "Two", "Lost", None]


def test_progress_of_a_book(client, plain, tmp_path, kid):  # noqa: F811
    at = f"/api/comics/{plain}"
    assert client.get(f"{at}/progress").json()["now"] is None
    assert client.put(f"{at}/place", json={"page": 0, "panel": 0, "upto": 5, "share": .25}).status_code == 204
    assert titles(client)[next(t for t, c in titles(client).items() if c["id"] == plain)]["place"]["share"] == .25
    client.post(f"{at}/contents")
    client.put(f"{at}/bookmarks/0/5", json={"note": ""})
    found = client.get(f"{at}/progress").json()
    assert found["entries"] > 1 and found["now"]["share"] == .25 and found["now"]["entry"] == found["marks"]["0/5"]["entry"] == 1
    assert client.put(f"{at}/place", json={"page": 0, "share": 1.5}).status_code == 422
    client.put(f"{at}/place", json={"page": 0, "panel": 5})          # an app from before does not say it
    assert client.get(f"{at}/progress").json()["now"]["share"] == found["marks"]["0/5"]["share"]
    assert client.get(at).json()["place"]["share"] == found["marks"]["0/5"]["share"]        # and now it is known
    other = titles(client)["one"]["id"]
    assert client.get(f"/api/comics/{other}/progress").status_code == 404 and kid.get(f"{at}/progress").status_code == 404


def test_a_section_begins_with_its_heading(tmp_path):
    points = "".join(f'<navPoint><navLabel><text>{t}</text></navLabel><content src="{to}"/></navPoint>' for t, to in (("One", "a.xhtml"), ("Two", "a.xhtml#two"), ("End", "a.xhtml#end")))
    ncx = f'<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/"><navMap>{points}</navMap></ncx>'
    path = epub(tmp_path / "a.epub", {"a.xhtml": '<p>one text</p><section id="two"><h2>Two</h2><p>two text<a id="end"></a></p></section><p>last</p>'}, {"toc.ncx": ncx})
    assert [p["title"] for p in whereabouts(path, None, [(0, n, n) for n in range(4)])["places"]] == ["One", "Two", "End", "End"]


def test_a_place_without_its_share_gets_one(client, plain, store, tmp_path):  # noqa: F811
    at = f"/api/comics/{plain}"
    assert client.put(f"{at}/place", json={"page": 0, "panel": 10}).status_code == 204
    assert .2 < client.get(at).json()["place"]["share"] < .8
    (tmp_path / "comics" / "plain.epub").unlink()
    assert client.put(f"{at}/place", json={"page": 0, "panel": 11}).status_code == 204       # the place counts all the same
