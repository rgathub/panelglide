import json
from datetime import datetime, timezone

from helpers import rows, sign_in, work
from PIL import Image

from panelglide.scan import scan
from panelglide.store import Store

OPF = """<package xmlns="http://www.idpf.org/2007/opf"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:title>Good, Vol. 1</dc:title><dc:creator>Ann A</dc:creator><dc:creator>Bo B</dc:creator>
<dc:description>&lt;style&gt;p{}&lt;/style&gt;&lt;p&gt;One&lt;/p&gt;&lt;p&gt;Two &amp;amp; &lt;b&gt;three&lt;/b&gt;&lt;/p&gt;</dc:description>
<dc:publisher>Del Rey</dc:publisher><dc:date>2006-11-28T08:00:00+00:00</dc:date>
<dc:subject>Manga</dc:subject><dc:subject>Fantasy</dc:subject><dc:subject>Horror</dc:subject>
<meta name="calibre:timestamp" content="2022-01-31T09:00:00+00:00"/></metadata></package>"""


def details(store, title):
    comic = rows(store)[title]
    with store.db() as db:
        tags = [r[0] for r in db.execute("SELECT name FROM comic_labels WHERE comic_id=? ORDER BY position", (comic["id"],))]
        names = [r[0] for r in db.execute("SELECT name FROM comic_authors WHERE comic_id=? ORDER BY position", (comic["id"],))]
    return comic, tags, names


def write(library, text):
    (library / "A/Good (1)/metadata.opf").write_text(text, "utf-8")


def test_scan_reads_the_details(store, library):
    write(library, OPF)
    scan(store, library.parent)
    comic, tags, names = details(store, "Good, Vol. 1")
    assert comic["description"] == "One\n\nTwo & three"
    assert (comic["publisher"], comic["year"]) == ("Del Rey", 2006)
    assert comic["added"] == datetime(2022, 1, 31, 9, tzinfo=timezone.utc).timestamp()
    assert names == ["Ann A", "Bo B"] and tags == ["Manga", "Fantasy", "Horror"]
    assert store.details(comic["id"])[0]["genres"] == []      # Calibre has tags, and no genres


def test_next_scan_fills_in_existing_comics_and_drops_old_tags(store, library):
    scan(store, library.parent)
    done = work(store, library)
    write(library, OPF)
    scan(store, library.parent)
    comic, tags, _ = details(store, done["title"])
    assert comic["state"] == "done" and comic["publisher"] == "Del Rey" and len(tags) == 3
    write(library, OPF.replace("<dc:subject>Horror</dc:subject>", "").replace("<dc:creator>Bo B</dc:creator>", ""))
    scan(store, library.parent)
    _, tags, names = details(store, done["title"])
    assert tags == ["Manga", "Fantasy"] and names == ["Ann A"]


def test_unknown_or_odd_dates(store, library):
    write(library, OPF.replace("2006-11-28", "0101-01-01").replace("2022-01-31T09:00:00+00:00", "nonsense"))
    scan(store, library.parent)
    comic, _, _ = details(store, "Good, Vol. 1")
    assert comic["year"] is None and comic["added"] > 1_700_000_000


def test_comic_without_details_has_its_folder_as_the_author(store, library):
    scan(store, library.parent)
    comic, tags, names = details(store, "Other Vol. 3")
    assert names == ["B"] and tags == [] and comic["description"] == "" and comic["publisher"] == ""


# --- covers ---

def cover(client, store, title="Good, Vol. 1", width=400):
    return client.get(f"/api/comics/{rows(store)[title]['id']}/cover?width={width}")


def colour(response):
    import io
    im = Image.open(io.BytesIO(response.content))
    return im.width, tuple(round(c / 50) * 50 for c in im.getpixel((5, 5)))


