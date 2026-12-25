"""Reading lists: shared collections, and .cbl files of other apps with what is not in the library as gaps."""
import pytest
from fastapi.testclient import TestClient
from test_app import library, make_comic, sign_in, store  # noqa: F401 (fixtures)
from test_uploads import person, send

from panelglide import lists
from panelglide.lists import read, written
from panelglide.scan import scan
from panelglide.web import create_app

INFO = "<ComicInfo><Title>{}</Title><Series>{}</Series><Number>{}</Number><Year>{}</Year></ComicInfo>"
CBL = """\ufeff<?xml version="1.0" encoding="utf-8"?>
<ReadingList xmlns:xsd="http://www.w3.org/2001/XMLSchema"><Name>The War</Name><NumIssues>5</NumIssues><Books>
<Book Series="Saga" Number="2" Volume="2012" Year="2012"><Database Name="cv" Series="1" Issue="2" /></Book>
<Book Series="Night: Watch" Number="1" Volume="2009" Year="2010"><Id>x</Id></Book>
<Book Series="SAGA" Number="1" Volume="2012" Year="1980" />
<Book Series="Saga" Number="3" Volume="2012" Year="2013" />
<Book Series="Alone" Number="1" Volume="" Year="" />
</Books><Matchers /></ReadingList>""".encode()


def issue(library, series, number, year, title=None):
    import zipfile
    path = library / series.replace(":", "") / f"{title or series} {number}.cbz"
    make_comic(path, colour=hash((series, number, year)) % 200, pages=1)
    with zipfile.ZipFile(path, "a") as z:
        z.writestr("ComicInfo.xml", INFO.format(title or f"{series} {number}", series, number, year))


@pytest.fixture
def client(store, library):
    issue(library, "Saga", 1, 2012)
    issue(library, "Saga", 2, 2012)
    issue(library, "Night Watch", 1, 2010)
    make_comic(library / "Alone" / "Alone.cbz", pages=3)
    scan(store, library.parent)
    with TestClient(create_app(store, library.parent, "secret")) as c:
        sign_in(c)
        c.store, c.library = store, library
        yield c


def ids(c):
    return {x["title"]: x["id"] for x in c.get("/api/comics").json()}


def made(c, name, *titles):
    known = ids(c)
    key = c.post("/api/collections", json={"name": name}).json()["id"]
    for t in titles:
        assert c.put(f"/api/collections/{key}/comics/{known[t]}").status_code == 204
    return key


# Sharing

def test_a_shared_one_is_seen_by_others_and_changed_by_none(client):
    key, ann = made(client, "War", "Saga 2", "Alone"), person(client)
    assert ann.get("/api/collections").json() == []
    assert client.put(f"/api/collections/{key}", json={"shared": True}).status_code == 204
    known = ids(client)
    assert client.get("/api/collections").json()[0]["shared"] is True
    assert ann.get("/api/collections").json() == [{"id": key, "name": "War", "comics": [known["Saga 2"], known["Alone"]], "shared": True, "owner": "admin", "gaps": []}]
    for answer in (ann.put(f"/api/collections/{key}", json={"name": "Mine"}), ann.delete(f"/api/collections/{key}"), ann.put(f"/api/collections/{key}/comics/{known['Saga 1']}"),
                   ann.delete(f"/api/collections/{key}/comics/{known['Alone']}")):
        assert answer.status_code == 404
    client.put(f"/api/collections/{key}", json={"shared": False})
    assert ann.get("/api/collections").json() == [] and ann.get(f"/api/collections/{key}/file").status_code == 404


def test_others_learn_nothing_of_what_they_may_not_see(client):
    known, tag = ids(client), client.post("/api/tags", json={"name": "Kid"}).json()["id"]
    client.put(f"/api/tags/{tag}/comics", json={"comics": [known["Alone"]], "tagged": True})
    kid = person(client, tag_access="only", tags=[tag])
    key, hidden = made(client, "War", "Saga 2", "Alone"), made(client, "Only for adults", "Saga 1")
    client.post("/api/collections/import", json={"name": "Gaps", "entries": [{"comic": known["Alone"]}, {"series": "Secret", "number": "1"}]})
    for one in client.get("/api/collections").json():
        client.put(f"/api/collections/{one['id']}", json={"shared": True})
    seen = kid.get("/api/collections").json()
    assert [(c["name"], c["comics"], c["gaps"]) for c in seen] == [("Gaps", [known["Alone"]], []), ("War", [known["Alone"]], [])]
    assert kid.get(f"/api/collections/{hidden}/file").status_code == 404
    text = kid.get(f"/api/collections/{seen[0]['id']}/file").text
    assert "Secret" not in text and "Saga" not in kid.get(f"/api/collections/{key}/file").text and "Alone" in text


