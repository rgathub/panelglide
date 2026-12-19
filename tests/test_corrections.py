import os

from test_app import client, library, make_comic, rows, sign_in, store, work  # noqa: F401 (fixtures)

from panelglide.scan import scan

LEFT, RIGHT = {"x": 0, "y": 0, "w": .5, "h": 1}, {"x": .5, "y": 0, "w": .5, "h": 1}


def fix(client, comic, page=0, mode="panels", panels=(LEFT, RIGHT)):
    return client.put(f"/api/comics/{comic}/pages/{page}/panels", json={"mode": mode, "panels": list(panels)}).status_code


def page(client, comic, number=0):
    return client.get(f"/api/comics/{comic}").json()["pages"][number]


def test_correct_and_reset_a_page(client, store, library):
    sign_in(client)
    comic = work(store, library)["id"]
    before = page(client, comic)
    assert fix(client, comic) == 204
    after = page(client, comic)
    assert after["panels"] == [LEFT, RIGHT] and after["mode"] == "panels" and after["corrected"] is True
    assert "corrected" not in page(client, comic, 1)
    assert fix(client, comic, mode="full", panels=()) == 204
    assert page(client, comic)["mode"] == "full" and page(client, comic)["panels"] == []
    assert client.delete(f"/api/comics/{comic}/pages/0/panels").status_code == 204
    assert page(client, comic) == before
    assert client.delete(f"/api/comics/{comic}/pages/0/panels").status_code == 204


def test_bad_corrections_are_refused(client, store, library):
    sign_in(client)
    comic = work(store, library)["id"]
    for panels in ([], [{**LEFT, "x": -.1}], [{**LEFT, "x": .6}], [{**LEFT, "w": .001}], [{"x": 0, "y": 0, "w": 1}], [LEFT] * 101):
        assert fix(client, comic, panels=panels) == 422, panels
    assert client.put(f"/api/comics/{comic}/pages/0/panels", content='{"mode":"panels","panels":[{"x":NaN,"y":0,"w":1,"h":1}]}',
                      headers={"Content-Type": "application/json"}).status_code == 422
    assert fix(client, comic, page=999) == 404 and fix(client, comic, page=-1) == 404
    with store.db() as db:
        db.execute("UPDATE comics SET state='queued'")
    assert fix(client, comic) == 409


def test_corrections_survive_direction_and_processing_again(client, store, library):
    sign_in(client)
    comic = work(store, library)["id"]
    fix(client, comic)
    client.put(f"/api/comics/{comic}/direction", json={"direction": "ltr"})
    assert page(client, comic)["panels"] == [LEFT, RIGHT]
    store.retry(comic)
    work(store, library)
    assert page(client, comic)["panels"] == [LEFT, RIGHT]


def test_a_replaced_page_of_another_size_loses_its_correction(client, store, library):
    sign_in(client)
    done = work(store, library)
    fix(client, done["id"])
    result = store.read_panels(done["id"])
    result["pages"][0]["width"] += 1
    store.write_json(store.panels / f"{done['id']}.json", result)
    assert "corrected" not in page(client, done["id"])


def test_a_corrected_page_is_not_counted_as_shown_whole(client, store, library):
    sign_in(client)
    done = work(store, library)
    result = store.read_panels(done["id"])
    for p in result["pages"]:
        p.update(mode="full", panels=[], reason="models unsure")
    store.write_json(store.panels / f"{done['id']}.json", result)
    fix(client, done["id"])
    assert store.comic(done["id"])["unsure_pages"] == len(result["pages"]) - 1
    client.delete(f"/api/comics/{done['id']}/pages/0/panels")
    assert store.comic(done["id"])["unsure_pages"] == len(result["pages"])


def test_home_shows_the_corrected_panel(client, store, library):
    sign_in(client)
    comic = work(store, library)["id"]
    fix(client, comic)
    client.put(f"/api/comics/{comic}/place", json={"page": 0, "panel": 1})
    shelf = client.get("/api/home").json()[0]
    assert shelf["comics"][0]["stop"]["box"] == RIGHT
