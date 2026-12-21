import { useCallback, useEffect, useRef, useState } from "preact/hooks";
import { api, pageUrl, Refused } from "../api";
import { Choose, Cover, Direction, Notice } from "../cards";
import { useMe } from "../me";
import { Keeper, unsaved } from "../place";
import { leave, replace, to } from "../route";
import { settings } from "../settings";
import { back, count, next, open, stops, type View } from "../steps";
import type { Direction as Reads, OpenComic, Spot } from "../types";
import { Editor } from "./editor";
import { Stage, widthFor } from "./stage";

const AHEAD = 2;

export function Reader({ id, fromStart }: { id: string; fromStart: boolean }) {
  const [anew] = useState(fromStart);
  // Loading the page again then goes on where the reader was
  useEffect(() => { if (fromStart) replace(to("read", id)); }, []);
  const [comic, setComic] = useState<OpenComic | null>(null);
  const [problem, setProblem] = useState(""), [gone, setGone] = useState(false);
  const path = `comics/${encodeURIComponent(id)}`;
  const load = () => api<OpenComic>(path).then((c) => {
    if (!c.pages.length) throw new Error(c.error || "This comic has no pages");
    setComic(c);
    return c;
  }).catch((e) => { if (e instanceof Refused && e.status === 404) setGone(true); throw e; });
  const start = () => { setProblem(""); load().catch((e) => setProblem(e.message)); };
  useEffect(start, [id]);
  // Panels appear once the comic is processed
  const waiting = !!comic && comic.state !== "done" && comic.state !== "failed";
  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(() => { if (!document.hidden) load().catch(() => {}); }, 10_000);
    return () => clearInterval(timer);
  }, [waiting]);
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
  return comic ? <Reading comic={comic} anew={anew} reload={load} onGone={() => setGone(true)} /> : <div class="reader"><p class="message quiet" role="status">Opening</p></div>;
}

