"""Looks up the details of many titles, one after the other in the background. What it finds is only suggested: a person accepts or refuses it.

`lookups` has a row for each title. `state`: waiting, sure, unsure, none (nothing was found), failed, refused or done. `wanted`: the details that
were missing. `results`: what the providers said, the likeliest first."""
import json
import logging
import threading
import time
from collections import Counter

from . import details
from .access import limited, rule
from .busy import BUSY, Busy, Turns
from .checkup import bare
from .match import MatchError, NotReady, TooMany, _split
from .shelves import series_name

log = logging.getLogger(__name__)

FIELDS = ("authors", "publisher", "year", "genres", "description", "language", "isbn", "cover")       # what can be looked for
TAKEN = ("title", "authors", "series", "series_index", "publisher", "year", "genres", "description", "characters", "teams", "arcs", "language", "isbn", "roles")
FACTS = ("publisher", "year", "language", "isbn")       # those that editions differ in
KEPT, TRIES = 5, 3
GAP, PAUSE, LONGEST = 1.0, 60, 3600       # seconds between two titles, and after a provider had enough
PAGE = 100
MOST_ASKED = 20     # results that are asked for in full when suggestions are accepted. The other titles stay suggested


def _fits(own, r):
    """Whether this result must be about the title."""
    if own["isbn"] and r["isbn"]:
        return own["isbn"] == r["isbn"]
    numbers = own["series_index"], r["series_index"]
    if None not in numbers and numbers[0] != numbers[1]:
        return False
    if not {bare(a) for a in own["authors"]} & {bare(a) for a in r["authors"]}:
        return False
    issue = own.get("series") and r["series"] and None not in numbers and bare(series_name(own["series"])) == bare(r["series"])
    return bool(issue or r["title"] and bare(own["title"]) == bare(r["title"]))


def ranked(own, results, fields=FIELDS):
    """The results, those that must be right first, and whether there are such, which also agree."""
    has = lambda r: sum(bool(r[f]) for f in fields if f in r)
    right = sorted((r for r in results if _fits(own, r)), key=lambda r: -has(r))
    same = lambda f: len({bare(str(r[f])) for r in right if r[f]}) < 2
    return right + [r for r in results if r not in right], bool(right) and all(same(f) for f in FACTS if f in fields)


def sure(own, results, fields=FIELDS[:-2]):
    return ranked(own, results, fields)[1]


def lacking(now, fields):
    return [f for f in fields if now[f] in (None, "", [], False, 0)]


def _now(db, comic_id):
    now = details.read(db, comic_id)
    row = db.execute("SELECT kind, cover, own_cover FROM comics WHERE id=?", (comic_id,)).fetchone()
    return {**now, "cover": bool(row["cover"] or row["own_cover"]), "kind": row["kind"]}


def _near(own, r):
    return bare(r["title"]) == bare(own["title"]), bool(own["series"]) and bare(r["series"]) == bare(series_name(own["series"])) and r["series_index"] == own["series_index"]


def _source(result):
    return result["provider"], result["id"]