def test_cover_file_then_first_page(client, store, library):
    assert cover(client, store).status_code == 401
    sign_in(client)
    file = library / "A/Good (1)/cover.jpg"
    assert colour(cover(client, store)) == (400, (0, 0, 0))     # no file: first page
    Image.new("RGB", (1000, 1500), (200, 0, 0)).save(file)
    assert colour(cover(client, store)) == (400, (200, 0, 0))
    assert colour(cover(client, store, width=500))[0] == 800
    Image.new("RGB", (900, 1500), (0, 200, 0)).save(file)       # replaced
    assert colour(cover(client, store)) == (400, (0, 200, 0))
    file.write_bytes(b"broken")
    assert colour(cover(client, store)) == (400, (0, 0, 0))


def test_looking_at_a_cover_does_not_change_the_queue(client, store):
    sign_in(client)
    assert cover(client, store, "Other Vol. 3").status_code == 200
    store.set_finding(True)
    assert store.claim()["title"] == "Good, Vol. 1"


def test_cover_of_an_unreadable_comic(client, store, library):
    (library / "bad.cbz").write_bytes(b"nothing")
    scan(store, library.parent)
    sign_in(client)
    assert cover(client, store, "bad").status_code == 422


def test_calibres_unknown_author_is_no_author(store, library):
    write(library, OPF.replace("<dc:creator>Ann A</dc:creator><dc:creator>Bo B</dc:creator>", "<dc:creator>Unknown</dc:creator>"))
    scan(store, library.parent)
    comic, _, names = details(store, "Good, Vol. 1")
    assert names == [] and comic["authors"] == ""


def test_a_series_number_must_be_a_number(client, store, library):
    write(library, OPF.replace('<meta name="calibre:timestamp"', '<meta name="calibre:series" content="S"/>'
                               '<meta name="calibre:series_index" content="inf"/><meta name="calibre:timestamp"'))
    scan(store, library.parent)
    assert rows(store)["Good, Vol. 1"]["series_index"] is None
    sign_in(client)
    assert client.get("/api/comics").status_code == 200


def test_genres_corrected_before_the_tags_had_their_place(store, library):
    """Up to version 31 the tags of the files were among the genres. What was taken off, added or kept there stays so."""
    write(library, OPF)
    scan(store, library.parent)
    comic, tags, _ = details(store, "Good, Vol. 1")
    assert tags == ["Manga", "Fantasy", "Horror"]
    with store.db() as db:      # as it was: Horror taken off, and Heist typed
        db.execute("DELETE FROM comic_labels")
        db.executemany("INSERT INTO comic_tags VALUES (?,?,?)", [(comic["id"], i, name) for i, name in enumerate(("Manga", "Fantasy", "Heist"))])
        db.execute("INSERT INTO corrected VALUES (?,'genres',?)", (comic["id"], json.dumps(tags)))
        db.execute("PRAGMA user_version=31")
    store = Store(store.data)
    for _ in range(2):
        scan(store, library.parent)
        now, found = store.details(comic["id"])
        assert (now["genres"], now["labels"]) == (["Heist"], ["Manga", "Fantasy"])
        assert found == {"genres": [], "labels": ["Manga", "Fantasy", "Horror"]}
    with store.db() as db:
        assert not db.execute("SELECT 1 FROM settings WHERE key LIKE 'part:%'").fetchone()


def test_a_correction_that_only_took_nothing_off_is_none_any_more(store, library):
    write(library, OPF)
    scan(store, library.parent)
    comic, tags, _ = details(store, "Good, Vol. 1")
    with store.db() as db:
        db.execute("DELETE FROM comic_labels")
        db.executemany("INSERT INTO comic_tags VALUES (?,?,?)", [(comic["id"], i, name) for i, name in enumerate(tags)])
        db.execute("INSERT INTO corrected VALUES (?,'genres','[\"Manga\"]')", (comic["id"],))
        db.execute("PRAGMA user_version=31")
    store = Store(store.data)
    scan(store, library.parent)
    now, found = store.details(comic["id"])
    assert (now["genres"], now["labels"], found) == ([], tags, {})
