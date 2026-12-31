"""Who is asking: signing in, sessions, and what each user may do."""
import hashlib
import ipaddress
import logging
import secrets
import threading
import time
from collections import Counter

import anyio
from fastapi import Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from . import audit
from .accounts import matches, runs
from .busy import BUSY, Turns
from .devices import device
from .store import USED_SECONDS

log = logging.getLogger(__name__)

COOKIE = "panelglide"
SESSION_SECONDS = 90 * 24 * 3600
ATTEMPTS, ATTEMPTS_IN_ALL, WINDOW = 5, 30, 60      # wrong passwords for one name, for all names, and the seconds
OFTEN = 30                  # right passwords for one name, in the same time
FOR_NAME, LONG = 100, 3600      # wrong passwords for one name from everywhere, and the seconds. Not for where it was right before
FEW, FOR_NAME_AT_ALL = 2, 1000     # after those, how many each other place still has, so that one that guesses does not lock out everybody, and where that ends
IN_LINE, FROM_ONE = 20, 10      # passwords that wait to be compared, and those from one place
PATIENCE = 60               # seconds for the next piece of what is sent, and for all of it from who is not known
KNOWN = 50                  # how many of those places are remembered for each name
MOST_SESSIONS = 50          # of one user. The one used longest ago ends
WHO = "PanelGlide-User"      # the user a request is meant for
WRONG = "Wrong name or password"


class Measured:
    """Refuses a request that is too large while it comes in, before all of it is in memory."""
    ANYONE, MOST = 64 * 1024, 32 * 1024 ** 2
    TEXT, LONG = 5 * 1024 ** 2, {"/api/details/rows"}      # of JSON, which takes many times that in memory. The table for many titles can be longer
    LARGER = {"/api/panels/files": 101 * 1024 ** 2, "/api/v1/panels/imports": 101 * 1024 ** 2}       # these go to the disk piece by piece, and say themselves what is too much

    def __init__(self, app, signed_in):
        self.app, self.signed_in = app, signed_in

    async def __call__(self, scope, receive, send):
        size, known, path, began = 0, False, scope.get("path"), time.monotonic()
        # Without either of these nothing comes, and an answer that takes long to begin must not end here
        more = any(name.lower() == b"transfer-encoding" or name.lower() == b"content-length" and value.strip() != b"0" for name, value in scope.get("headers", ()))
        most = self.LARGER.get(path) or (self.TEXT if path not in self.LONG and any(
            name.lower() == b"content-type" and b"json" in value.lower() for name, value in scope.get("headers", ())) else self.MOST)

        async def measured():
            nonlocal size, known, more
            if not more:        # only to hear that they are gone, which can take as long as it wants
                return await receive()
            try:
                with anyio.fail_after(PATIENCE if known else max(0, began + PATIENCE - time.monotonic())):
                    message = await receive()
            except TimeoutError:
                raise HTTPException(408, "This took too long to arrive") from None
            more = message.get("more_body", False)
            size += len(message.get("body", b""))
            if size > self.ANYONE and not known:
                await run_in_threadpool(self.signed_in, Request(scope))
                known = True
            if size > most:
                raise HTTPException(413, "This is too much for one request")
            return message

        await self.app(scope, measured if scope["type"] == "http" else receive, send)


class Ended(HTTPException):
    """This device was signed out from another one, so it must not keep comics either."""

    def __init__(self):
        super().__init__(401, "This device was signed out")


def foreign(request):
    """Whether a page of another site or app sent this. Its forms come with the cookie if only the port differs, but not with the header that ours sends."""
    if site := request.headers.get("Sec-Fetch-Site"):
        return site not in ("same-origin", "none")
    origin = request.headers.get("Origin")      # browsers send only this where there is no https
    return bool(origin) and origin.partition("://")[2].lower() != request.headers.get("Host", "").lower()


def network(address):
    """Who asks. One home or server has many IPv6 addresses, which count as one."""
    try:
        ip = ipaddress.ip_address(address.split("%")[0])
    except ValueError:
        return address
    if ip.version == 4:
        return str(ip)
    return str(ip.ipv4_mapped or ipaddress.ip_network((int(ip), 64), strict=False))