class Lookup:
    def __init__(self, store, providers, pause=PAUSE, gap=GAP):
        self.store, self.providers, self.pause, self.gap = store, providers, pause, gap if pause else 0
        self.hold = False       # for tests: adds, but does not begin
        self._asking = Turns(2)
        self._lock, self._thread, self._stop, self._problem, self._until = threading.Lock(), None, threading.Event(), "", None

    def _usable(self, kind=None):
        on = {p["id"] for p in self.providers.list(self.store) if p["ready"] and p["on"]}
        return [p for p in (("google",) if kind == "book" else ("comicvine", "metron", "google")) if p in on]

    # Asking

    def add(self, me, comics, fields, again=False, library=None):
        """How many of these titles are looked up now, or None if the user cannot see one. Those that lack nothing, or were looked up before, are not."""
        if not self._usable():
            raise NotReady("No provider is turned on. The admin can turn one on in Settings, Match")
        allowed, values = rule(me)
        added = 0
        with self.store.db() as db:
            db.execute("BEGIN IMMEDIATE")
            seen = {r[0]: r[1] for r in db.execute(f"SELECT c.id, c.missing FROM comics c WHERE {allowed}", values)}
            if not seen.keys() >= set(comics):
                return None
            if library:
                comics = [r[0] for r in db.execute(f"SELECT c.id FROM comics c WHERE c.library=? AND c.missing=0 AND {allowed} ORDER BY c.title COLLATE NOCASE", (library, *values))]
            for comic_id in dict.fromkeys(comics):
                missing = lacking(_now(db, comic_id), fields)
                old = db.execute("SELECT state, wanted FROM lookups WHERE comic_id=?", (comic_id,)).fetchone()
                known = old and old["state"] not in ("failed", "waiting") and set(missing) <= set(json.loads(old["wanted"]))
                if not missing or seen[comic_id] or known and not again:
                    continue
                db.execute("INSERT OR REPLACE INTO lookups (comic_id, state, wanted, results, tries, at) VALUES (?,'waiting',?,'[]',0,?)", (comic_id, json.dumps(missing), time.time()))
                added += 1
        self.open()
        return added

    def open(self):
        """Begin, or go on after a restart."""
        with self._lock:
            if self.hold or self._thread and self._thread.is_alive() and not self._stop.is_set():
                return
            with self.store.db() as db:
                if not db.execute("SELECT 1 FROM lookups WHERE state='waiting'").fetchone():
                    return
            self._stop = threading.Event()
            self._thread = threading.Thread(target=self._work, args=(self._stop,), daemon=True)
            self._thread.start()

    def stop(self, me):
        """Forget the titles that still wait, of those that the user sees. What was found stays."""
        allowed, values = rule(me)
        with self._lock:
            with self.store.db() as db:
                db.execute(f"DELETE FROM lookups WHERE state='waiting' AND comic_id IN (SELECT c.id FROM comics c WHERE {allowed})", values)
                left = db.execute("SELECT 1 FROM lookups WHERE state='waiting'").fetchone()
            if not left:
                self._stop.set()        # it may be in a long pause
                self._problem, self._until = "", None

    def wait(self, seconds):
        thread = self._thread
        if thread:
            thread.join(seconds)

    # The work

    def _next(self):
        with self.store.db() as db:
            return db.execute("SELECT l.*, c.missing FROM lookups l LEFT JOIN comics c ON c.id=l.comic_id WHERE l.state='waiting' ORDER BY l.tries, l.at, l.rowid LIMIT 1").fetchone()

    def _save(self, comic_id, state, results=(), tries=0):
        with self.store.db() as db:       # not one that was stopped meanwhile
            db.execute("UPDATE lookups SET state=?, results=?, tries=?, at=? WHERE comic_id=? AND state='waiting'", (state, json.dumps(list(results)), tries, time.time(), comic_id))

    def _work(self, stop):
        pause = self.pause
        while not stop.is_set():
            row = self._next()
            if not row:
                with self._lock:        # or one that was added right now would wait for the next
                    if not self._next():
                        if self._stop is stop:
                            self._problem, self._until, self._thread = "", None, None
                        return
                continue
            if row["missing"] is None or row["missing"]:
                with self.store.db() as db:
                    db.execute("DELETE FROM lookups WHERE comic_id=?", (row["comic_id"],))
                continue
            try:
                state, results = self._look(row["comic_id"], json.loads(row["wanted"]))
                self._save(row["comic_id"], state, results)
                self._problem, self._until, pause = "", None, self.pause
                stop.wait(self.gap)
            except (TooMany, NotReady) as e:        # the same one again, later
                self._problem, self._until = str(e), time.time() + pause
                stop.wait(pause)
                pause = min(pause * 2, LONGEST)
            except Exception as e:      # one answer that nobody thought of must not end it
                tries = row["tries"] + 1
                self._problem = str(e) if isinstance(e, MatchError) else f"One title could not be looked up: {type(e).__name__}"
                if not isinstance(e, MatchError):
                    log.exception("a title could not be looked up")
                self._save(row["comic_id"], "failed" if tries >= TRIES else "waiting", tries=tries)
                stop.wait(min(self.pause, 10))

    def _look(self, comic_id, wanted):
        with self.store.db() as db:
            own = _now(db, comic_id)
        usable = self._usable(own["kind"])
        if not usable:
            if not self._usable():
                raise NotReady("No provider is turned on. The admin can turn one on in Settings, Match")
            return "none", []       # a book, and only providers of comics
        series, number = series_name(own["series"]), "" if own["series_index"] is None else f"{own['series_index']:g}"
        title = own["title"]
        if series and (title.isdigit() or bare(_split(title)[0]) in ("vol", "volume", "book", "tpb", "issue", "part")):       # says little alone
            title = f"{series} {title}"
        every = []
        for provider in usable:
            words = f"{title} {own['authors'][0]}" if provider == "google" and own["authors"] else title
            found = self.providers.search(self.store, provider, words, series, number, own["isbn"])[:10]
            found.sort(key=lambda r: tuple(not n for n in _near(own, r)))
            found = [self.providers.one(self.store, provider, r["id"]) if not r["full"] and (i == 0 or any(_near(own, r)) and i < 2) else r for i, r in enumerate(found[:KEPT])]
            every += found
            some, certain = ranked(own, every, wanted)
            if certain:
                return "sure", some[:KEPT]
        return ("unsure", some[:KEPT]) if every else ("none", [])

    # What came out

    def status(self, me):
        allowed, values = rule(me)
        with self.store.db() as db:
            count = Counter(dict(db.execute(f"SELECT l.state, count(*) FROM lookups l JOIN comics c ON c.id=l.comic_id WHERE {allowed} "
                                            "AND (c.missing=0 OR l.state NOT IN ('sure', 'unsure')) GROUP BY 1", values).fetchall()))
        # That it works on titles they do not see would tell them that there are such
        running = bool(self._thread and self._thread.is_alive() and not self._stop.is_set()) and bool(count["waiting"] or not limited(me))
        return {"running": running, **{state: count[state] for state in ("waiting", "sure", "unsure", "none", "failed")},
                "problem": self._problem if running else "", "until": self._until if running else None}

    def _suggested(self, db, me, comics=None, only_sure=False, most=None):
        allowed, values = rule(me)
        rows = db.execute(f"SELECT l.*, c.title FROM lookups l JOIN comics c ON c.id=l.comic_id WHERE l.state IN ('sure'{'' if only_sure else ', ' + repr('unsure')}) AND c.missing=0 "
                          f"AND {allowed} ORDER BY l.state, c.title COLLATE NOCASE, c.id", values)
        for r in rows:
            if comics is not None and r["comic_id"] not in comics:
                continue
            if most is not None and (most := most - 1) < 0:
                return
            yield r, _now(db, r["comic_id"]), json.loads(r["results"])

    def suggestions(self, me):
        """The first ones, with what the title has now. `fields`: those that would be taken from the first result."""
        with self.store.db() as db:
            return [{"id": r["comic_id"], "title": now["title"], "sure": r["state"] == "sure", "wanted": json.loads(r["wanted"]), "fields": self._fields(r, now, results[0]), "results": results,
                     "now": {f: now[f] for f in (*TAKEN, "cover")}} for r, now, results in self._suggested(db, me, most=PAGE)]

    @staticmethod
    def _fields(row, now, result):
        return [f for f in lacking(now, json.loads(row["wanted"])) if result[f] not in (None, "", [])]

    def accept(self, me, titles=(), every_sure=False, saved=None, still=None):
        """Save these. Returns [comic id, address, (provider, id)] of the covers to fetch, or None if one is not suggested to this user.
        `saved` gets their ids. `still` gives the user again, who can have lost the right while the providers were asked."""
        with self.store.db() as db:
            asked = {t["id"]: t for t in titles}
            chosen = [(r["comic_id"], self._fields(r, now, results[0]), results[0]) if every_sure else
                      (r["comic_id"], asked[r["comic_id"]]["fields"], results[asked[r["comic_id"]]["result"]] if asked[r["comic_id"]]["result"] < len(results) else None)
                      for r, now, results in self._suggested(db, me, None if every_sure else asked, every_sure)]
        if not every_sure and len(chosen) != len(asked) or any(r is None for _, _, r in chosen):
            return None
        short = [i for i, (_, _, r) in enumerate(chosen) if not r["full"]]
        if len(short) > MOST_ASKED:
            if not every_sure:
                raise Busy(BUSY)
            later = set(short[MOST_ASKED:])
            chosen = [one for i, one in enumerate(chosen) if i not in later]
        if short:
            with self._asking.turn():
                chosen = [(c, f, r if r["full"] else self.providers.one(self.store, r["provider"], r["id"])) for c, f, r in chosen]
            me = still() if still else me
        changes = []
        for _, fields, r in chosen:
            some = {f: r[f] for f in fields if f in TAKEN}
            if "authors" in some:
                some["roles"] = r["roles"]
            if "series_index" in some and r["series"]:
                some["series"] = r["series"]
            changes.append(some)
        ids = [c for c, _, _ in chosen]
        new = set()

        def change(i, now):
            if any(not details._same(f, now[f], v) for f, v in changes[i].items()):
                new.add(i)
            return changes[i]
        if ids and not self.store.edit(me, ids, change, source=lambda i: _source(chosen[i][2]) if i in new else None):
            return None
        self._mark(ids, "done")
        if saved is not None:
            saved.extend(ids)
        return [(c, r["cover"], _source(r)) for c, fields, r in chosen if "cover" in fields and r["cover"]]

    def refuse(self, me, comics):
        with self.store.db() as db:
            there = [r["comic_id"] for r, _, _ in self._suggested(db, me, set(comics))]
        if len(there) != len(set(comics)):
            return False
        self._mark(there, "refused")
        return True

    def _mark(self, comics, state):
        with self.store.db() as db:
            db.executemany("UPDATE lookups SET state=?, results='[]' WHERE comic_id=?", [(state, c) for c in comics])
