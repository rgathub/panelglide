from test_app import client, library, make_comic, rows, sign_in, store, work  # noqa: F401 (fixtures)

from panelglide.scan import scan


def make(client, name):
    r = client.post("/api/collections", json={"name": name})
    return r.json()["id"] if r.status_code == 200 else r.status_code


def test_make_fill_reorder_and_delete_a_collection(client, store, library):
    make_comic(library / "B/Two.cbz")
    sign_in(client)
    scan(store, library)
    one, two, *_ = [r["id"] for r in rows(store).values()]
    key = make(client, "  Best  ")
    assert client.put(f"/api/collections/{key}/comics/{one}").status_code == 204
    assert client.put(f"/api/collections/{key}/comics/{two}").status_code == 204
    assert client.put(f"/api/collections/{key}/comics/{one}").status_code == 204     # already there
    assert client.get("/api/collections").json() == [{"id": key, "name": "Best", "comics": [one, two]}]
    # a comic the browser did not know of stays, at the end
    assert client.put(f"/api/collections/{key}", json={"comics": [two, "unknown", two]}).status_code == 204
    assert client.get("/api/collections").json()[0]["comics"] == [two, one]
    assert client.put(f"/api/collections/{key}", json={"name": "Better"}).status_code == 204
    assert client.delete(f"/api/collections/{key}/comics/{two}").status_code == 204
    assert client.get("/api/collections").json() == [{"id": key, "name": "Better", "comics": [one]}]
    assert client.delete(f"/api/collections/{key}").status_code == 204
    assert client.get("/api/collections").json() == []


def test_collection_names(client):
    sign_in(client)
    first = make(client, "Été")
    assert make(client, "ÉTÉ") == 409 and make(client, "   ") == 422 and make(client, "x" * 101) == 422
    second = make(client, "apple")
    assert [c["name"] for c in client.get("/api/collections").json()] == ["apple", "Été"]
    assert client.put(f"/api/collections/{second}", json={"name": "été"}).status_code == 409
    assert client.put(f"/api/collections/{first}", json={"name": "été"}).status_code == 204   # its own name


def test_what_is_not_there(client, store, library):
    sign_in(client)
    scan(store, library)
    comic = next(iter(rows(store).values()))["id"]
    assert client.put("/api/collections/none", json={"name": "a"}).status_code == 404
    assert client.delete("/api/collections/none").status_code == 404
    assert client.put(f"/api/collections/none/comics/{comic}").status_code == 404
    assert client.put(f"/api/collections/{make(client, 'a')}/comics/none").status_code == 404


def test_collections_and_stats_need_a_login(client):
    for method, url in (("get", "collections"), ("post", "collections"), ("put", "collections/a"), ("delete", "collections/a"),
                        ("put", "collections/a/comics/b"), ("delete", "collections/a/comics/b"), ("get", "stats"),
                        ("put", "comics/a/pages/0/panels"), ("delete", "comics/a/pages/0/panels")):
        assert getattr(client, method)(f"/api/{url}").status_code == 401, url
