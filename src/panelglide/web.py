"""The HTTP API and the status page."""
import hashlib
import hmac
import secrets
import threading
import time
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .archive import ArchiveError
from .pages import PageCache, page_names
from .scan import scan

COOKIE = "panelglide"
SESSION_SECONDS = 90 * 24 * 3600
ATTEMPTS, WINDOW = 5, 60
PUBLIC = ("id", "title", "authors", "series", "series_index", "direction", "state", "missing", "error",
          "page_count", "pages_done", "unsure_pages")


class Login(BaseModel):
    password: str = Field(max_length=1000)


class Running(BaseModel):
    running: bool


class Direction(BaseModel):
    direction: Literal["ltr", "rtl"]


class Place(BaseModel):
    page: int = Field(ge=0, le=100_000)


class Scanner:
    def __init__(self, store, library):
        self.store, self.library, self.lock = store, library, threading.Lock()

    def run(self):
        """False if a scan is already going."""
        if not self.lock.acquire(blocking=False):
            return False
        try:
            self.store.set("scan", {"active": True})
            try:
                result = {"counts": scan(self.store, self.library), "error": None}
            except Exception as e:
                result = {"counts": None, "error": str(e)}
            self.store.set("scan", {"active": False, "finished": time.time(), **result})
            print("scan:", result["error"] or result["counts"], flush=True)
        finally:
            self.lock.release()
        return True

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()

    def daily(self):
        def loop():
            while True:
                self.run()
                time.sleep(24 * 3600)
        threading.Thread(target=loop, daemon=True).start()


