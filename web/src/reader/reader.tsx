import { useCallback, useEffect, useRef, useState } from "preact/hooks";
import { api, pageUrl } from "../api";
import { Choose, Cover, Direction, Notice } from "../cards";
import { Keeper } from "../place";
import { leave, to } from "../route";
import { settings } from "../settings";
import { back, count, next, open, stops, type View } from "../steps";
import type { Direction as Reads, OpenComic, Spot } from "../types";
import { Stage, widthFor } from "./stage";

const AHEAD = 2;

export function Reader({ id }: { id: string }) {
  const [comic, setComic] = useState<OpenComic | null>(null);
  const [problem, setProblem] = useState("");
  const path = `comics/${encodeURIComponent(id)}`;
  const load = () => api<OpenComic>(path).then((c) => {
    if (!c.pages.length) throw new Error(c.error || "This comic has no pages");
    setComic(c);
  });
  const start = () => { setProblem(""); load().catch((e) => setProblem(e.message)); };
  useEffect(start, [id]);
  // Panels appear once the comic is processed
  const waiting = !!comic && comic.state !== "done" && comic.state !== "failed";
  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(() => { if (!document.hidden) load().catch(() => {}); }, 10_000);
    return () => clearInterval(timer);
  }, [waiting]);
  if (problem) {
    return (
      <div class="reader"><Notice title="This comic did not open">
        <p>{problem}</p><button class="button main" onClick={start}>Try again</button>
        <button class="button" onClick={() => leave("#/")}>Close</button>
      </Notice></div>
    );
  }
  return comic ? <Reading comic={comic} reload={load} /> : <div class="reader"><p class="message quiet" role="status">Opening</p></div>;
}

function Reading({ comic, reload }: { comic: OpenComic; reload: () => Promise<void> }) {
  const { pages } = comic;
  const [at, setAt] = useState<Spot>(() => open(pages, comic.place, !!comic.finished));
  const [view, setView] = useState<View>(settings.view);
  const [menu, setMenu] = useState(true);
  const [ended, setEnded] = useState(false);
  const [saved, setSaved] = useState(true);
  const [problem, setProblem] = useState("");
  const root = useRef<HTMLDivElement>(null), keeper = useRef<Keeper>(undefined);
  const rtl = comic.direction === "rtl";
  const page = pages[at.page];
  const panels = stops(page);
  // After a reload with other panels, the one that was open may be gone
  const panel = at.panel < Math.max(1, panels.length) ? at.panel : 0;
  const spot = { page: at.page, panel };

  useEffect(() => {
    const send = (path: string, method: "PUT" | "POST", body: unknown) => api(`comics/${comic.id}/${path}`, { method, body, keepalive: true });
    const k = keeper.current = new Keeper({
      place: (place) => send("place", "PUT", place),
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
    const timer = setTimeout(() => setMenu(false), 3000);
    return () => { clearTimeout(timer); document.documentElement.style.overflow = overflow; document.title = title; };
  }, []);

  // Have the next pages ready
  const ahead = useRef<HTMLImageElement[]>([]);
  useEffect(() => {
    ahead.current = pages.slice(at.page + 1, at.page + 1 + AHEAD).map((p, i) => {
      const image = new Image();
      image.src = pageUrl(comic, at.page + 1 + i, widthFor(p, view === "full"));
      return image;
    });
  }, [at.page, view, comic]);

  const move = (to: Spot) => { setAt(to); keeper.current?.moved(to); };
  const step = (forward: boolean) => {
    setMenu(false);
    if (ended) {
      if (!forward) { setEnded(false); keeper.current?.moved(spot); }
      return;
    }
    if (!forward) {
      const to = back(pages, spot, view);
      return to.page === spot.page && to.panel === spot.panel ? undefined : move(to);
    }
    const to = next(pages, spot, view);
    if (to !== "end") return move(to);
    setEnded(true);
    keeper.current?.finish();
  };
  const skip = () => {
    if (at.page + 1 < pages.length) return move({ page: at.page + 1, panel: 0 });
    setEnded(true);
    keeper.current?.finish();
  };
  const close = () => leave(to("comic", comic.id));
  const turn = async (direction: Reads) => {
    try {
      await api(`comics/${comic.id}/direction`, { method: "PUT", body: { direction } });
      await reload();
      move({ page: at.page, panel: 0 });
      setProblem("");
    } catch (e) {
      setProblem((e as Error).message);
    }
  };

  // The listeners below stay in place, and always find the newest step
  const latest = useRef({ step, rtl, close, ended });
  latest.current = { step, rtl, close, ended };
  const tap = useCallback((x: number) => {
    const { step, rtl } = latest.current;
    if (x > 0.32 && x < 0.68) return setMenu((shown) => !shown);
    step(x >= 0.68 !== rtl);
  }, []);
  const active = useCallback(() => keeper.current?.active(), []);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.altKey || e.metaKey || root.current?.closest("[inert]")) return;
      const { step, rtl, close } = latest.current;
      const target = e.target as HTMLElement;
      const forward = { ArrowRight: !rtl, ArrowLeft: rtl, " ": !e.shiftKey, PageDown: true, PageUp: false }[e.key];
      if (e.key === "Escape") return close();
      if (forward === undefined || target.matches("input") || (e.key === " " && target.matches("button, a"))) return;
      e.preventDefault();
      step(forward);
    };
    addEventListener("keydown", key);
    return () => removeEventListener("keydown", key);
  }, []);

  const steps = count(page, view);
  const whole = view === "full" || !panels.length;
  return (
    <div class={menu ? "reader" : "reader hushed"} ref={root} tabIndex={-1} aria-label={comic.title}>
      <Stage key={at.page} comic={comic} page={page} number={at.page} box={whole ? null : panels[panel]!} full={view === "full"}
        onTap={tap} onInput={active} onSkip={skip} />
      {ended && <End comic={comic} onBack={() => step(false)} onClose={close} />}
      {!saved && <p class="unsaved" role="status">Place not saved yet</p>}
      <div class="controls upper">
        <button class="button" onClick={close}>Close</button>
        <h1>{comic.title}</h1>
        {problem && <p class="problem" role="alert">{problem}</p>}
      </div>
      <div class="controls lower" style={{ direction: rtl ? "rtl" : "ltr" }}>
        <button class="button" onClick={() => { step(false); setMenu(true); }} disabled={!at.page && !panel}>Back</button>
        <button class="button" onClick={() => { step(true); setMenu(true); }}>Next</button>
        <input type="range" min={0} max={pages.length - 1} value={at.page} aria-label="Page" aria-valuetext={`Page ${at.page + 1}`}
          onInput={(e) => { setEnded(false); move({ page: Number(e.currentTarget.value), panel: 0 }); }}
          onPointerUp={() => root.current?.focus()} />
        <span class="where" dir="ltr">Page {at.page + 1} of {pages.length}{steps > 1 && `, panel ${panel + 1} of ${steps}`}</span>
        <span dir="ltr"><Choose label="View" value={view} choices={{ panels: "Panels", full: "Full page" }} onChange={setView} /></span>
        <span dir="ltr"><Direction value={comic.direction} onChange={turn} /></span>
      </div>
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
            onClick={(e) => { e.preventDefault(); location.replace(to("read", following.id)); }}>Read next</a>
        )}
        <button class="button" onClick={onBack}>Back</button>
        <button class="button" onClick={onClose}>Close</button>
        {!following && <a class="button" href="#/">Home</a>}
      </div>
    </div>
  );
}
