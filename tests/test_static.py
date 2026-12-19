from fastapi.testclient import TestClient

from panelglide.store import Store
from panelglide.web import create_app


def test_the_web_app_is_served_signed_out(tmp_path):
    static = tmp_path / "static"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text("<p>app", "utf-8")
    (static / "secret").write_text("x", "utf-8")
    (static / "assets" / "index-a1_B.js").write_text("1", "utf-8")
    client = TestClient(create_app(Store(tmp_path / "data"), tmp_path, "secret", static=static))
    page = client.get("/")
    assert page.text == "<p>app" and page.headers["cache-control"] == "no-cache"
    script = client.get("/assets/index-a1_B.js")
    assert script.status_code == 200 and "immutable" in script.headers["cache-control"]
    assert "default-src 'self'" in script.headers["content-security-policy"]
    for path in ("/assets/../secret", "/assets/%2e%2e%2fsecret", "/assets/..%5csecret", "/assets/none.js", "/secret"):
        assert client.get(path).status_code == 404, path


def test_a_missing_build_says_so(tmp_path):
    client = TestClient(create_app(Store(tmp_path / "data"), tmp_path, "secret", static=tmp_path / "none"))
    assert client.get("/").status_code == 503 and "npm run build" in client.get("/").text
