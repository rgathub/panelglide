"""Highlights and notes as a text file, and a list of titles for a spreadsheet."""
import csv
import io

import pytest
from test_access import give, kid  # noqa: F401 (fixture)
from test_books import client, titles  # noqa: F401 (fixture)
from test_app import store  # noqa: F401 (fixture)
from test_highlights import ONE, TWO, put

from panelglide.exports import plain


@pytest.fixture
def novel(client):  # noqa: F811
    return titles(client)["Novel"]["id"]


def notes(c, key=None):
    r = c.get(f"/api/comics/{key}/notes" if key else "/api/notes")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/markdown") and "attachment" in r.headers["content-disposition"]
    return r.text


def test_the_notes_of_a_book(client, novel):  # noqa: F811
    client.put(f"/api/comics/{novel}/details", json={"authors": ["Ann Ott"]})
    assert put(client, novel, TWO, chapter=1, text="Later on.\nIn two lines", note="") == 204
    assert put(client, novel, ONE, chapter=0, text="At first", note="Good") == 204
    client.put(f"/api/comics/{novel}/bookmarks/0/0", json={"note": "Here it starts"})
    client.put(f"/api/comics/{novel}/bookmarks/1/0", json={"note": ""})
    text = notes(client, novel)
    assert text.startswith("# Novel\n\nby Ann Ott\n") and text.count("# Novel") == 1
    assert text.index("Here it starts") < text.index("> At first") < text.index("> Later on.\n> In two lines")
    assert "Note: Good" in text and text.count("Bookmark") == 1 and "\n## " in text
    assert "Novel.md" in client.get(f"/api/comics/{novel}/notes").headers["content-disposition"]


def test_the_notes_of_all(client, novel):  # noqa: F811
    one = titles(client)["one"]["id"]
    assert put(client, novel, text="At first") == 204
    client.put(f"/api/comics/{one}/bookmarks/1/0", json={"note": "A comic"})
    text = notes(client)
    assert "# Novel" in text and "> At first" in text and "# one" in text and "Page 2" in text and "A comic" in text
    client.put(f"/api/comics/{novel}/details", json={"title": "Наука: 1/2"})
    assert "%D0%9D" in client.get(f"/api/comics/{novel}/notes").headers["content-disposition"]


def test_a_book_that_cannot_be_opened(client, store, novel, tmp_path):  # noqa: F811
    assert put(client, novel, text="At first") == 204
    (tmp_path / "comics/novel.epub").write_bytes(b"broken")
    assert "> At first" in notes(client)


def test_only_ones_own_notes(client, kid, novel):  # noqa: F811
    assert put(client, novel, text="Of the admin") == 204
    give(client, kid, novel)
    assert "Of the admin" not in notes(kid) and "Of the admin" not in notes(kid, novel)
    assert put(kid, novel, text="Of the kid") == 204
    assert "Of the kid" in notes(kid) and "Of the kid" not in notes(client)
    give(client, kid, novel, tagged=False)
    assert "Of the kid" not in notes(kid) and kid.get(f"/api/comics/{novel}/notes").status_code == 404


def listed(c, *ids):
    r = c.post("/api/list", json={"comics": ids})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv") and r.content.startswith("\ufeff".encode())
    return list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig"), newline="")))


def test_the_list(client, novel):  # noqa: F811
    one = titles(client)["one"]["id"]
    client.put(f"/api/comics/{one}/details", json={"title": 'Привет, "you"', "authors": ["Ann", "Bo Ek"], "series": "S", "series_index": 2, "genres": ["War", "SF"],
                                                   "publisher": "=1+1", "year": 1994, "language": "en"})
    client.put(f"/api/comics/{one}/finished", json={"finished": True})
    tag = client.post("/api/tags", json={"name": "Mine"}).json()["id"]
    client.put(f"/api/tags/{tag}/comics", json={"comics": [one], "tagged": True})
    first, second = listed(client, novel, one, "unknown")
    assert (first["Title"], first["Kind"]) == ("Novel", "Book")
    assert (second["Title"], second["Authors"], second["Series"], second["Number"], second["Kind"], second["Genres"]) == ('Привет, "you"', "Ann; Bo Ek", "S", "2", "Comic", "War; SF")
    assert (second["Publisher"], second["Published"], second["Language"], second["Progress"]) == ("'=1+1", "1994", "en", "100%")
    assert len(second["Finished"]) == 10 and second["Tags"] == "Mine" and second["File"].endswith("one.cbz") and int(second["Size in bytes"]) > 0


def test_what_a_child_gets_in_the_list(client, kid, novel):  # noqa: F811
    one = titles(client)["one"]["id"]
    give(client, kid, one)
    row, = listed(kid, novel, one)
    assert row["Title"] == "one" and "Tags" not in row and "File" not in row


@pytest.mark.parametrize("text, safe", [("=A1", "'=A1"), ("+1", "'+1"), ("-1", "'-1"), ("@x", "'@x"), ("\tx", "'\tx"), (" =1", "' =1"), ("＝1", "'＝1"), ("a=b", "a=b"), ("x;=1+1", "x;'=1+1"), ("x; @y", "x;' @y"), ("x\n=1", "x\n'=1"), ("Ann; Bo", "Ann; Bo"), ("", ""), (5, 5), (None, "")])
def test_nothing_a_spreadsheet_would_run(text, safe):
    assert plain(text) == safe
