"""The version, and whether a newer release is out."""
import json
import re
import threading
import tomllib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from panelglide import __version__, fetch, updates
from panelglide.updates import LATEST, Updates
from panelglide.web import create_app
from test_access import NEW
from test_app import library, sign_in, store  # noqa: F401 (fixtures)


def answering(answer, asked=None):
    def get(url, **more):
        if asked is not None:
            asked.append((url, more))
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, bytes) else json.dumps(answer).encode(), "application/json"
    return get


def test_the_version_is_the_one_that_is_released():
    project = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text("utf-8"))["project"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", __version__), "it is compared as numbers"
    assert __version__ == project["version"]
    assert fetch.AGENT == f"PanelGlide/{__version__}"


@pytest.mark.parametrize("tag, newer", [("v1.2.0", "1.2.0"), ("1.1.1", "1.1.1"), ("v1.10.0", "1.10.0"), ("v1.1.0", None), ("v1.0.9", None), ("v0.9.0", None)])
def test_only_a_newer_release_is_shown(tag, newer):
    asked = []
    found = Updates("1.1.0", answering({"tag_name": tag, "html_url": "https://elsewhere.example/"}, asked))
    assert found.newer() is None
    assert found.check()
    assert found.newer() == (newer and {"version": newer, "url": f"https://github.com/rgathub/panelglide/releases/tag/v{newer}"})
    assert [url for url, _ in asked] == [LATEST]


@pytest.mark.parametrize("answer", [fetch.FetchError("away"), b"<html>", b"\xff", [], {}, {"tag_name": None}, {"tag_name": "v2.0.0-rc1"},
                                    {"tag_name": "v2.0.0/../../x"}, {"tag_name": "v" + "9" * 5000 + ".0.0"}, {"tag_name": "v٢.٠.٠"}])
def test_an_answer_of_no_use_changes_nothing(answer):
    found = Updates("1.1.0", answering({"tag_name": "v1.2.0"}))
    assert found.check()
    found._get = answering(answer)
    assert not found.check()
    assert found.newer()["version"] == "1.2.0"


def test_it_asks_again_later(monkeypatch):
    monkeypatch.setattr(updates, "EVERY", .01)
    stopping, enough, asked = threading.Event(), threading.Event(), []

    def get(*_, **__):
        asked.append(1)
        if len(asked) == 3:
            enough.set()
        return b'{"tag_name": "v9.0.0"}', ""
    found = Updates("1.1.0", get)
    found.start(stopping)
    assert enough.wait(5)
    stopping.set()
    assert found.newer()


def test_everyone_sees_the_version_and_the_admin_the_update(store, library):
    found = Updates("1.1.0", answering({"tag_name": "v1.2.0"}))
    app = create_app(store, library.parent, "secret", updates=found)
    store.save_user(name="Kid", password=NEW, tag_access="all")
    admin, kid = TestClient(app), TestClient(app)
    sign_in(admin)
    sign_in(kid, NEW, "Kid")
    assert (admin.get("/api/me").json()["version"], admin.get("/api/me").json()["update"]) == ("1.1.0", None)
    found.check()
    assert admin.get("/api/me").json()["update"]["version"] == "1.2.0"
    assert (kid.get("/api/me").json()["version"], kid.get("/api/me").json()["update"]) == ("1.1.0", None)
    assert "1.1.0" not in TestClient(app).get("/api/health").text