function Reading({ comic, anew, reload, onGone }: { comic: OpenComic; /** From the beginning. */ anew: boolean; reload: () => Promise<OpenComic>; onGone: () => void }) {
  const { me } = useMe();
  const { pages } = comic;
  const [at, setAt] = useState<Spot>(() => {
    if (anew) return open(pages, null, false);
    const newer = unsaved(comic.id);
    return newer === "finished" ? open(pages, null, true) : open(pages, newer ?? comic.place, !newer && !!comic.finished, me.whole_page);
  });
  const [view, setView] = useState<View>(settings.view);
  const [menu, setMenu] = useState(true);
  const [ended, setEnded] = useState(false);
  const [editing, setEditing] = useState(false);
  const [saved, setSaved] = useState(true);
  const [problem, setProblem] = useState("");
  const root = useRef<HTMLDivElement>(null), closer = useRef<HTMLButtonElement>(null), keeper = useRef<Keeper>(undefined);
  const rtl = comic.direction === "rtl";
  const page = pages[at.page];
  const panels = stops(page);
  // After a reload with other panels, the one that was open may be gone
  const panel = at.panel < count(page, "panels", me.whole_page) ? at.panel : 0;
  const spot = { page: at.page, panel };

  useEffect(() => {
    const send = (path: string, method: "PUT" | "POST", body: unknown) => api(`comics/${comic.id}/${path}`, { method, body, keepalive: true })
      .catch((e) => {
        // Hidden from this user meanwhile: there is no use in trying again
        if (!(e instanceof Refused) || e.status !== 404) throw e;
        k.stop();
        onGone();
      });
    const k = keeper.current = new Keeper(comic.id, {
      place: (place, at) => send("place", "PUT", () => ({ ...place, age: Math.max(0, Date.now() - at) / 1000 })),
      finished: () => send("finished", "PUT", { finished: true }),
      reading: (seconds, count) => send("reading", "POST", { seconds, pages: count }),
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
  }, [menu]);

  // Have the next pages ready
  const ahead = useRef<HTMLImageElement[]>([]);
  useEffect(() => {
    ahead.current = pages.slice(at.page + 1, at.page + 1 + AHEAD).map((p, i) => {
      const image = new Image();
      image.src = pageUrl(comic, at.page + 1 + i, widthFor(p, view === "full"));
      return image;
    });
  }, [at.page, view, comic]);

  // Looking back at the last page does not make a finished comic unfinished
  const done = useRef(false);
  const finished = useRef(unsaved(comic.id) === "finished" || (!unsaved(comic.id) && !!comic.finished));
  const move = (to: Spot, read = true) => {
    setAt(to);
    if (!read) keeper.current?.looked(to.page);
    if (done.current && to.page === pages.length - 1) return;
    // Nor does looking for a page with the slider
    if (!read && finished.current) return;
    done.current = finished.current = false;
    keeper.current?.moved(to, read);
  };
  const end = () => { setEnded(true); done.current = finished.current = true; keeper.current?.finish(); };
  const step = (forward: boolean) => {
    if (!root.current?.querySelector(".controls :focus-visible")) setMenu(false);
    if (ended) return forward ? undefined : setEnded(false);
    if (!forward) {
      const to = back(pages, spot, view, me.whole_page);
      return to.page === spot.page && to.panel === spot.panel ? undefined : move(to);
    }
    const to = next(pages, spot, view, me.whole_page);
    if (to !== "end") return move(to);
    end();
  };
  const skip = () => {
    if (at.page + 1 < pages.length) return move({ page: at.page + 1, panel: 0 });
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
  const latest = useRef({ step, rtl, close, move, page: at.page, editing });
  latest.current = { step, rtl, close, move, page: at.page, editing };
  const tap = useCallback((x: number) => {
    const { step, rtl } = latest.current;
    if (x > 0.32 && x < 0.68) return setMenu((shown) => !shown);
    step(x >= 0.68 !== rtl);
  }, []);
  const active = useCallback(() => keeper.current?.active(), []);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.altKey || e.metaKey || root.current?.closest("[inert]") || latest.current.editing) return;
      const { step, rtl, close } = latest.current;
      const target = e.target as HTMLElement;
      const forward = { ArrowRight: !rtl, ArrowLeft: rtl, " ": !e.shiftKey, PageDown: true, PageUp: false }[e.key];
      if (e.key === "Escape") return close();
      if (e.key === "m") { clearTimeout(timer.current); return setMenu((shown) => !shown); }
      if (forward === undefined || target.matches("input") || (e.key === " " && target.matches("button, a"))) return;
      e.preventDefault();
      step(forward);
    };
    addEventListener("keydown", key);
    return () => removeEventListener("keydown", key);
  }, []);

  const whole = view === "full" || panel >= panels.length;      // also the step after the last panel
  const part = view === "full" || !panels.length ? "" : whole ? ", whole page" : panels.length > 1 ? `, panel ${panel + 1} of ${panels.length}` : "";
  const position = `Page ${at.page + 1} of ${pages.length}${part}`;
  return (
    <div class={menu ? "reader" : "reader hushed"} ref={root} tabIndex={-1} role="region" aria-label={comic.title}>
      <div inert={editing}>
      {!menu && <button class="button reveal" onClick={() => { toControls.current = true; setMenu(true); }}>Show controls</button>}
      <p class="unseen" role="status">{position}</p>
      <Stage key={at.page} comic={comic} page={page} number={at.page} box={whole ? null : panels[panel]!} full={view === "full"}
        onTap={tap} onInput={active} onSkip={skip} onBack={() => step(false)} onClose={close} />
      {ended && <End comic={comic} onBack={() => step(false)} onClose={close} />}
      {!saved && <p class="unsaved" role="status">Place not saved yet</p>}
      <div class="controls upper" onFocusIn={used} onPointerDown={used} onClick={clicked}>
        <button class="button" ref={closer} onClick={close}>Close</button>
        <h1>{comic.title}</h1>
        <span class="here" aria-hidden="true">{position}</span>
        {problem && <p class="problem" role="alert">{problem}</p>}
      </div>
      <div class="controls lower" onFocusIn={used} onPointerDown={used} onClick={clicked} style={{ direction: rtl ? "rtl" : "ltr" }}>
        <button class="button" onClick={() => { step(false); setMenu(true); }} disabled={!at.page && !panel}>Back</button>
        <button class="button" onClick={() => { step(true); setMenu(true); }}>Next</button>
        <input type="range" min={0} max={pages.length - 1} value={at.page} aria-label="Page" aria-valuetext={`Page ${at.page + 1}`}
          onInput={(e) => { setEnded(false); move({ page: Number(e.currentTarget.value), panel: 0 }, false); }}
          onPointerUp={() => root.current?.focus()} />
        <span class="where" dir="ltr">{position}</span>
        <span dir="ltr"><Choose label="View" value={view} choices={{ panels: "Panels", full: "Full page" }} onChange={setView} /></span>
        {me.fix && <span dir="ltr"><Direction value={comic.direction} onChange={turn} /></span>}
        {me.fix && comic.state === "done" && !ended && !!page?.width && !!page.height && <button class="button" dir="ltr" onClick={() => setEditing(true)}>Fix panels</button>}
      </div>
      </div>
      {editing && <Editor comic={comic} number={at.page} onDone={async (changed) => {
        if (changed) {
          const last = view === "panels" && !!panels.length && panel === panels.length;
          const now = await reload();
          // From the whole page back to the whole page, which comes after more or fewer panels now
          if (last) setAt({ page: at.page, panel: stops(now.pages[at.page]).length });
        }
        setEditing(false);
        setTimeout(() => root.current?.focus());
      }} />}
    </div>
  );
}

function End({ comic, onBack, onClose }: { comic: OpenComic; onBack: () => void; onClose: () => void }) {
  const [following, setFollowing] = useState<OpenComic | null>(null);
  const button = useRef<HTMLAnchorElement>(null);
  useEffect(() => {
    if (comic.next) api<OpenComic>(`comics/${comic.next}`).then(setFollowing, () => {});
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
