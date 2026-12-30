"""Signing in and out, one's own account, and the users that the admin makes."""
from typing import Literal

from fastapi import Depends, HTTPException, Query, Request, Response

from .. import audit
from ..accounts import ADMIN, runs
from ..answers import saved
from ..bodies import ChangedUser, Login, Look, NewKey, NewUser, OwnPassword, OwnSettings, Preferences, user_name
from ..guard import COOKIE, WRONG
from ..shelves import alike, composed

MAIN = "Only the main admin can do this"


def add(app, parts):
    store, uploads, tongues, updates, session_key, signed_in = parts.store, parts.uploads, parts.tongues, parts.updates, parts.session_key, parts.signed_in
    user, start_session, check_password, admins = parts.user, parts.start_session, parts.check_password, parts.admins

    @app.post("/api/login")
    def login(body: Login, request: Request, response: Response):
        found = store.user_named(body.name)
        check_password(request, found["name"] if found else alike(body.name), body.password, found["password"] if found and not found["disabled"] else None, WRONG)
        if not start_session(found["id"], found["password"], request, response):     # changed while it was compared
            raise HTTPException(401, WRONG)
        audit.note(request, found["name"])
        return {"id": found["id"], "must_change": bool(found["must_change"])}

    @app.post("/api/logout", status_code=204, dependencies=[Depends(signed_in)])
    def logout(request: Request, response: Response):
        with store.db() as db:
            db.execute("DELETE FROM sessions WHERE token=?", (session_key(request.cookies[COOKIE]),))
        response.delete_cookie(COOKIE)
        response.headers["Clear-Site-Data"] = '"cache"'

    @app.get("/api/activity", dependencies=admins)
    def activity(before: int | None = Query(None, ge=1, le=2**62), about: Literal["", "titles", "people", "setup"] = ""):
        """What was changed, the newest first. `next` is the `before` of the part after this one."""
        found = audit.entries(store, before, 101, audit.GROUPS.get(about))
        return {"entries": found[:100], "next": found[99]["id"] if len(found) > 100 else None}

    @app.get("/api/me")
    def about_me(me=Depends(signed_in)):
        into = set() if me["must_change"] else {one["id"] for one in store.libraries(me) if uploads.may(me) and not uploads.problem(one)}
        mine = [] if me["must_change"] else store.named_libraries(me, into)
        return {"id": me["id"], "name": me["name"], "admin": runs(me), "fix": runs(me) or bool(me["fix"]),
                "edit": runs(me) or bool(me["edit"]), "whole_page": bool(me["whole_page"]), "near_end": bool(me["near_end"]),
                "upload": bool(into), "download": runs(me) or bool(me["download"]), "share": runs(me) or bool(me["share"]), "watch": runs(me) or bool(me["watch"]),
                "must_change": bool(me["must_change"]), "version": updates.version, "languages": tongues.all(),
                "update": updates.newer() if runs(me) else None,       # nobody else can update it
                "settings": None if me["must_change"] else store.own_settings(me["id"]), "looks": [] if me["must_change"] else store.looks(me["id"]),
                "libraries": [{"id": one["id"], "name": one["name"], "upload": one["id"] in into} for one in mine]}

    @app.put("/api/me/password", status_code=204)
    def own_password(body: OwnPassword, request: Request, response: Response, me=Depends(signed_in)):
        if not me["must_change"]:
            check_password(request, me["name"], body.old, me["password"], "The current password is not right")
        now = store.set_password(me["id"], body.password, me["password"], session_key(request.cookies[COOKIE]))
        if not now or not start_session(me["id"], now, request, response):
            raise HTTPException(403, "Your password was changed meanwhile. Sign in again")

    @app.put("/api/me/preferences", status_code=204)
    def own_preferences(body: Preferences, me=Depends(user)):
        store.save_preferences(me["id"], **body.model_dump(exclude_unset=True))

    @app.put("/api/me/settings")
    def save_own_settings(body: OwnSettings, me=Depends(user)):
        return store.save_settings(me["id"], body.model_dump(exclude_unset=True))

    def saved_look(me, body, key=None):
        try:
            key = store.save_look(me["id"], body.name, body.model_dump(exclude={"name"}), key)
        except ValueError as e:
            raise HTTPException(409, str(e)) from e
        if not key:
            raise HTTPException(404, "There is no such look")
        return key

    @app.post("/api/me/looks")
    def add_look(body: Look, me=Depends(user)):
        return {"id": saved_look(me, body)}

    @app.put("/api/me/looks/{look_id}", status_code=204)
    def change_look(look_id: str, body: Look, me=Depends(user)):
        saved_look(me, body, look_id)

    @app.delete("/api/me/looks/{look_id}", status_code=204)
    def delete_look(look_id: str, me=Depends(user)):
        if not store.delete_look(me["id"], look_id):
            raise HTTPException(404, "There is no such look")

    @app.get("/api/me/sessions")
    def own_sessions(request: Request, me=Depends(user)):
        """Where one is signed in. The tokens stay here."""
        here = session_key(request.cookies[COOKIE])
        found = [{"id": s["id"], "device": s["device"], "used": s["used"], "current": s["token"] == here} for s in store.sessions(me["id"])]
        return sorted(found, key=lambda s: not s["current"])

    @app.delete("/api/me/sessions", status_code=204)
    def end_other_sessions(request: Request, me=Depends(user)):
        store.end_sessions(me["id"], session_key(request.cookies[COOKIE]))

    @app.delete("/api/me/sessions/{session_id}", status_code=204)
    def end_session(session_id: str, request: Request, me=Depends(user)):
        here = session_key(request.cookies[COOKIE])
        if any(s["id"] == session_id and s["token"] == here for s in store.sessions(me["id"])):
            raise HTTPException(409, "This is the device you are using. Press Sign out instead")
        store.end_sessions(me["id"], here, session_id)

    @app.get("/api/me/keys")
    def own_keys(me=Depends(user)):
        return store.keys(me["id"])

    @app.post("/api/me/keys")
    def add_key(body: NewKey, request: Request, response: Response, me=Depends(user)):
        """Asks for the password, so that a browser left open does not give lasting access."""
        if body.admin and not runs(me):
            raise HTTPException(403, "Only the admin can do this")
        check_password(request, me["name"], body.password, me["password"], "The password is not right")
        days = body.days if "days" in body.model_fields_set or not body.admin else 90
        if not (made := store.add_key(me["id"], body.name, days, me["password"], body.admin)):
            raise HTTPException(409, "You have too many keys. Remove one first")
        response.headers["Cache-Control"] = "no-store"
        return made

    @app.delete("/api/me/keys/{key_id}", status_code=204)
    def end_key(key_id: str, request: Request, me=Depends(user)):
        name = store.end_key(me["id"], key_id)
        audit.note(request, name, 0 if name is None else 1)

    def person(user_id: str, me=Depends(user)):
        if user_id == ADMIN:
            raise HTTPException(409, "The admin can see everything, and only has a password to change")
        if not (found := store.user(user_id)):
            raise HTTPException(404, "No such user")
        if found["admin"] and me["id"] != ADMIN:
            raise HTTPException(403, MAIN)
        return found

    def makes(body, me):
        """Making an admin, or taking that away, is for the main one."""
        if body.admin is not None and me["id"] != ADMIN:
            raise HTTPException(403, MAIN)

    @app.get("/api/users", dependencies=admins)
    def users():
        return [{**u, **{flag: bool(u[flag]) for flag in ("must_change", "disabled", "fix", "edit", "upload", "download", "share", "watch", "all_libraries", "whole_page", "near_end", "unrated")}, "admin": runs(u)} for u in store.users()]

    @app.post("/api/users", dependencies=admins)
    def add_user(body: NewUser, me=Depends(user)):
        makes(body, me)
        return {"id": saved(store.save_user(**body.model_dump()), "user")}

    @app.put("/api/users/{user_id}", status_code=204, dependencies=admins)
    def change_user(body: ChangedUser, found=Depends(person), me=Depends(user)):
        makes(body, me)
        if body.name and body.name == " ".join(composed(found["name"]).split()):
            body.name = None        # not changed. One from before may have spaces
        elif body.name:
            try:
                user_name(body.name)
            except ValueError as e:
                raise HTTPException(422, str(e)) from None
        saved(store.save_user(found["id"], **body.model_dump()), "user")

    @app.delete("/api/users/{user_id}", status_code=204, dependencies=admins)
    def delete_user(found=Depends(person)):
        store.delete_user(found["id"])

    @app.get("/api/users/{user_id}/comics", dependencies=admins)
    def what_a_user_sees(found=Depends(person)):
        return [{"id": r["id"], "title": r["title"]} for r in store.library(found)]