def create_app(store, library, password, cache_bytes=5 * 1024 ** 3, scanner=None):
    if not password:
        raise ValueError("a password is required")
    library = Path(library)
    cache = PageCache(store.data / "cache", cache_bytes)
    scanner = scanner or Scanner(store, library)
    app = FastAPI(title="PanelGlide", docs_url=None, redoc_url=None, openapi_url=None)
    failures, failures_lock = {}, threading.Lock()

    def session_key(token):
        # Includes the password, so changing it ends every session
        return hmac.new(password.encode(), token.encode(), hashlib.sha256).hexdigest()

    def signed_in(request: Request):
        token = request.cookies.get(COOKIE)
        if token:
            with store.db() as db:
                if db.execute("SELECT 1 FROM sessions WHERE token=? AND expires>?",
                              (session_key(token), time.time())).fetchone():
                    return
        raise HTTPException(401, "Please sign in")

    def wanted(comic_id: str):
        comic = store.comic(comic_id)
        if not comic:
            raise HTTPException(404, "No such comic")
        return comic

    def readable(comic=Depends(wanted)):
        if comic["missing"]:
            raise HTTPException(404, "The comic's file is missing from the library")
        return comic

    private = [Depends(signed_in)]

    @app.middleware("http")
    async def headers(request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'"
        return response

    @app.get("/api/health")
    def health():
        store.get("running")
        return {"ok": True}

    @app.post("/api/login", status_code=204)
    def login(body: Login, request: Request, response: Response):
        who, now = request.client.host if request.client else "", time.time()
        with failures_lock:
            for key in [k for k, times in failures.items() if times[-1] <= now - WINDOW]:
                del failures[key]
            recent = [t for t in failures.get(who, []) if t > now - WINDOW]
            if len(recent) >= ATTEMPTS:
                raise HTTPException(429, "Too many attempts. Wait a minute.")
            if not hmac.compare_digest(body.password.encode(), password.encode()):
                failures[who] = recent + [now]
                raise HTTPException(401, "Wrong password")
            failures.pop(who, None)
        token = secrets.token_urlsafe(32)
        with store.db() as db:
            db.execute("DELETE FROM sessions WHERE expires<=?", (now,))
            db.execute("INSERT INTO sessions VALUES (?,?)", (session_key(token), now + SESSION_SECONDS))
        response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True, samesite="strict",
                            secure=request.url.scheme == "https")

    @app.post("/api/logout", status_code=204, dependencies=private)
    def logout(request: Request, response: Response):
        with store.db() as db:
            db.execute("DELETE FROM sessions WHERE token=?", (session_key(request.cookies[COOKIE]),))
        response.delete_cookie(COOKIE)

    @app.get("/api/status", dependencies=private)
    def status():
        with store.db() as db:
            counts = {r[0]: r[1] for r in
                      db.execute("SELECT state, count(*) FROM comics WHERE missing=0 GROUP BY state")}
            missing = db.execute("SELECT count(*) FROM comics WHERE missing=1").fetchone()[0]
            current = db.execute("SELECT * FROM comics WHERE state='processing' LIMIT 1").fetchone()
        return {"running": store.get("running", False), "counts": counts, "missing": missing,
                "current": {k: current[k] for k in PUBLIC} if current else None,
                "pages_per_minute": store.get("speed"), "worker": store.get("worker"), "scan": store.get("scan")}

    @app.post("/api/worker", status_code=204, dependencies=private)
    def worker(body: Running):
        store.set("running", body.running)

    @app.post("/api/scan", status_code=202, dependencies=private)
    def start_scan():
        scanner.start()

    @app.get("/api/comics", dependencies=private)
    def comics():
        with store.db() as db:
            rows = db.execute("SELECT c.*, p.page FROM comics c LEFT JOIN progress p ON p.comic_id=c.id "
                              "ORDER BY coalesce(nullif(series, ''), title) COLLATE NOCASE, series_index, "
                              "title COLLATE NOCASE").fetchall()
        return [{**{k: r[k] for k in PUBLIC}, "place": r["page"]} for r in rows]

    @app.get("/api/comics/{comic_id}", dependencies=private)
    def open_comic(comic=Depends(readable)):
        """Opening a comic that is still waiting moves it to the front of the queue."""
        store.bump(comic["id"])
        result = store.read_panels(comic["id"]) if comic["state"] == "done" else None
        try:
            pages = result["pages"] if result else [{"name": n} for n in page_names(library / comic["path"], comic)]
        except (ArchiveError, OSError) as e:
            raise HTTPException(422, f"Cannot read this comic: {e}") from e
        with store.db() as db:
            place = db.execute("SELECT page FROM progress WHERE comic_id=?", (comic["id"],)).fetchone()
        return {**{k: comic[k] for k in PUBLIC}, "place": place[0] if place else None, "pages": pages}

    @app.get("/api/comics/{comic_id}/pages/{number}", dependencies=private)
    def page(number: int, width: int = 1600, comic=Depends(readable)):
        try:
            data = cache.get(library / comic["path"], comic, number, width)
        except IndexError:
            raise HTTPException(404, "No such page") from None
        except (ArchiveError, OSError) as e:
            raise HTTPException(422, f"Cannot read this page: {e}") from e
        return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})

    @app.put("/api/comics/{comic_id}/place", status_code=204, dependencies=private)
    def place(body: Place, comic=Depends(wanted)):
        with store.db() as db:
            db.execute("INSERT INTO progress VALUES (?,?,?) ON CONFLICT(comic_id) DO UPDATE SET "
                       "page=excluded.page, updated=excluded.updated", (comic["id"], body.page, time.time()))

    @app.put("/api/comics/{comic_id}/direction", status_code=204, dependencies=private)
    def direction(body: Direction, comic=Depends(wanted)):
        store.set_direction(comic["id"], body.direction)

    @app.post("/api/comics/{comic_id}/process", status_code=204, dependencies=private)
    def process(comic=Depends(readable)):
        store.retry(comic["id"])
        store.bump(comic["id"])

    static = Path(__file__).with_name("static")

    @app.get("/")
    def index():
        return FileResponse(static / "index.html")

    @app.get("/app.js")
    def script():
        return FileResponse(static / "app.js")

    @app.get("/app.css")
    def style():
        return FileResponse(static / "app.css")

    return app