def test_who_may_share(client):
    ann = person(client)
    key = made(ann, "Hers", "Saga 1")
    assert ann.get("/api/me").json()["share"] is False and ann.put(f"/api/collections/{key}", json={"shared": True}).status_code == 403
    client.put(f"/api/users/{ann.id}", json={"share": True})
    assert ann.get("/api/me").json()["share"] is True and ann.put(f"/api/collections/{key}", json={"shared": True}).status_code == 204
    assert client.get("/api/collections").json()[0]["owner"] == "Ann"
    client.put(f"/api/users/{ann.id}", json={"share": False})       # which ends it
    assert client.get("/api/collections").json() == [] and ann.get("/api/collections").json()[0]["owner"] is None
    assert ann.put(f"/api/collections/{key}", json={"shared": False}).status_code == 204


# Files of other apps

def test_reading_a_file():
    name, entries = read(CBL)
    assert name == "The War" and len(entries) == 5 and entries[0] == {"series": "Saga", "number": "2", "volume": "2012", "year": "2012"}
    assert read(written("A & <B>", entries)) == ("A & <B>", entries)
    for bad in (b"no", b"<Other/>", b"<!DOCTYPE a [<!ENTITY b 'c'>]><ReadingList/>", b"<ReadingList><Name>x</Name><Books/></ReadingList>"):
        with pytest.raises(ValueError):
            read(bad)
    with pytest.raises(ValueError, match="more than"):
        read(b"<ReadingList><Books>" + b"<Book Series='a'/>" * 5001 + b"</Books></ReadingList>")


def test_what_is_found(client):
    known, r = ids(client), client.post("/api/collections/read", content=CBL)
    assert r.status_code == 200, r.text
    said = r.json()
    assert said["name"] == "The War" and [e["state"] for e in said["entries"]] == ["sure", "sure", "unsure", "missing", "unsure"]
    assert [e["comics"] for e in said["entries"]] == [[known["Saga 2"]], [known["Night Watch 1"]], [known["Saga 1"]], [], [known["Alone"]]]
    assert client.post("/api/collections/read", content=b"<x/>").status_code == 422
    assert client.post("/api/collections/read", content=b"x" * (5 * 1024 ** 2 + 1)).status_code == 413


def test_only_what_one_may_see_is_found(client):
    tag = client.post("/api/tags", json={"name": "Kid"}).json()["id"]
    kid = person(client, tag_access="only", tags=[tag])
    assert {e["state"] for e in kid.post("/api/collections/read", content=CBL).json()["entries"]} == {"missing"}
    r = kid.post("/api/collections/import", json={"name": "Mine", "entries": [{"comic": ids(client)["Alone"]}]})
    assert r.status_code == 404 and kid.get("/api/collections").json() == []


def brought(client):
    known = ids(client)
    r = client.post("/api/collections/import", json={"name": "The War", "entries": [
        {"series": "Saga", "number": "0", "volume": "", "year": ""}, {"comic": known["Saga 2"]}, {"series": "Saga", "number": "3", "volume": "2012", "year": "2013"},
        {"comic": known["Saga 2"]}, {"comic": known["Alone"]}]})
    assert r.status_code == 200, r.text
    return r.json()["id"], known


def test_gaps_stay_in_their_place_and_fill_themselves(client):
    key, known = brought(client)
    one = client.get("/api/collections").json()[0]
    assert one["comics"] == [known["Saga 2"], known["Alone"]] and [(g["series"], g["number"], g["at"]) for g in one["gaps"]] == [("Saga", "0", 0), ("Saga", "3", 1)]
    assert client.post("/api/collections/import", json={"name": "the war", "entries": []}).status_code == 409
    client.put(f"/api/collections/{key}/comics/{known['Saga 1']}")
    assert client.get("/api/collections").json()[0]["comics"][-1] == known["Saga 1"]
    client.put(f"/api/collections/{key}", json={"comics": [known["Alone"], known["Saga 2"], known["Saga 1"]]})
    assert [(g["number"], g["at"]) for g in client.get("/api/collections").json()[0]["gaps"]] == [("0", 0), ("3", 2)]       # each stays after the title before it
    issue(client.library, "Saga", 3, 2013)
    scan(client.store, client.library.parent)
    one, new = client.get("/api/collections").json()[0], ids(client)["Saga 3"]
    assert one["comics"] == [known["Alone"], known["Saga 2"], new, known["Saga 1"]] and [g["number"] for g in one["gaps"]] == ["0"]
    gap = one["gaps"][0]["id"]
    assert person(client).delete(f"/api/collections/{key}/gaps/{gap}").status_code == 404
    assert client.delete(f"/api/collections/{key}/gaps/{gap}").status_code == 204 and client.get("/api/collections").json()[0]["gaps"] == []


