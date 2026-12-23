import { useCallback, useEffect, useMemo, useRef, useState } from "preact/hooks";
import { api, isAnswering, pageUrl, Refused, unreachable } from "../api";
import { Choose, Cover, Direction, Notice } from "../cards";
import { forget, isAway, isKept, mark, openComic, putPlace, putReading } from "../kept";
import { useMe } from "../me";
import { forgetEarly, Keeper, noteEarly, unsaved } from "../place";
import { leave, replace, to } from "../route";
import { Dots } from "../picking";
import { type Opening, rememberShifted, settings } from "../settings";
import { nearEnd, shift, spreadOf, spreads } from "../spreads";
import { back, count, next, open, type Size, stops, type View } from "../steps";
import { sorted } from "../queue";
import { NoteForm } from "../screens/bookmarks";
import type { Direction as Reads, OpenComic, Spot } from "../types";
import { Editor } from "./editor";
import { Stage } from "./stage";
import { widthFor } from "./width";

const AHEAD = 2;
const waiting = (c: OpenComic) => c.state !== "done" && c.state !== "failed";

export function Reader({ id, fromStart, mark }: { id: string; fromStart: boolean; /** A bookmark to open. */ mark: Spot | null }) {
  const [anew] = useState(fromStart), [marked] = useState(mark);
  // Loading the page again then goes on where the reader was
  useEffect(() => { if (fromStart || mark) replace(to("read", id)); }, []);
  const [comic, setComic] = useState<OpenComic | null>(null);
  const [problem, setProblem] = useState(""), [gone, setGone] = useState(false);
  const load = () => openComic(id).then((c) => {
    if (!c.pages.length) throw new Error(c.error || "This comic has no pages");
    setComic(c);
    return c;
  }).catch((e) => { if (e instanceof Refused && e.status === 404) setGone(true); throw e; });
  const start = () => { setProblem(""); load().catch((e) => setProblem(e.message)); };
  useEffect(start, [id]);
  // Panels appear once the comic is processed
  const going = !!comic && waiting(comic);
  useEffect(() => {
    if (!going) return;
    const timer = setInterval(() => { if (!document.hidden) load().catch(() => {}); }, 10_000);
    return () => clearInterval(timer);
  }, [going]);
  if (gone) {
    return (
      <div class="reader"><Notice title="This comic is no longer available">
        <a class="button main" href="#/" onClick={(e) => { e.preventDefault(); replace("#/"); }}>Home</a>
      </Notice></div>
    );
  }
  if (problem) {
    return (
      <div class="reader"><Notice title="This comic did not open">
        <p>{problem}</p><button class="button main" onClick={start}>Try again</button>
        <button class="button" onClick={() => leave("#/")}>Close</button>
      </Notice></div>
    );
  }
  return comic ? <Reading comic={comic} anew={anew} marked={marked} reload={load} onGone={() => setGone(true)} /> : <div class="reader"><p class="message quiet" role="status">Opening</p></div>;
}