def guard(store, uploads):
    """The checks that routes depend on, by name."""
    failures, right, by_name, failures_lock = {}, {}, {}, threading.Lock()
    comparing, waiting = Turns(1, 30, IN_LINE), Counter()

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
                if request.method not in ("GET", "HEAD") and WHO not in request.headers and foreign(request):
                    raise HTTPException(403, "This request came from another site")
                request.state.me = found      # for the activity log
                return found
        raise HTTPException(401, "Please sign in")

    def user(found=Depends(signed_in)):
        if found["must_change"]:
            raise HTTPException(403, "Choose a new password first")
        return found

    def admin(found=Depends(user)):
        if not runs(found):
            raise HTTPException(403, "Only the admin can do this")
        return found

    def fixer(found=Depends(user)):
        if not runs(found) and not found["fix"]:
            raise HTTPException(403, "Only the admin can do this")
        return found

    def editor(found=Depends(user)):
        if not runs(found) and not found["edit"]:
            raise HTTPException(403, "Only the admin can do this")
        return found

    def watcher(found=Depends(user)):
        if not runs(found) and not found["watch"]:
            raise HTTPException(403, "Only the admin can do this")
        return found

    def still(request, check=editor):
        """Checks again, after a long wait, who asks. They can have been signed out, or have lost the right, meanwhile."""
        return check(user(signed_in(request)))

    def uploader(found=Depends(user)):
        if not uploads.may(found):
            raise HTTPException(403, "You cannot upload comics. Ask the admin")
        return found

    def downloader(found=Depends(user)):
        if not runs(found) and not found["download"]:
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
            db.execute("DELETE FROM sessions WHERE user_id=? AND token NOT IN (SELECT token FROM sessions WHERE user_id=? ORDER BY used DESC, expires DESC LIMIT ?)",
                       (user_id, user_id, MOST_SESSIONS))
        response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True, samesite="strict",
                            secure=request.url.scheme == "https")
        return True

    def been(address, called):
        """Whether the password for this name was right from there before."""
        with store.db() as db:
            return bool(db.execute("SELECT 1 FROM places WHERE name=? AND place=?", (called, session_key(address))).fetchone())

    def tried(who, now):
        """The wrong passwords for this name from there, how many for all names, and the right ones. Refuses one more if that is too many."""
        address, called = who
        for some, seconds in ((failures, WINDOW), (right, WINDOW), (by_name, LONG)):
            for key in [k for k, times in some.items() if (times[-1][0] if some is by_name else times[-1]) <= now - seconds]:
                del some[key]
        recent = [t for t in failures.get(who, []) if t > now - WINDOW]
        in_all = sum(t > now - WINDOW for (a, _), times in failures.items() if a == address for t in times)
        often = [t for t in right.get(who, []) if t > now - WINDOW]
        if len(recent) >= ATTEMPTS or in_all >= ATTEMPTS_IN_ALL or len(often) >= OFTEN:
            raise HTTPException(429, "Too many attempts. Wait a minute.")
        anywhere = [a for t, a in by_name.get(called, []) if t > now - LONG]
        if len(anywhere) >= FOR_NAME and (anywhere.count(address) >= FEW or len(anywhere) >= FOR_NAME_AT_ALL) and not been(*who):
            raise HTTPException(429, "Too many wrong passwords for this name. Try again in an hour, or from where you signed in before")
        return recent, in_all, often

    def check_password(request, name, password, stored, problem):
        """Counts wrong ones by name, so that signing in as oneself does not allow more guesses for others. `name` is that of
        the user who was found, so all ways to type it count as one.

        Passwords are compared one at a time, as that takes memory, and so that each is counted before the next. Only a few wait for that."""
        address = network(request.client.host if request.client else "")
        who = address, (called := name.strip().casefold())
        with failures_lock:
            tried(who, time.time())
            if waiting[address] >= FROM_ONE:
                raise HTTPException(429, BUSY)
            waiting[address] += 1
        try:
            with comparing.turn():
                now = time.time()
                with failures_lock:
                    recent, in_all, often = tried(who, now)
                good = matches(password, stored)
                with failures_lock:
                    if good:
                        failures.pop(who, None)
                        right[who] = often + [now]
                    else:
                        failures[who] = recent + [now]
                        by_name[called] = [*(one for one in by_name.get(called, []) if one[0] > now - LONG), (now, address)][-FOR_NAME_AT_ALL:]
        finally:
            with failures_lock:
                waiting[address] -= 1
                if not waiting[address]:
                    del waiting[address]
        if not good:
            # Not what was typed as an unknown name: it may be a password
            log.warning("wrong password for %s from %s%s", repr(called) if stored else "a name that cannot sign in", address,
                        ", who has to wait now" if len(recent) + 1 >= ATTEMPTS or in_all + 1 >= ATTEMPTS_IN_ALL else "")
            audit.record(store, audit.FAILED, about=called if stored else None, place=address)
            raise HTTPException(401 if problem == WRONG else 403, problem)
        with store.db() as db:
            db.execute("INSERT OR REPLACE INTO places VALUES (?,?,?)", (called, session_key(address), now))
            db.execute("DELETE FROM places WHERE name=? AND place NOT IN (SELECT place FROM places WHERE name=? ORDER BY at DESC LIMIT ?)", (called, called, KNOWN))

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
            "wanted": wanted, "readable": readable, "still": still,
            "private": [Depends(user)], "admins": [Depends(admin)], "fixers": [Depends(fixer)], "editors": [Depends(editor)]}