def test_a_gap_of_someone_who_may_not_see_the_title_stays(client):
    tag = client.post("/api/tags", json={"name": "Kid"}).json()["id"]
    kid = person(client, tag_access="only", tags=[tag])
    kid.post("/api/collections/import", json={"name": "Mine", "entries": [{"series": "Saga", "number": "1", "year": "2012"}]})
    scan(client.store, client.library.parent)
    assert len(kid.get("/api/collections").json()[0]["gaps"]) == 1


def test_exporting(client):
    key, _ = brought(client)
    r = client.get(f"/api/collections/{key}/file")
    assert "The%20War.cbl" in r.headers["content-disposition"]
    name, entries = read(r.content)
    assert name == "The War" and [(e["series"], e["number"], e["year"]) for e in entries] == [("Saga", "0", ""), ("Saga", "2", "2012"), ("Saga", "3", "2013"), ("Alone", "", "")]
    again = client.post("/api/collections/read", content=r.content).json()["entries"]
    assert [e["state"] for e in again] == ["missing", "sure", "missing", "sure"]


def test_all_goes_with_it(client):
    key, _ = brought(client)
    client.delete(f"/api/collections/{key}")
    ann = person(client)
    ann.post("/api/collections/import", json={"name": "Mine", "entries": [{"series": "Saga", "number": "9"}]})
    client.delete(f"/api/users/{ann.id}")
    with client.store.db() as db:
        assert db.execute("SELECT count(*) FROM collection_gaps").fetchone()[0] == 0


def test_a_gap_keeps_its_place_beside_a_title_that_is_gone(client):
    known = ids(client)
    gap = {"series": "Saga", "number": "9"}
    r = client.post("/api/collections/import", json={"name": "L", "entries": [{"comic": known["Saga 1"]}, {"comic": known["Saga 2"]}, gap, {"comic": known["Alone"]}]})
    key = r.json()["id"]
    with client.store.db() as db:
        db.execute("UPDATE comics SET missing=2 WHERE id=?", (known["Saga 2"],))
    for order in (["Alone", "Saga 1"], ["Saga 1", "Alone"]):
        client.put(f"/api/collections/{key}", json={"comics": [known[t] for t in order]})
    now = client.get("/api/collections").json()[0]
    assert now["comics"] == [known["Saga 1"], known["Alone"]] and now["gaps"][0]["at"] == 1


def test_a_series_title_without_a_number_is_found_again(client):
    import zipfile
    path = client.library / "Solo" / "Solo.cbz"
    make_comic(path, pages=4)
    with zipfile.ZipFile(path, "a") as z:
        z.writestr("ComicInfo.xml", "<ComicInfo><Title>The one</Title><Series>Solo Run</Series></ComicInfo>")
    scan(client.store, client.library.parent)
    key = made(client, "S", "The one")
    again = client.post("/api/collections/read", content=client.get(f"/api/collections/{key}/file").content).json()["entries"]
    assert [e["state"] for e in again] == ["sure"]
    found = client.post("/api/collections/read", content=written("x", [{"series": "Solo Run", "number": "1A", "volume": "", "year": ""}])).json()["entries"]
    assert [e["state"] for e in found] == ["missing"]


def test_a_list_that_is_arranged_while_a_gap_is_filled(client, monkeypatch):
    key, known = brought(client)
    issue(client.library, "Saga", 3, 2013)
    find = lists.Titles.find
    client.put(f"/api/collections/{key}/comics/{known['Saga 1']}")

    def meanwhile(self, entry):
        client.store.order_collection(key, [known["Alone"], known["Saga 1"], known["Saga 2"]])
        return find(self, entry)
    monkeypatch.setattr(lists.Titles, "find", meanwhile)
    scan(client.store, client.library.parent)
    assert client.get("/api/collections").json()[0]["comics"] == [known["Alone"], known["Saga 1"], known["Saga 2"], ids(client)["Saga 3"]]


def test_an_upload_fills_a_gap(client, tmp_path):
    key, known = brought(client)
    issue(tmp_path, "Saga", 3, 2013)
    here = next(x["library"] for x in client.get("/api/comics").json())
    assert send(client, "Saga 3.cbz", (tmp_path / "Saga" / "Saga 3.cbz").read_bytes(), step=100_000, library=here).status_code == 200
    one = client.get("/api/collections").json()[0]
    assert [g["number"] for g in one["gaps"]] == ["0"] and len(one["comics"]) == 3