function Reading({ comic, anew, marked, reload, onGone }: { comic: OpenComic; /** From the beginning. */ anew: boolean; /** Open there. The place is saved from the next step on. */ marked: Spot | null; reload: () => Promise<OpenComic>; onGone: () => void }) {
  const { me } = useMe();
  const { pages } = comic;
  const [at, setAt] = useState<Spot>(() => {
    if (anew) return open(pages, null, false);
    if (marked) return open(pages, marked, false, me.whole_page);
    const newer = unsaved(comic.id);
    return newer === "finished" ? open(pages, null, true) : open(pages, newer ?? comic.place, !newer && !!comic.finished, me.whole_page);
  });
  const [chosen, setChosen] = useState<Opening>(settings.view), [broad, setBroad] = useState(innerWidth > innerHeight);
  // Two pages need a screen that is wider than high. On another one, one is shown
  const two = chosen === "two" && broad, view: View = chosen === "panels" ? "panels" : "full";
  const [seen, setSeen] = useState<Record<number, Size>>({}), [shifted, setShifted] = useState(settings.shifted[comic.id] ?? []);
  const sizes = useMemo(() => pages.map((p, i) => (p.width && p.height ? { w: p.width, h: p.height } : seen[i])), [pages, seen]);
  const pairs = useMemo(() => (two ? spreads(sizes, shifted) : null), [two, sizes, shifted]);
  /** The pages shown together with this one. */
  const around = (page: number) => pairs?.[spreadOf(pairs, page)] ?? [page];
  const noteSize = useCallback((number: number, size: Size) => setSeen((all) => (all[number] ? all : { ...all, [number]: size })), []);
  const [menu, setMenu] = useState(true);
  const [more, setMore] = useState(false), opener = useRef<HTMLButtonElement>(null);
  const [ended, setEnded] = useState(false);
  const [editing, setEditing] = useState<number | null>(null);
  const [marks, setMarks] = useState(comic.bookmarks), [writingAt, setWritingAt] = useState("");
  const [saved, setSaved] = useState(true);
  const [problem, setProblem] = useState("");
  const root = useRef<HTMLDivElement>(null), closer = useRef<HTMLButtonElement>(null), keeper = useRef<Keeper>(undefined);
  const rtl = comic.direction === "rtl";
  const page = pages[at.page];
  const panels = stops(page);
  const none = !pages.some((p) => stops(p).length);
  // After a reload with other panels, the one that was open may be gone
  const panel = at.panel < count(page, "panels", me.whole_page) ? at.panel : 0;
  const shown = around(at.page), first = shown[0]!, last = shown.at(-1)!;
  const spot = first === at.page ? { page: at.page, panel } : { page: first, panel: 0 };
  // A bookmark is where it opens, also after the file or its panels changed
  const mine = marks.find((m) => { const o = open(pages, m, false, me.whole_page); return shown.includes(o.page) && (o.panel === panel || view === "full"); });
  // Only while this spot is shown
  const here = `${at.page}/${panel}`, writing = writingAt === here, setWriting = (on: boolean) => setWritingAt(on ? here : "");
  const setMark = async (on: Spot, note: string | null) => {
    const before = marks, old = before.find((m) => m.page === on.page && m.panel === on.panel);
    const rest = before.filter((m) => m !== old);
    setMarks(note === null ? rest : sorted([...rest, { page: on.page, panel: on.panel, note, created: old?.created ?? Date.now() / 1000 }]));
    try {
      await mark(comic.id, on.page, on.panel, note);
      setProblem("");
    } catch (e) {
      setMarks(before);
      setWriting(false);
      setProblem(`The bookmark was not saved: ${(e as Error).message}`);
      setMenu(true);
    }
  };
  const bookmark = () => {
    if (ended) return;
    clearTimeout(timer.current);
    setMenu(true);
    setWriting(!mine);
    if (mine) root.current?.focus();
    void setMark(mine ?? spot, mine ? null : "");
  };

  useEffect(() => {
    const send = (path: string, method: "PUT" | "POST", body: unknown) => api(`comics/${comic.id}/${path}`, { method, body, keepalive: true })
      .catch((e) => {
        // Hidden from this user meanwhile: there is no use in trying again
        if (!(e instanceof Refused) || e.status !== 404) throw e;
        k.stop();
        reached.current = null;
        if (isKept(comic.id)) void forget(comic.id);
        onGone();
      });
    const k = keeper.current = new Keeper(comic.id, {
      // Of a kept comic, both are safe on this device first
      place: async (place, at) => isKept(comic.id) ? putPlace(comic.id, place, at) : send("place", "PUT", () => ({ ...place, age: Math.max(0, Date.now() - at) / 1000 })),
      finished: async (at) => isKept(comic.id) ? putPlace(comic.id, "finished", at) : send("finished", "PUT", () => ({ finished: true, age: Math.max(0, Date.now() - at) / 1000 })),
      // The page may be closing, and would not hear that the server is away
      reading: async (seconds, count, id, again) => isKept(comic.id) && isAway() ? putReading(comic.id, seconds, count, again ? id : undefined) : send("reading", "POST", { seconds, pages: count, id })
        .catch((e) => { if (!isKept(comic.id) || !unreachable(e)) throw e; putReading(comic.id, seconds, count, id); }),
    }, setSaved);
    const seen = () => (document.hidden ? k.hidden() : k.shown());
    const gone = () => k.hidden();
    document.addEventListener("visibilitychange", seen);
    addEventListener("pagehide", gone);
    addEventListener("pageshow", seen);
    return () => {
      document.removeEventListener("visibilitychange", seen);
      removeEventListener("pagehide", gone);
      removeEventListener("pageshow", seen);
      const { near_end, count, last } = latest.current, was = reached.current;
      // Not without a connection, as there it could not be taken back
      if (was && near_end && !finished.current && !isAway() && isAnswering() && nearEnd(last, count)) {
        k.finish();
        noteEarly(comic.id, was, count - 1 - last);
      }
      k.close();
    };
  }, [comic.id]);

  useEffect(() => {
    const overflow = document.documentElement.style.overflow;
    document.documentElement.style.overflow = "hidden";
    const title = document.title;
    document.title = comic.title;
    root.current?.focus();
    timer.current = setTimeout(() => setMenu(false), 3000);
    return () => { clearTimeout(timer.current); document.documentElement.style.overflow = overflow; document.title = title; };
  }, []);

  // The controls stay once they are used, and give the focus back when they go
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined), toControls = useRef(false);
  const used = () => clearTimeout(timer.current);
  // A mouse click leaves no focus behind, so the next arrow key hides the controls again; a key press has detail 0
  const clicked = (e: MouseEvent) => { if (e.detail) root.current?.focus(); };
  useEffect(() => {
    if (menu && toControls.current) closer.current?.focus();
    if (!menu && (!document.activeElement || document.activeElement === document.body
      || document.activeElement.closest(".controls"))) root.current?.focus();
    toControls.current = false;
    if (!menu) setMore(false);
  }, [menu]);

  // Have the next pages ready
  const ahead = useRef<HTMLImageElement[]>([]);
  useEffect(() => {
    ahead.current = pages.slice(last + 1, last + 1 + AHEAD * (two ? 2 : 1)).map((p, i) => {
      const image = new Image(), number = last + 1 + i;
      if (!p.width) image.onload = () => noteSize(number, { w: image.naturalWidth, h: image.naturalHeight });
      image.src = pageUrl(comic, number, widthFor(p, view === "full", around(number).length > 1));
      return image;
    });
  }, [last, view, two, comic]);
  useEffect(() => {
    const resize = () => setBroad(innerWidth > innerHeight);
    addEventListener("resize", resize);
    return () => removeEventListener("resize", resize);
  }, []);

  // Looking back at the last page does not make a finished comic unfinished
  const done = useRef(false);
  const finished = useRef(unsaved(comic.id) === "finished" || (!unsaved(comic.id) && !!comic.finished));
  /** The last place that was read, not only looked at with the slider. */
  const reached = useRef<Spot | null>(null);
  const move = (to: Spot, read = true) => {
    const together = around(to.page), place = { page: together[0]!, panel: to.panel }, end = together.at(-1)!;
    setAt(to);
    reached.current = read ? place : null;
    if (read) forgetEarly(comic.id);
    if (!read) keeper.current?.looked(place.page, together.length);
    if (done.current && end === pages.length - 1) return;
    // Nor does looking for a page with the slider
    if (!read && finished.current) return;
    done.current = finished.current = false;
    keeper.current?.moved(place, read, together.length);
  };
  const end = () => { setEnded(true); forgetEarly(comic.id); done.current = finished.current = true; keeper.current?.finish(); };
  const step = (forward: boolean) => {
    if (!root.current?.querySelector(".controls :focus-visible")) setMenu(false);
    if (ended) return forward ? undefined : setEnded(false);
    if (pairs) {
      const to = pairs[spreadOf(pairs, at.page) + (forward ? 1 : -1)];
      return to ? move({ page: to[0]!, panel: 0 }) : forward ? end() : undefined;
    }
    if (!forward) {
      const to = back(pages, spot, view, me.whole_page);
      return to.page === spot.page && to.panel === spot.panel ? undefined : move(to);
    }
    const to = next(pages, spot, view, me.whole_page);
    if (to !== "end") return move(to);
    end();
  };
  const skip = () => {
    if (last + 1 < pages.length) return move({ page: last + 1, panel: 0 });
    end();
  };
  const close = () => leave(to("comic", comic.id));
  const turn = async (direction: Reads) => {
    try {
      await api(`comics/${comic.id}/direction`, { method: "PUT", body: { direction } });
      await reload();
      setEnded(false);
      latest.current.move({ page: latest.current.page, panel: 0 }, false);   // the reader may have gone on meanwhile
      setProblem("");
    } catch (e) {
      setProblem((e as Error).message);
    }
  };

  // The listeners below stay in place, and always find the newest step
  const further = me.fix || two;
  const closeMore = more && further && (() => { setMore(false); opener.current?.focus(); });
  const latest = useRef({ step, rtl, close, move, bookmark, page: at.page, editing, closeMore, near_end: me.near_end, count: pages.length, last });
  latest.current = { step, rtl, close, move, bookmark, page: at.page, editing, closeMore, near_end: me.near_end, count: pages.length, last };
  const tap = useCallback((x: number) => {
    const { step, rtl } = latest.current;
    if (x > 0.32 && x < 0.68) return setMenu((shown) => !shown);
    step(x >= 0.68 !== rtl);
  }, []);
  const active = useCallback(() => keeper.current?.active(), []);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.altKey || e.metaKey || root.current?.closest("[inert]") || latest.current.editing !== null) return;
      const { step, rtl, close, closeMore } = latest.current;
      const target = e.target as HTMLElement;
      const forward = { ArrowRight: !rtl, ArrowLeft: rtl, " ": !e.shiftKey, PageDown: true, PageUp: false }[e.key];
      if (e.key === "Escape") return closeMore ? closeMore() : close();
      if (e.key === "m") { clearTimeout(timer.current); return setMenu((shown) => !shown); }
      if (e.key === "b" && !e.repeat) {
        e.preventDefault();      // or it is typed in the note, which opens with this
        return latest.current.bookmark();
      }
      if (forward === undefined || target.matches("input") || (e.key === " " && target.matches("button, a"))) return;
      e.preventDefault();
      step(forward);
    };
    addEventListener("keydown", key);
    return () => removeEventListener("keydown", key);
  }, []);

  const whole = view === "full" || panel >= panels.length;      // also the step after the last panel
  const part = view === "full" || !panels.length ? "" : whole ? ", whole page" : panels.length > 1 ? `, panel ${panel + 1} of ${panels.length}` : "";
  const position = shown.length > 1 ? `Pages ${first + 1}–${last + 1} of ${pages.length}` : `Page ${at.page + 1} of ${pages.length}${part}`;
  const sheets = (rtl ? [...shown].reverse() : shown).map((number) => ({ page: pages[number], number }));
  const choices = { ...(!none && { panels: "Panels" }), full: "Full page", ...(broad && { two: "Two pages" }) } as Record<Opening, string>;
  const fixing = me.fix && comic.state === "done" && !ended ? shown.filter((n) => pages[n]?.width && pages[n]?.height) : [];
  return (
    <div class={menu ? "reader" : "reader hushed"} ref={root} tabIndex={-1} role="region" aria-label={comic.title}>
      <div inert={editing !== null}>
      {!menu && <button class="button reveal" onClick={() => { toControls.current = true; setMenu(true); }}>Show controls</button>}
      <p class="unseen" role="status">{position}</p>
      <Stage key={sheets.map((s) => s.number).join()} comic={comic} sheets={sheets} onSize={noteSize} box={whole ? null : panels[panel]!} full={view === "full"}
        onTap={tap} onInput={active} onSkip={skip} onBack={() => step(false)} onClose={close} />
      {ended && <End comic={comic} onBack={() => step(false)} onClose={close} />}
      {mine && !ended && <span class="ribbon" aria-hidden="true" />}
      {mine && !ended && menu && (
        <div class="note" onFocusIn={used} onPointerDown={used}>
          {writing ? <NoteForm note={mine.note} onSave={(note) => { setWriting(false); void setMark(mine, note); root.current?.focus(); }} onCancel={() => { setWriting(false); root.current?.focus(); }} />
            : <><p>{mine.note || "Bookmarked"}</p><button class="button" onClick={() => setWriting(true)}>{mine.note ? "Change note" : "Add note"}</button></>}
        </div>
      )}
      {!saved && <p class="unsaved" role="status">Place not saved yet</p>}
      <div class="controls upper" onFocusIn={used} onPointerDown={used} onClick={clicked}>
        <button class="button" ref={closer} onClick={close}>Close</button>
        <h1>{comic.title}</h1>
        <span class="here" aria-hidden="true">{position}</span>
        {problem && <p class="problem" role="alert">{problem}</p>}
      </div>
      <div class="controls lower" onFocusIn={used} onPointerDown={used} onClick={clicked} style={{ direction: rtl ? "rtl" : "ltr" }}>
        <button class="button" onClick={() => { step(false); setMenu(true); }} disabled={!first && (two || !panel)}>Back</button>
        <button class="button" onClick={() => { step(true); setMenu(true); }}>Next</button>
        <span class="slide"><input type="range" min={0} max={pages.length - 1} value={at.page} aria-label="Page" aria-valuetext={`Page ${at.page + 1}`}
          onInput={(e) => { setEnded(false); move({ page: Number(e.currentTarget.value), panel: 0 }, false); }}
          onPointerUp={() => root.current?.focus()} />
          {[...new Set(marks.map((m) => Math.min(m.page, pages.length - 1)))].map((p) => <i key={p} style={{ "--at": pages.length > 1 ? p / (pages.length - 1) : 0 }} />)}
        </span>
        <span class="where" dir="ltr">{position}</span>
        {none && <small class="no-panels" dir="ltr">{waiting(comic) ? "Panels not found yet" : "No panels found"}</small>}
        {(!none || broad) && <span dir="ltr"><Choose label="View" value={two ? "two" : none ? "full" : view} choices={choices} onChange={setChosen} /></span>}
        {!ended && (
          // The note has the focus next, not the page
          <button class="button to-mark" dir="ltr" aria-pressed={!!mine} onClick={(e) => { e.stopPropagation(); bookmark(); }}>
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 3h12v18l-6-5-6 5z" /></svg><span>Bookmark</span>
          </button>
        )}
        {further && (
          <span class="further" dir="ltr">
            <button class="button icon" ref={opener} aria-label="More" title="More" aria-expanded={more} onClick={() => setMore(!more)}><Dots /></button>
            {more && (
              <span class={rtl ? "further-menu left" : "further-menu"} role="group" aria-label="More">
                {two && <button class="button" onClick={() => {
                  const starts = shift(sizes, shifted, first);
                  setShifted(starts);
                  rememberShifted(comic.id, starts);
                }}>Shift pages by one</button>}
                {me.fix && <Direction value={comic.direction} onChange={turn} />}
                {fixing.map((n) => (
                  <button key={n} class="button" onClick={() => { setMore(false); setEditing(n); }}>{shown.length > 1 ? `Fix panels on page ${n + 1}` : "Fix panels"}</button>
                ))}
              </span>
            )}
          </span>
        )}
      </div>
      </div>
      {editing !== null && <Editor comic={comic} number={editing} onDone={async (changed) => {
        if (changed) {
          const last = view === "panels" && !!panels.length && panel === panels.length;
          const now = await reload();
          // From the whole page back to the whole page, which comes after more or fewer panels now
          if (last) setAt({ page: at.page, panel: stops(now.pages[at.page]).length });
        }
        setEditing(null);
        setTimeout(() => root.current?.focus());
      }} />}
    </div>
  );
}

function End({ comic, onBack, onClose }: { comic: OpenComic; onBack: () => void; onClose: () => void }) {
  const [following, setFollowing] = useState<OpenComic | null>(null);
  const button = useRef<HTMLAnchorElement>(null);
  useEffect(() => {
    if (comic.next) openComic(comic.next).then(setFollowing, () => {});
  }, [comic.next]);
  useEffect(() => button.current?.focus(), [following]);
  return (
    <div class="message" role="dialog" aria-label="Finished">
      <p>You finished {comic.title}</p>
      {following && <Cover comic={following} />}
      {following && <h2>Next: {following.title}</h2>}
      <div class="actions">
        {/* Replaces this comic in the history, so that Close still leaves the reader */}
        {following && (
          <a ref={button} class="button main" href={to("read", following.id)}
            onClick={(e) => { e.preventDefault(); replace(to("read", following.id)); }}>Read next</a>
        )}
        <button class="button" onClick={onBack}>Back</button>
        <button class="button" onClick={onClose}>Close</button>
        {!following && <a class="button" href="#/">Home</a>}
      </div>
    </div>
  );
}
