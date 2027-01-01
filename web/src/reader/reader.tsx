import { t } from "../i18n";
import { heard } from "../heard";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "preact/hooks";
import { type Hold, STEP } from "../across";
import { stale } from "../again";
import { FASTEST, SLOWEST, stay } from "../auto";
import { api, isAnswering, pageUrl, Refused, settled } from "../api";
import { Choose, Direction, Notice } from "../cards";
import { isAway, mark, openComic } from "../kept";
import { useMe } from "../me";
import { inside } from "../margins";
import { carry, forgetEarly, type Keeper, noteEarly, unsaved, wasCarried } from "../place";
import { leave, replace, to } from "../route";
import { Dots } from "../picking";
import { isStrips } from "../scrolling";
import { type Opening, openStrips, remember, rememberShifted, settings } from "../settings";
import { nearEnd, shift, spreadOf, spreads } from "../spreads";
import { again, guided, hasColumns } from "../down";
import { back, count, next, open, type Size, stops, type View } from "../steps";
import { sorted } from "../queue";
import { NoteForm } from "../screens/bookmarks";
import type { Box, Direction as Reads, OpenComic, Page, Spot } from "../types";
import { BookReading } from "./book";
import { Comforts, Dimmer, Fill, Keys, Slide, StartOver, Turn, useDim, useFull, useFullUntilLeft } from "./comforts";
import { Editor } from "./editor";
import { End } from "./end";
import { useKeeper } from "./keeping";
import { Roll, type Rolling } from "./roll";
import { type Ready, Stage, type Staged } from "./stage";
import { screenSize, sharpFor, wideOf, widthFor } from "./width";

const AHEAD = 2;
/** Two taps in this time are one double tap. */
const TWICE = 280;
/** In Columns a zoom by hand lasts until the next step. */
const FRESH: Hold = { scale: 1, x: 0.5 };
const waiting = (c: OpenComic) => c.state !== "done" && c.state !== "failed";

export function Reader({ id, fromStart, mark }: { id: string; fromStart: boolean; /** A bookmark to open. */ mark: Spot | null }) {
  const [anew] = useState(fromStart), [marked] = useState(mark), [unsaving] = useState(wasCarried);
  // Loading the page again then goes on where the reader was
  useEffect(() => { if (fromStart || mark) replace(to("read", id)); }, []);
  useFullUntilLeft();
  const [comic, setComic] = useState<OpenComic | null>(null);
  const [problem, setProblem] = useState(""), [gone, setGone] = useState(false);
  // What was read just before may be on its way to the server still
  const load = () => settled().then(() => openComic(id)).then((c) => {
    if (!c.pages.length) throw new Error(c.error ? heard(c.error) : t("This comic has no pages"));
    setComic(c);
    return c;
  }).catch((e) => { if (e instanceof Refused && [404, 410].includes(e.status)) setGone(true); throw e; });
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
      <div class="reader"><Notice title={t("This comic is no longer available")}>
        <a class="button main" href="#/" onClick={(e) => { e.preventDefault(); replace("#/"); }}>{t("Home")}</a>
      </Notice></div>
    );
  }
  if (problem) {
    return (
      <div class="reader"><Notice title={t("This comic did not open")}>
        <p>{problem}</p><button class="button main" onClick={start}>{t("Try again")}</button>
        <button class="button" onClick={() => leave("#/")}>{t("Close")}</button>
      </Notice></div>
    );
  }
  const rate = (stars: number | null) => setComic((c) => c && { ...c, stars });
  if (comic?.kind === "book") return <BookReading comic={comic} unsaving={unsaving} anew={anew} marked={marked} onRate={rate} onGone={() => setGone(true)} />;
  return comic ? <Reading comic={comic} unsaving={unsaving} anew={anew} marked={marked} reload={load} onRate={rate} onGone={() => setGone(true)} /> : <div class="reader"><p class="message quiet" role="status">{t("Opening")}</p></div>;
}

