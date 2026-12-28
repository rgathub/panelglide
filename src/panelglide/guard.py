"""Who is asking: signing in, sessions, and what each user may do."""
import hashlib
import secrets
import threading
import time

from fastapi import Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from .accounts import ADMIN, matches
from .devices import device
from .store import USED_SECONDS

COOKIE = "panelglide"
SESSION_SECONDS = 90 * 24 * 3600
ATTEMPTS, ATTEMPTS_IN_ALL, WINDOW = 5, 30, 60      # wrong passwords for one name, for all names, and the seconds
WHO = "PanelGlide-User"      # the user a request is meant for
WRONG = "Wrong name or password"


class Measured:
    """Refuses a request that is too large while it comes in, before all of it is in memory."""
    ANYONE, MOST = 64 * 1024, 32 * 1024 ** 2

    def __init__(self, app, signed_in):
        self.app, self.signed_in = app, signed_in

    async def __call__(self, scope, receive, send):
        size, known = 0, False

        async def measured():
            nonlocal size, known
            message = await receive()
            size += len(message.get("body", b""))
            if size > self.ANYONE and not known:
                await run_in_threadpool(self.signed_in, Request(scope))
                known = True
            if size > self.MOST:
                raise HTTPException(413, "This is too much for one request")
            return message

        await self.app(scope, measured if scope["type"] == "http" else receive, send)


class Ended(HTTPException):
    """This device was signed out from another one, so it must not keep comics either."""

    def __init__(self):
        super().__init__(401, "This device was signed out")


def guard(store, uploads):
    """The checks that routes depend on, by name."""
    failures, failures_lock = {}, threading.Lock()

    def session_key(token):
        return hashlib.sha256(token.encode()).hexdigest()

    def signed_in(request: Request):
        """The user, who may still have to choose a password."""
        if token := request.cookies.get(COOKIE):
            key, now = session_key(token), time.time()
            with store.db() as db:
                found = db.execute("SELECT u.*, s.used FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=? AND s.expires>? "
                                   "AND u.disabled=0", (key, now)).fetchone()
                if found and not now - USED_SECONDS < (found["used"] or 0) <= now:
                    db.execute("UPDATE sessions SET used=?, device=? WHERE token=?", (now, device(request.headers.get("User-Agent", "")), key))
                elif not found and db.execute("SELECT 1 FROM ended WHERE token=?", (key,)).fetchone():
                    raise Ended
            # A page that someone else left open must not act as the one who signed in after them
            if found and request.headers.get(WHO, found["id"]) == found["id"]:
                return found
        raise HTTPException(401, "Please sign in")

    def user(found=Depends(signed_in)):
        if found["must_change"]:
            raise HTTPException(403, "Choose a new password first")
        return found

    def admin(found=Depends(user)):
        if found["id"] != ADMIN:
            raise HTTPException(403, "Only the admin can do this")
        return found

    def fixer(found=Depends(user)):
        if found["id"] != ADMIN and not found["fix"]:
            raise HTTPException(403, "Only the admin can do this")
        return found

    def editor(found=Depends(user)):
        if found["id"] != ADMIN and not found["edit"]:
            raise HTTPException(403, "Only the admin can do this")
        return found

    def watcher(found=Depends(user)):
        if found["id"] != ADMIN and not found["watch"]:
            raise HTTPException(403, "Only the admin can do this")
        return found

    def uploader(found=Depends(user)):
        if not uploads.may(found):
            raise HTTPException(403, "You cannot upload comics. Ask the admin")
        return found

    def downloader(found=Depends(user)):
        if found["id"] != ADMIN and not found["download"]:
            raise HTTPException(403, "You cannot download comics. Ask the admin")
        return found

    def start_session(user_id, password, request, response):
        """False if `password`, as it is stored, is not theirs any more, or they may not sign in now."""
        token, now = secrets.token_urlsafe(32), time.time()
        with store.db() as db:
            for table in ("sessions", "ended"):
                db.execute(f"DELETE FROM {table} WHERE expires<=?", (now,))
            if not db.execute("INSERT INTO sessions (token, user_id, expires, id, device, used) SELECT ?, id, ?, ?, ?, ? FROM users WHERE id=? AND password=? AND disabled=0",
                              (session_key(token), now + SESSION_SECONDS, secrets.token_hex(16), device(request.headers.get("User-Agent", "")), now,
                               user_id, password)).rowcount:
                return False
        response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True, samesite="strict",
                            secure=request.url.scheme == "https")
        return True

    def check_password(request, name, password, stored, problem):
        """Counts wrong ones by name, so that signing in as oneself does not allow more guesses for others.

        Passwords are compared one at a time, as that takes memory."""
        address, now = request.client.host if request.client else "", time.time()
        who = address, name.strip().casefold()
        with failures_lock:
            for key in [k for k, times in failures.items() if times[-1] <= now - WINDOW]:
                del failures[key]
            recent = [t for t in failures.get(who, []) if t > now - WINDOW]
            in_all = sum(t > now - WINDOW for (a, _), times in failures.items() if a == address for t in times)
            if len(recent) >= ATTEMPTS or in_all >= ATTEMPTS_IN_ALL:
                raise HTTPException(429, "Too many attempts. Wait a minute.")
            if not matches(password, stored):
                failures[who] = recent + [now]
                raise HTTPException(401 if problem == WRONG else 403, problem)
            failures.pop(who, None)

    def wanted(comic_id: str, me=Depends(user)):
        comic = store.seen(me, comic_id)
        if not comic:
            raise HTTPException(404, "No such comic")
        return comic

    def readable(comic=Depends(wanted)):
        if comic["missing"]:
            raise HTTPException(410, "The comic's file is missing from the library")     # not 404: it can come back, so a copy on a device stays
        return comic

    return {"session_key": session_key, "signed_in": signed_in, "user": user, "admin": admin, "fixer": fixer, "editor": editor, "watcher": watcher,
            "uploader": uploader, "downloader": downloader, "start_session": start_session, "check_password": check_password,
            "wanted": wanted, "readable": readable,
            "private": [Depends(user)], "admins": [Depends(admin)], "fixers": [Depends(fixer)], "editors": [Depends(editor)]}