function Reading({ comic, unsaving, anew, marked, reload, onRate, onGone }: { /** Nothing is saved, as in the one before. */ unsaving: boolean; onRate: (stars: number | null) => void; comic: OpenComic; /** From the beginning. */ anew: boolean; /** Open there. The place is saved from the next step on. */ marked: Spot | null; reload: () => Promise<OpenComic>; onGone: () => void }) {
  const { me } = useMe();
  const [at, setAt] = useState<Spot>(() => {
    const { pages } = comic;
    if (anew) return open(pages, null, false);
    if (marked) return open(pages, marked, false, me.whole_page);
    const newer = unsaved(comic.id);
    return newer === "finished" ? open(pages, null, true) : open(pages, newer ?? comic.place, !newer && !!comic.finished, me.whole_page);
  });
  const { magazine = false } = comic, found = hasColumns(comic);
  const [strips] = useState(() => !magazine && isStrips(comic.pages.map((p) => (p.width && p.height ? { w: p.width, h: p.height } : undefined))));
  const [chosen, setChosen] = useState<Opening>(() => (magazine ? (comic.opens && comic.opens !== "panels" ? comic.opens : found && settings.columns && settings.magazines === "width" ? "columns" : settings.magazines)
    : comic.opens && comic.opens !== "width" && comic.opens !== "columns" && (!strips || comic.opens === "panels" || comic.opens === "scroll") ? comic.opens : strips ? openStrips() : settings.view)), [opens, setOpens] = useState(comic.opens), [broad, setBroad] = useState(innerWidth > innerHeight);
  // Two pages need a screen that is wider than high. On another one, one is shown
  const scroll = chosen === "scroll", two = chosen === "two" && broad, columns = chosen === "columns" && found, view: View = chosen === "panels" || columns ? "panels" : "full";
  const [screen, setScreen] = useState(screenSize), pages = useMemo(() => (columns ? guided(comic.pages, screen) : comic.pages), [columns, comic, screen]);
  /** Whether this page is shown in page width: all of them in that view, and those without steps in Columns. */
  const widely = (page: Page | undefined) => chosen === "width" || (chosen === "columns" && !stops(page).length), wide = widely(pages[at.page]);
  const lines = columns && pages[at.page]?.flow === "columns" && !wide;
  const extra = me.whole_page && !columns;       // the whole page after its last panel
  const [seen, setSeen] = useState<Record<number, Size>>({}), [shifted, setShifted] = useState(settings.shifted[comic.id] ?? []);
  const sizes = useMemo(() => pages.map((p, i) => (p.width && p.height ? { w: p.width, h: p.height } : seen[i])), [pages, seen]);
  const pairs = useMemo(() => (two ? spreads(sizes, shifted) : null), [two, sizes, shifted]);
  /** The pages shown together with this one. */
  const around = (page: number) => pairs?.[spreadOf(pairs, page)] ?? [page];
  const noteSize = useCallback((number: number, size: Size) => setSeen((all) => (all[number] ? all : { ...all, [number]: size })), []);
  const [silent, setSilent] = useState(unsaving), [dim, setDim] = useDim(), [dark, setDark] = useState(settings.around), [speed, setSpeed] = useState(settings.speed);
  const [full, fill] = useFull();
  const [asking, setAsking] = useState(() => settings.ask && !anew && !marked && !unsaved(comic.id) && stale(comic)), [keys, setKeys] = useState(false);
  const [trim, setTrim] = useState(settings.trim), [cuts, setCuts] = useState<Record<number, Box | null>>({});
  const noteCut = useCallback((number: number, cut: Box | null) => setCuts((all) => ({ ...all, [number]: cut })), []);
  const roll = useRef<Rolling>(null), staged = useRef<Staged>(null);
  /** In Page width: the zoom by hand, which stays, whether the page was gone back to, and how often a step stayed on it. */
  const hold = useRef<Hold>({ scale: 1, x: 0.5 }), fromEnd = useRef(false), [steps, setSteps] = useState(0);
  const waited = useRef<ReturnType<typeof setTimeout>>(undefined);
  /** A tap that waited for a second one is forgotten once something else happens. */
  const settle = () => { clearTimeout(waited.current); waited.current = undefined; };
  /** Came here from Scroll, and may go back with a double tap. */
  const scrolling = useRef(false);
  const change = (next: Opening) => { settle(); went.current = null; scrolling.current = scroll && next !== "scroll"; setChosen(next); setWritingAt(""); };
  const [menu, setMenu] = useState(true);
  const [more, setMore] = useState(false), opener = useRef<HTMLButtonElement>(null);
  const [ended, setEnded] = useState(false);
  /** Auto-read goes on. It never does while the controls show. */
  const [playing, setPlaying] = useState(false), [ready, setReady] = useState<Ready>("loading"), stopped = useRef(false);
  const [editing, setEditing] = useState<number | null>(null);
  const [marks, setMarks] = useState(comic.bookmarks), [writingAt, setWritingAt] = useState("");
  const [saved, setSaved] = useState(true);
  const [problem, setProblem] = useState("");
  const root = useRef<HTMLDivElement>(null), closer = useRef<HTMLButtonElement>(null), keeper = useRef<Keeper>(undefined);
  const rtl = comic.direction === "rtl";
  const page = pages[at.page];
  const panels = stops(page);
  const none = !pages.some((p) => stops(p).length);
  /** What View says. */
  const viewed: Opening = scroll ? "scroll" : two ? "two" : columns ? "columns" : wide ? "width" : none ? "full" : view;
  const trims = trim && viewed !== "panels", cutOf = (number: number) => (trims && !(columns && stops(pages[number]).length) ? cuts[number] : null);
  const left = useMemo(() => (trims ? sizes.map((s, i) => { const cut = cuts[i]; return s && cut ? { w: s.w * cut.w, h: s.h * cut.h } : s; }) : sizes), [trims, sizes, cuts]);
  const leftPages = useMemo(() => (trims ? pages.map((p, i) => (cuts[i] && p.panels ? { ...p, panels: p.panels.map((b) => inside(b, cuts[i])) } : p)) : pages), [trims, pages, cuts]);
  // After a reload with other panels, the one that was open may be gone
  const panel = at.panel < count(page, "panels", extra) ? at.panel : 0;
  const shown = around(at.page), first = shown[0]!, last = shown.at(-1)!;
  const spot = first === at.page ? { page: at.page, panel } : { page: first, panel: 0 }, kept = (on: Spot) => (columns ? { ...on, panel: 0 } : on);       // the steps of Columns depend on the screen
  // A bookmark is where it opens, also after the file or its panels changed
  const mine = marks.find((m) => { const o = open(pages, m, false, extra); return shown.includes(o.page) && (o.panel === panel || view === "full" || columns); });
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
      setProblem(t("The bookmark was not saved: {{why}}", { why: (e as Error).message }));
      setMenu(true);
    }
  };
  const bookmark = () => {
    if (ended) return;
    clearTimeout(timer.current);
    setMenu(true);
    setWriting(!mine);
    if (mine) root.current?.focus();
    void setMark(mine ?? kept(spot), mine ? null : "");
  };

  useKeeper(keeper, comic.id, {
    onSaved: setSaved, onGone: () => { reached.current = null; onGone(); },
    onClose: (k) => {
      const { near_end, count, last, silent } = latest.current, was = reached.current;
      // Not without a connection, as there it could not be taken back
      if (was && near_end && !silent && !finished.current && !isAway() && isAnswering() && nearEnd(last, count)) {
        k.finish();
        noteEarly(comic.id, was, count - 1 - last);
      }
    },
  });
  useLayoutEffect(() => keeper.current?.silent(silent), [silent]);       // before the first key too

  useLayoutEffect(() => {
    const overflow = document.documentElement.style.overflow;
    document.documentElement.style.overflow = "hidden";
    const title = document.title;
    document.title = comic.title;
    if (!asking) root.current?.focus();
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
    if (scroll) return;      // which has its own
    ahead.current = pages.slice(last + 1, last + 1 + AHEAD * (two ? 2 : 1)).map((p, i) => {
      const image = new Image(), number = last + 1 + i;
      if (!p.width) image.onload = () => noteSize(number, { w: image.naturalWidth, h: image.naturalHeight });
      image.src = pageUrl(comic, number, widely(p) ? sharpFor(p, wideOf(hold.current.scale)) : widthFor(p, view === "full", around(number).length > 1));
      return image;
    });
  }, [last, view, two, wide, scroll, comic, pages]);
  /** What the reader went to in Columns, which stays on the screen however often that changes. */
  const went = useRef<Box | null>(null);
  useEffect(() => {
    const resize = () => {
      const now = screenSize(), { comic, page, pages, panel, columns } = latest.current, was = stops(pages[page])[panel];
      setBroad(innerWidth > innerHeight);
      setScreen(now);
      // The same lines stay on the screen
      if (columns && was && pages[page]!.flow === "columns") setAt({ page, panel: again(stops(guided([comic.pages[page]!], now)[0]), went.current ??= was) });
    };
    addEventListener("resize", resize);
    return () => removeEventListener("resize", resize);
  }, []);

  // Looking back at the last page does not make a finished comic unfinished
  const done = useRef(false);
  const finished = useRef(unsaved(comic.id) === "finished" || (!unsaved(comic.id) && !!comic.finished));
  /** The last place that was read, not only looked at with the slider. None of what was read without saving. */
  const reached = useRef<Spot | null>(null);
  const move = (to: Spot, read = true, /** How many pages went by on the way. */ passed = 0) => {
    const together = around(to.page), place = kept({ page: together[0]!, panel: to.panel }), end = together.at(-1)!;
    setAt(to);
    went.current = null;
    fromEnd.current = false;
    setWritingAt("");
    reached.current = read && !silent ? place : null;
    if (read && !silent) forgetEarly(comic.id);
    if (!read) keeper.current?.looked(place.page, together.length);
    if (done.current && end === pages.length - 1) return;
    // Nor does looking for a page with the slider
    if (!read && finished.current) return;
    done.current = finished.current = false;
    keeper.current?.moved(place, read, passed || together.length);
  };
  const end = () => { setEnded(true); if (!silent) forgetEarly(comic.id); done.current = finished.current = true; keeper.current?.finish(); };
  /** Goes to a page, wherever pages are scrolled too. */
  const show = (to: Spot, read = true) => {
    move(to, read);
    roll.current?.go(to);
    if (wide && to.page === at.page) staged.current?.start();
  };
  /** Hides the controls, unless the keyboard is in them. Says whether they stay. */
  const hush = () => {
    settle();
    if (root.current?.querySelector(".controls :focus-visible")) return true;
    setMenu(false);
    return false;
  };
  const step = (forward: boolean, /** Whether the controls stay, as it was one of them. */ stay = false) => {
    const covered = hush() || stay;
    if (ended) {
      if (!forward) { setEnded(false); roll.current?.up(); }
      return;
    }
    if (scroll) {
      const to = at.page + (forward ? 1 : -1);
      return to < 0 ? undefined : to < pages.length ? show({ page: to, panel: 0 }) : end();
    }
    if (pairs) {
      const to = pairs[spreadOf(pairs, at.page) + (forward ? 1 : -1)];
      return to ? move({ page: to[0]!, panel: 0 }) : forward ? end() : undefined;
    }
    if ((wide || lines) && staged.current?.by(forward ? STEP : -STEP, covered)) return setSteps((n) => n + 1);
    if (!forward) {
      const to = back(pages, spot, view, extra);
      if (to.page === spot.page && to.panel === spot.panel) return;
      move(to);
      fromEnd.current = true;
      return;
    }
    const to = next(pages, spot, view, extra);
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
      latest.current.show({ page: latest.current.page, panel: 0 }, false);   // the reader may have gone on meanwhile
      setProblem("");
    } catch (e) {
      setProblem((e as Error).message);
    }
  };

  // The listeners below stay in place, and always find the newest step
  const always = async (on: boolean) => {
    const before = opens;
    setOpens(on ? viewed : undefined);
    try {
      await api(`comics/${comic.id}/view`, { method: "PUT", body: { view: on ? viewed : null } });
      setProblem("");
    } catch (e) {
      setOpens(before);
      setProblem(t("The view was not saved: {{why}}", { why: (e as Error).message }));
    }
  };
  /** To the first or the last page, to look at. */
  const far = (to: number) => { hush(); setEnded(false); show({ page: to, panel: 0 }, false); };
  /** Closes what is over the pages. */
  const over = asking ? () => setAsking(false) : keys ? () => setKeys(false) : null, covered = useRef(!!over);
  useEffect(() => { if (covered.current && !over) root.current?.focus(); covered.current = !!over; }, [!over]);
  const play = () => {
    if (ended || scroll) return;
    used();
    settle();
    setMenu(playing);
    setPlaying(!playing);
  };
  useEffect(() => { if (menu || ended || scroll || over || ready === "failed") setPlaying(false); }, [playing, menu, ended, scroll, !over, ready]);
  // The sign-in, which can come over the reader at any time, makes it inert. After each render, as it is not of the reader
  const covering = () => !!root.current?.closest("[inert]");
  useEffect(() => { if (playing && covering()) setPlaying(false); });
  // A step down a column takes as long as one down the page: it is text, whatever its size
  const wait = columns && page?.flow === "columns" ? stay([undefined], 0, "full", speed) : stay(shown.map((n) => pages[n]), panel, view, speed);
  useEffect(() => {
    if (!playing || ready !== "shown") return;
    const timer = setTimeout(() => (covering() ? setPlaying(false) : latest.current.playing && latest.current.step(true)), wait * 1000);
    return () => clearTimeout(timer);
  }, [playing, ready, first, panel, view, wait, steps]);
  useEffect(() => {
    if (!playing) return;
    // Nobody touches the screen meanwhile. Browsers allow this only over HTTPS, and end it when the page is hidden
    let lock: WakeLockSentinel | undefined, over = false;
    navigator.wakeLock?.request("screen").then((got) => { if (over) void got.release(); else lock = got; }, () => {});
    const hidden = () => { if (document.hidden) setPlaying(false); };
    document.addEventListener("visibilitychange", hidden);
    return () => { over = true; void lock?.release(); document.removeEventListener("visibilitychange", hidden); };
  }, [playing]);
  const closeMore = more && (() => { setMore(false); opener.current?.focus(); });
  const latest = useRef({ fill, silent, over, far, setKeys, step, rtl, close, show, ended, change, bookmark, page: at.page, editing, closeMore, near_end: me.near_end, count: pages.length, last, playing, play, wide, comic, pages, panel, columns });
  latest.current = { fill, silent, over, far, setKeys, step, rtl, close, show, ended, change, bookmark, page: at.page, editing, closeMore, near_end: me.near_end, count: pages.length, last, playing, play, wide, comic, pages, panel, columns };
  useEffect(() => () => clearTimeout(waited.current), []);
  /** Waits for a second tap before it takes one for a single one. */
  const tapped = useCallback((once: () => void, twice: () => void) => {
    const second = waited.current;
    clearTimeout(second);
    waited.current = second ? undefined : setTimeout(() => { waited.current = undefined; once(); }, TWICE);
    if (second) twice();
  }, []);
  const toggle = () => { clearTimeout(timer.current); setMenu((shown) => !shown); };
  const tap = useCallback((x: number) => {
    if (stopped.current) return setMenu(true);      // this tap paused auto-read, and does no more
    const { step, rtl } = latest.current;
    if (x > 0.32 && x < 0.68) return scrolling.current ? tapped(toggle, () => { setMenu(false); latest.current.change("scroll"); }) : setMenu((shown) => !shown);
    step(x >= 0.68 !== rtl);
  }, []);
  /** Any touch or turn of the wheel. It pauses auto-read. */
  const active = useCallback(() => {
    keeper.current?.active();
    stopped.current = latest.current.playing;
    setPlaying(false);
  }, []);
  useLayoutEffect(() => {       // before the page shows, or a key pressed at once is lost
    const key = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.altKey || e.metaKey || root.current?.closest("[inert]") || latest.current.editing !== null) return;
      const { step, rtl, close, closeMore, over, far } = latest.current;
      if (over) return e.key === "Escape" ? over() : undefined;
      const target = e.target as HTMLElement;
      const down = { ArrowDown: .1, ArrowUp: -.1, " ": e.shiftKey ? -.85 : .85, PageDown: .85, PageUp: -.85 }[e.key];
      if (down && !(e.key === " " && target.matches("button, a")) && roll.current && !latest.current.ended && !target.matches("input") && !(target.closest(".controls") && !e.key.startsWith("Page"))) {
        e.preventDefault();
        return roll.current.by(down);
      }
      if (e.key.startsWith("Arrow") && down && latest.current.wide && !latest.current.ended && !target.matches("input") && !target.closest(".controls")) {
        e.preventDefault();
        keeper.current?.active();
        setPlaying(false);
        return void staged.current?.by(down, true);
      }
      const forward = { ArrowRight: !rtl, ArrowLeft: rtl, " ": !e.shiftKey, PageDown: true, PageUp: false }[e.key];
      if (e.key === "Escape" && document.fullscreenElement) return latest.current.fill();      // most browsers do this themselves, and do not tell
      if (e.key === "Escape") return closeMore ? closeMore() : close();
      if (e.key === "m") { clearTimeout(timer.current); return setMenu((shown) => !shown); }
      if (e.key === "p" && !e.repeat) return latest.current.play();
      if (e.key === "f" && !e.repeat) return latest.current.fill();
      if (e.key === "?") return latest.current.setKeys(true);
      if ((e.key === "Home" || e.key === "End") && !target.matches("input")) { e.preventDefault(); return far(e.key === "Home" ? 0 : latest.current.count - 1); }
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
  const numbers = { page: String(at.page + 1), total: String(pages.length) };
  const position = shown.length > 1 ? t("Pages {{first}}–{{last}} of {{total}}", { first: String(first + 1), last: String(last + 1), total: String(pages.length) })
    : view === "full" || columns || !panels.length ? t("Page {{page}} of {{total}}", numbers) : whole ? t("Page {{page}} of {{total}}, whole page", numbers)
    : panels.length > 1 ? t("Page {{page}} of {{total}}, panel {{panel}} of {{panels}}", { ...numbers, panel: String(panel + 1), panels: String(panels.length) }) : t("Page {{page}} of {{total}}", numbers);
  const sheets = (rtl ? [...shown].reverse() : shown).map((number) => ({ page: pages[number], number, cut: cutOf(number) }));
  const choices = { ...(found && { columns: t("Columns") }), ...(magazine && { width: t("Page width") }), ...(!none && !magazine && { panels: t("Panels") }), ...((!strips || none) && { full: t("Full page") }), ...(!strips && broad && { two: t("Two pages") }), scroll: t("Scroll") } as Record<Opening, string>;
  const fixing = me.fix && !magazine && comic.state === "done" && !ended ? shown.filter((n) => pages[n]?.width && pages[n]?.height) : [];
  // Those who could fix the panels see why they cannot yet
  const finding = !me.fix || ended || !comic.finding ? "" : comic.state === "queued" ? t("Waiting to find panels") : comic.state !== "processing" ? ""
    : comic.page_count ? t("Finding panels: {{done}} of {{count}} pages", { done: comic.pages_done, count: comic.page_count }) : t("Finding panels");
  return (
    <div class={menu ? "reader" : "reader hushed"} ref={root} tabIndex={-1} role="region" aria-label={comic.title}>
      <div inert={editing !== null || !!over}>
      {!menu && <button class="button reveal" onClick={() => { toControls.current = true; setMenu(true); }}>{t("Show controls")}</button>}
      <p class="unseen" role="status">{position}</p>
      {scroll ? <Roll comic={comic} pages={leftPages} sizes={left} cut={cutOf} onCut={noteCut} at={spot} handle={roll} onSize={noteSize} onInput={active} onTap={toggle} tapped={tapped}
        onMove={(to) => { hush(); move(to, true, Math.max(1, to.page - at.page)); }} onEnd={() => { if (!ended) end(); }}
        onTwice={(to) => { move(to); change("panels"); setMenu(false); }} />
      : <Stage key={sheets.map((s) => s.number).join()} comic={comic} sheets={sheets} onSize={noteSize} onCut={noteCut} box={whole ? null : panels[panel]!} lines={lines} full={view === "full"} bars={menu && !ended} around={dark} handle={staged}
        wide={wide ? { hold: columns ? FRESH : hold.current, end: fromEnd.current, onHold: (next) => { if (!columns) hold.current = next; } } : undefined} onReady={setReady}
        onTap={tap} onInput={active} onSkip={skip} onBack={() => step(false)} onClose={close} />}
      <Dimmer dim={dim} />
      {ended && <End comic={comic} onRate={onRate} onNext={() => carry(silent)} onBack={() => step(false)} onClose={close} />}
      {mine && !ended && <span class="ribbon" aria-hidden="true" />}
      {mine && !ended && menu && (
        <div class="note" onFocusIn={used} onPointerDown={used}>
          {writing ? <NoteForm note={mine.note} onSave={(note) => { setWriting(false); void setMark(mine, note); root.current?.focus(); }} onCancel={() => { setWriting(false); root.current?.focus(); }} />
            : <><p>{mine.note || t("Bookmarked")}</p><button class="button" onClick={() => setWriting(true)}>{mine.note ? t("Change note") : t("Add note")}</button></>}
        </div>
      )}
      {!saved && <p class="unsaved" role="status">{t("Place not saved yet")}</p>}
      <div class="controls upper" onFocusIn={used} onPointerDown={used} onClick={clicked}>
        <button class="button" ref={closer} onClick={close}>{t("Close")}</button>
        <h1>{comic.title}</h1>
        {silent && <span class="unsaving">{t("Not saving")}</span>}
        <span class="here" aria-hidden="true">{position}</span>
        {problem && <p class="problem" role="alert">{problem}</p>}
        {!ended && !scroll && <button class="button icon to-play" aria-label={t("Auto-read")} title={t("Auto-read")} onClick={play}><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 4v16l13-8z" /></svg></button>}
        {finding && <span class="fixing"><span role="status">{finding}</span></span>}
        {!!fixing.length && (
          <span class="fixing">
            {/* By place, not by page, so that the focus stays on it when the page is turned */}
            {fixing.map((n, i) => (
              <button key={i} class="button" onClick={() => { setMore(false); setEditing(n); }}>{shown.length > 1 ? t("Fix panels on page {{number}}", { number: String(n + 1) }) : t("Fix panels")}</button>
            ))}
          </span>
        )}
        <Fill full={full} onFill={fill} />
      </div>
      <div class="controls lower" onFocusIn={used} onPointerDown={used} onClick={clicked} style={{ direction: rtl ? "rtl" : "ltr" }}>
        <button class="button turn" onClick={() => { step(false, true); setMenu(true); }} disabled={!first && !wide && (two || scroll || !panel)}><Turn name={t("Back")} left={!rtl} /></button>
        <button class="button turn" onClick={() => { step(true, true); setMenu(true); }}><Turn name={t("Next")} left={rtl} /></button>
        <span class="slide"><input type="range" min={0} max={pages.length - 1} value={at.page} aria-label={t("Page")} aria-valuetext={t("Page {{number}}", { number: String(at.page + 1) })}
          onInput={(e) => { setEnded(false); show({ page: Number(e.currentTarget.value), panel: 0 }, false); }}
          onPointerUp={() => root.current?.focus()} />
          {[...new Set(marks.map((m) => Math.min(m.page, pages.length - 1)))].map((p) => <i key={p} style={{ "--at": pages.length > 1 ? p / (pages.length - 1) : 0 }} />)}
        </span>
        <span class="where" dir="ltr">{position}</span>
        {none && !magazine && <small class="no-panels" dir="ltr">{waiting(comic) ? t("Panels not found yet") : t("No panels found")}</small>}
        <span dir="ltr"><Choose label={t("View")} value={viewed} choices={choices} onChange={change} /></span>
        {!ended && (
          // The note has the focus next, not the page
          <button class="button to-mark" dir="ltr" aria-pressed={!!mine} onClick={(e) => { e.stopPropagation(); bookmark(); }}>
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 3h12v18l-6-5-6 5z" /></svg><span>{t("Bookmark")}</span>
          </button>
        )}
        <span class="further" dir="ltr">
          <button class="button icon" ref={opener} aria-label={t("More")} title={t("More")} aria-expanded={more} onClick={() => { setMenu(true); setMore(!more); }}><Dots /></button>
          {more && (
            <span class={rtl ? "further-menu left" : "further-menu"} role="group" aria-label={t("More")}>
              <label class="always"><input type="checkbox" checked={!!opens && (opens === chosen || opens === viewed)} onChange={(e) => always(e.currentTarget.checked)} />{comic.series_key ? t("Always this view for this series") : t("Always this view for this comic")}</label>
              {two && <button class="button" onClick={() => {
                const starts = shift(sizes, shifted, first);
                setShifted(starts);
                rememberShifted(comic.id, starts);
              }}>{t("Shift pages by one")}</button>}
              {viewed !== "panels" && <label class="always"><input type="checkbox" checked={trim} onChange={(e) => { remember({ trim: e.currentTarget.checked }); setTrim(e.currentTarget.checked); }} />{t("Trim white margins")}</label>}
              {!scroll && <Slide name={t("Auto-read speed")} says={`${speed}×`} min={SLOWEST} max={FASTEST} step={.25} value={speed} onChange={(next) => { remember({ speed: next }); setSpeed(next); }} />}
              {(viewed === "panels" || columns) && <Slide name={columns ? t("Dark around the column") : t("Dark around the panel")} says={`${dark}%`} min={0} max={100} step={5} value={dark} onChange={(next) => { remember({ around: next }); setDark(next); }} />}
              <Comforts full={full} onFill={fill} dim={dim} onDim={setDim} silent={silent} onSilent={setSilent} onKeys={() => { setMore(false); setKeys(true); }} />
              {me.fix && <Direction value={comic.direction} onChange={turn} />}
            </span>
          )}
        </span>
      </div>
      </div>
      {asking && <StartOver comic={comic} onContinue={() => setAsking(false)} onAgain={() => { const first = open(pages, null, false); setAsking(false); setAt(first); went.current = null; roll.current?.go(first); }} />}
      {keys && <Keys book={false} rtl={rtl} onClose={() => setKeys(false)} />}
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
