/** Reading a book: one chapter at a time, as pages to turn or as a scroll. The server has cleaned its text. */
import { t } from "../i18n";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";
import { stale } from "../again";
import { isAnswering } from "../api";
import { type Contents, type Entry, entryAt, isRtl, lastAt, type Mark, nearBookEnd, overall, paragraphAt, whereIs } from "../book";
import { Choose, Notice } from "../cards";
import { bookPart, isAway, mark, setLight } from "../kept";
import { useMe } from "../me";
import { Dots } from "../picking";
import { carry, forgetEarly, type Keeper, noteEarly, unsaved } from "../place";
import { newId, sorted } from "../queue";
import { leave, to } from "../route";
import { NoteForm } from "../screens/bookmarks";
import { FindChapters } from "../screens/chapters";
import { type BookLook, FONTS, settings, TEXT_SIZES } from "../settings";
import { onArrived, share as shareSettings } from "../travel";
import { lettersOf, paragraphOf, rangeOf } from "../text";
import type { Light, OpenComic, Spot } from "../types";
import { oneWord } from "../words";
import { Comforts, Dimmer, Fill, Keys, StartOver, Turn, useDim, useFull } from "./comforts";
import { End } from "./end";
import { useKeeper } from "./keeping";
import { CAN_LIGHT, Colors, draw, LightBox, type Lit, litAt, LONGEST } from "./lights";
import { Meaning } from "./meaning";
import { SearchPanel, useSearch } from "./search";

const GAP = 48;       // between two pages, never seen
const SWIPE = 45, WHEEL = 350;
/** What to show of a chapter: a paragraph, a place by its id, a letter, or how far in, from 0 to 1. */
type Goal = { panel: number } | { char: number } | { to: string } | { part: number };
/** "looked" is a place that was chosen, not read up to. After "quiet" the place stays where it was. */
type How = "opened" | "read" | "looked" | "quiet";
type At = { chapter: number; goal: Goal; how: How };
type Picked = Pick<Light, "start" | "end" | "text" | "panel" | "chapter">;
type Panel = "" | "contents" | "search" | "look" | "more";
type Shown = { screen: number; screens: number; /** How far in the chapter. */ part: number; panel: number; upto: number };

export function BookReading({ comic, unsaving, anew, marked, onRate, onGone }: { comic: OpenComic; /** Nothing is saved, as in the one before. */ unsaving: boolean; anew: boolean; marked: Spot | null; onRate: (stars: number | null) => void; onGone: () => void }) {
  const { me } = useMe(), end = comic.pages.length - 1;
  const [at, setAt] = useState<At>(() => {
    const newer = unsaved(comic.id);
    const spot = anew ? null : marked ?? (newer === "finished" || (!newer && comic.finished) ? null : newer ?? comic.place);
    return { chapter: Math.min(end, spot?.page ?? 0), goal: { panel: spot && spot.page <= end ? spot.panel : 0 }, how: "opened" };
  });
  const [drawn, setDrawn] = useState<{ chapter: number; html: string } | null>(null);
  const [shown, setShown] = useState<Shown>({ screen: 0, screens: 1, part: 0, panel: 0, upto: 0 });
  const [about, setAbout] = useState<Contents | null>(null), [look, setLook] = useState(settings.book);
  const [menu, setMenu] = useState(true), [open, setOpen] = useState<Panel>("");
  const [ended, setEnded] = useState(false), [saved, setSaved] = useState(true), [problem, setProblem] = useState(""), [failed, setFailed] = useState("");
  const [marks, setMarks] = useState(comic.bookmarks), [writingAt, setWritingAt] = useState("");
  const [from, setFrom] = useState<Spot | null>(null);        // where a link in the text was followed, or a find
  const [lights, setLights] = useState(comic.highlights), [picked, setPicked] = useState<Picked | null>(null), [chosen, setChosen] = useState("");
  const [found, setFound] = useState<{ chapter: number; start: number; end: number } | null>(null), [, redraw] = useState(0);
  const [asked, setAsked] = useState("");      // the word whose meaning is open
  const [silent, setSilent] = useState(unsaving), [dim, setDim] = useDim(), [keys, setKeys] = useState(false);
  const [full, fill] = useFull();
  const [asking, setAsking] = useState(() => settings.ask && !anew && !marked && !unsaved(comic.id) && stale(comic));
  const [sliding, setSliding] = useState<number | null>(null);
  const root = useRef<HTMLDivElement>(null), sheet = useRef<HTMLDivElement>(null), text = useRef<HTMLDivElement>(null);
  const closer = useRef<HTMLButtonElement>(null), opener = useRef<HTMLElement | null>(null), keeper = useRef<Keeper>(undefined);
  const paged = look.flow === "pages", sizes = about?.sizes ?? comic.pages.map(() => 1);

  // --- the text ---
  const chapters = useRef(new Map<number, Promise<string>>());
  const load = (n: number) => {
    const known = chapters.current.get(n) ?? bookPart<{ html: string }>(comic, `chapters/${n}`).then((c) => c.html);
    chapters.current.set(n, known);
    known.catch(() => chapters.current.delete(n));
    return known;
  };
  const { search, start: find } = useSearch(load, end + 1, about);
  useEffect(() => { bookPart<Contents>(comic, "contents").then(setAbout, () => {}); }, []);
  useEffect(() => {
    let current = true;
    setFailed("");
    load(at.chapter).then((html) => {
      if (!current) return;
      setDrawn((d) => (d?.chapter === at.chapter ? d : { chapter: at.chapter, html }));
      if (at.chapter < end) load(at.chapter + 1).catch(() => {});
    }, (e: Error) => { if (current) setFailed(e.message); });
    return () => { current = false; };
  }, [at]);

  // --- where it is on the screen ---
  const marksHere = useRef<Mark[]>([]), rtl = useRef(false), now = useRef<Shown>(shown);
  const sought = useRef<Goal | null>(null);       // what was gone to, until one moves on: pictures that come later must not push it away
  const step = () => sheet.current!.clientWidth + GAP;
  const whereOf = (el: Element | Range) => {
    const box = sheet.current!, all = box.getBoundingClientRect(), r = el.getClientRects()[0];
    if (!r) return null;
    if (!paged) return Math.max(0, r.top - all.top + box.scrollTop);
    return Math.max(0, Math.floor(((rtl.current ? all.right - r.right : r.left - all.left) + Math.abs(box.scrollLeft) + 2) / step()));
  };
  const extent = useRef(0);       // how high all the text is, as a scroll
  const measure = () => {
    extent.current = sheet.current!.scrollHeight;
    marksHere.current = [...text.current!.querySelectorAll<HTMLElement>("[data-p]")].flatMap((el) => {
      const found = whereOf(el);
      return found === null ? [] : [{ p: Number(el.dataset.p), at: found }];
    });
  };
  const read = (): Shown => {
    const box = sheet.current!;
    if (paged) {
      const screens = Math.max(1, Math.round((box.scrollWidth + GAP) / step())), screen = Math.min(screens - 1, Math.round(Math.abs(box.scrollLeft) / step()));
      return { screen, screens, part: (screen + 1) / screens, panel: paragraphAt(marksHere.current, screen, screen + 1), upto: lastAt(marksHere.current, screen) };
    }
    const { scrollTop: top, clientHeight: high, scrollHeight: all } = box;
    return { screen: 0, screens: 1, part: Math.min(1, (top + high) / all), panel: paragraphAt(marksHere.current, top - 4, top + high * 0.6), upto: lastAt(marksHere.current, top + 20) };
  };
  const toScreen = (n: number) => { sheet.current!.scrollLeft = (rtl.current ? -1 : 1) * n * step(); };
  const show = (goal: Goal) => {
    const box = sheet.current!;
    if ("part" in goal) return paged ? toScreen(Math.round(goal.part * (Math.max(1, Math.round((box.scrollWidth + GAP) / step())) - 1))) : void (box.scrollTop = goal.part * (box.scrollHeight - box.clientHeight));
    let place: number | null | undefined;
    if ("to" in goal) {
      const el = goal.to && text.current!.querySelector(`#${CSS.escape(`b-${goal.to}`)}`);
      place = el ? whereOf(el) ?? (el.closest("[data-p]") && whereOf(el.closest("[data-p]")!)) : 0;
    } else if ("char" in goal) {
      const range = rangeOf(text.current!, goal.char, goal.char + 1);
      place = range && whereOf(range);
    } else {
      place = goal.panel ? marksHere.current.filter((m) => m.p <= goal.panel).at(-1)?.at : 0;
    }
    if (paged) toScreen(place ?? 0);
    else box.scrollTop = place ?? 0;
  };

  // --- the place ---
  const done = useRef(false), finished = useRef(unsaved(comic.id) === "finished" || (!unsaved(comic.id) && !!comic.finished));
  const reached = useRef<Spot | null>(null), before = useRef(false);       // whether it was read before a link was followed
  const note = (how: How) => {
    if (how === "read") { sought.current = null; setWritingAt(""); }
    const here = read(), before = now.current;
    now.current = here;
    if (here.screen !== before.screen || here.screens !== before.screens || here.part !== before.part || here.panel !== before.panel) setShown(here);
    if (how === "opened" || how === "quiet") return;
    const { at: { chapter }, sizes, known } = latest.current, place = { page: chapter, panel: here.panel, upto: here.upto, ...(known && { share: overall(sizes, chapter, here.part) }) };
    reached.current = how === "read" && !latest.current.silent ? place : null;       // none of what was read without saving
    if (how === "read" && !latest.current.silent) forgetEarly(comic.id);
    else keeper.current?.looked(chapter);
    if (done.current && chapter === end && here.part === 1) return;      // looking back at the end does not make it unfinished
    if (how === "looked" && finished.current) return;
    done.current = finished.current = false;
    keeper.current?.moved(place, how === "read");
  };
  const go = (chapter: number, goal: Goal, how: How) => {
    setEnded(false);
    setOpen("");
    setChosen("");
    setAsked("");
    setPicked(null);
    setWritingAt("");
    setAt({ chapter, goal, how });
  };
  /** To what a link or a find leads to, which is looked at, not read up to. The first of several is where it goes back to. */
  const jump = (chapter: number, goal: Goal) => {
    if (!from) {
      setFrom({ page: at.chapter, panel: shown.panel });
      before.current = !!reached.current;
    }
    reached.current = null;
    go(chapter, goal, "quiet");
  };
  useLayoutEffect(() => {
    if (!drawn || drawn.chapter !== at.chapter) return;
    const el = text.current!;
    if (el.dataset.chapter !== String(drawn.chapter)) {
      el.innerHTML = drawn.html;       // which the server made of an allowlist
      if (!el.textContent?.trim() && !el.querySelector("img")) {
        el.innerHTML = '<p data-p="0"></p>';
        el.firstElementChild!.textContent = t("This part of the book has nothing that can be shown here.");
      }
      el.dataset.chapter = String(drawn.chapter);
      rtl.current = isRtl((el.textContent ?? "").slice(0, 5000));
      el.dir = sheet.current!.dir = rtl.current ? "rtl" : "ltr";
      redraw((n) => n + 1);       // the title of where one is depends on it
    }
    measure();
    show(at.goal);
    note(at.how);
    sought.current = at.goal;
  }, [drawn, at]);
  /** The text flows another way now: the same paragraph stays on the screen. */
  const flowed = () => {
    if (!text.current?.dataset.chapter || latest.current.at.chapter !== Number(text.current.dataset.chapter)) return;
    const { panel, screens, screen } = now.current;
    measure();
    if (sought.current) show(sought.current);
    else if (!paged || read().screens !== screens) show({ panel });
    else toScreen(screen);
    note("quiet");
  };
  useLayoutEffect(flowed, [look]);
  useEffect(() => {
    let was = "", timer: ReturnType<typeof setTimeout>;
    const again = () => latest.current.flowed();
    /** Many fonts are not those of the text, and must not move it under someone who scrolls. */
    const came = () => { if (settings.book.flow === "pages" || sheet.current!.scrollHeight !== extent.current) loaded(); };
    const observer = new ResizeObserver(([e]) => {
      const size = `${e!.contentRect.width}x${e!.contentRect.height}`;
      if (was && size !== was) again();
      was = size;
    });
    observer.observe(sheet.current!);
    // A picture takes its place once it is there
    const loaded = () => { clearTimeout(timer); timer = setTimeout(again, 30); };
    text.current!.addEventListener("load", loaded, true);
    void document.fonts.ready.then(loaded);
    document.fonts.addEventListener("loadingdone", came);      // a font that was just chosen, or more letters of it
    return () => { document.fonts.removeEventListener("loadingdone", came); observer.disconnect(); clearTimeout(timer); text.current?.removeEventListener("load", loaded, true); };
  }, []);

  useKeeper(keeper, comic.id, {
    onSaved: setSaved, onGone: () => { reached.current = null; onGone(); },
    onClose: (k) => {
      const { at, sizes, near_end, silent } = latest.current, was = reached.current;
      if (was && near_end && !silent && !finished.current && !isAway() && isAnswering() && nearBookEnd(overall(sizes, at.chapter, now.current.part))) {
        k.finish();
        noteEarly(comic.id, was, end - at.chapter);
      }
    },
  }, false);
  useLayoutEffect(() => keeper.current?.silent(silent), [silent]);       // before the first key too

  // --- moving ---
  const finish = () => { setEnded(true); if (!silent) forgetEarly(comic.id); done.current = finished.current = true; keeper.current?.finish(); };
  const move = (forward: boolean) => {
    if (!root.current?.querySelector(".controls :focus-visible")) setMenu(false);
    setOpen("");
    setChosen("");
    setAsked("");
    setFound(null);
    if (ended) return forward ? undefined : setEnded(false);
    if (drawn?.chapter !== at.chapter) return;       // still on its way
    const box = sheet.current!, { screen, screens } = now.current;
    if (paged ? (forward ? screen + 1 < screens : screen > 0) : (forward ? box.scrollTop + box.clientHeight < box.scrollHeight - 2 : box.scrollTop > 0)) {
      if (paged) toScreen(screen + (forward ? 1 : -1));
      else box.scrollTop += (forward ? 0.9 : -0.9) * box.clientHeight;
      return note("read");
    }
    if (forward && at.chapter === end) return finish();
    if (!forward && !at.chapter) return;
    setFrom(null);
    go(at.chapter + (forward ? 1 : -1), { part: forward ? 0 : 1 }, "read");
  };
  const scrolled = () => {
    const box = sheet.current!;
    if (latest.current.at.chapter !== Number(text.current!.dataset.chapter)) return;        // the next one is on its way, and nobody scrolled
    if (!paged) {
      if (read().part !== now.current.part) note("read");
      return;
    }
    // The browser brought something into view, such as a link that has the focus
    const exact = Math.abs(box.scrollLeft) / step(), near = Math.round(exact);
    if (Math.abs(exact - near) > 0.01) toScreen(exact > now.current.screen ? Math.ceil(exact) : Math.floor(exact));
    if (read().screen !== now.current.screen) note("read");
  };
  const close = () => leave(to("comic", comic.id));

  // --- bookmarks ---
  const onScreen = (m: Spot) => {
    if (m.page !== at.chapter) return false;
    const where = marksHere.current.find((b) => b.p === m.panel)?.at;
    if (where === undefined) return m.panel === shown.panel;
    if (paged) return where === shown.screen || m.panel === shown.panel;
    const box = sheet.current;
    return m.panel === shown.panel || (!!box && where >= box.scrollTop && where < box.scrollTop + box.clientHeight * 0.6);
  };
  const mine = drawn?.chapter === at.chapter ? marks.find(onScreen) : undefined, here = `${at.chapter}/${shown.panel}`, writing = writingAt === here;
  const setMark = async (on: Spot, note: string | null) => {
    const before = marks, old = before.find((m) => m.page === on.page && m.panel === on.panel), rest = before.filter((m) => m !== old);
    setMarks(note === null ? rest : sorted([...rest, { page: on.page, panel: on.panel, note, created: old?.created ?? Date.now() / 1000 }]));
    try {
      await mark(comic.id, on.page, on.panel, note);
      setProblem("");
    } catch (e) {
      setMarks(before);
      setWritingAt("");
      setProblem(t("The bookmark was not saved: {{why}}", { why: (e as Error).message }));
      setMenu(true);
    }
  };
  const bookmark = () => {
    if (ended) return;
    clearTimeout(timer.current);
    setMenu(true);
    setWritingAt(mine ? "" : here);
    if (mine) root.current?.focus();
    void setMark(mine ?? { page: at.chapter, panel: shown.panel }, mine ? null : "");
  };

  // --- highlights ---
  const lit = useRef<Lit[]>([]), hadPick = useRef(false), high = useRef(false);        // whether its box goes to the top, as it is itself below
  const beside = (range?: Range) => { high.current = !!range && range.getBoundingClientRect().top > innerHeight / 2; };
  useEffect(() => {
    const here = drawn?.chapter === at.chapter;
    lit.current = draw(here ? text.current : null, lights.filter((h) => h.chapter === at.chapter), found?.chapter === at.chapter ? found : null);
  }, [drawn, at.chapter, lights, found]);
  useEffect(() => () => { draw(null, [], null); }, []);
  useEffect(() => {
    const selected = () => {
      const selection = getSelection(), el = text.current, { chapter } = latest.current.at;
      const range = selection?.rangeCount && !selection.isCollapsed ? selection.getRangeAt(0) : null;
      const letters = range && el && Number(el.dataset.chapter) === chapter ? lettersOf(el, range) : null;
      setPicked(letters && { ...letters, chapter, panel: paragraphOf(rangeOf(el!, letters.start, letters.end) ?? range!) });
    };
    document.addEventListener("selectionchange", selected);
    return () => document.removeEventListener("selectionchange", selected);
  }, []);
  const saveLight = async (id: string, light: Light | null) => {
    const before = lights, rest = before.filter((h) => h.id !== id);
    setLights(light ? [...rest, light].sort((a, b) => a.chapter - b.chapter || a.start - b.start) : rest);
    if (!light) setChosen("");
    try {
      await setLight(comic.id, id, light);
      setProblem("");
    } catch (e) {
      setLights(before);
      setChosen("");
      setProblem(t("The highlight was not saved: {{why}}", { why: (e as Error).message }));
      setMenu(true);
    }
  };
  const highlight = (color: Light["color"]) => {
    if (!picked) return;
    const same = lights.find((h) => h.chapter === picked.chapter && h.start === picked.start && h.end === picked.end), id = same?.id ?? newId();
    beside(getSelection()?.getRangeAt(0));
    getSelection()?.removeAllRanges();
    setPicked(null);
    setChosen(id);
    root.current?.focus();
    void saveLight(id, same ? { ...same, color } : { ...picked, id, color, note: "", created: Date.now() / 1000 });
  };
  const box = asked ? undefined : lights.find((h) => h.id === chosen);
  const single = picked ? oneWord(picked.text) : "";
  const explain = () => {
    beside(getSelection()?.getRangeAt(0));
    getSelection()?.removeAllRanges();
    setPicked(null);
    setChosen("");
    setAsked(single);
  };
  const explained = () => { setAsked(""); root.current?.focus(); };

  // --- the controls ---
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined), toControls = useRef(false);
  const used = () => clearTimeout(timer.current);
  useEffect(() => onArrived(() => setLook(settings.book)), []);
  useLayoutEffect(() => {
    const overflow = document.documentElement.style.overflow, title = document.title;
    document.documentElement.style.overflow = "hidden";
    document.title = comic.title;
    if (!asking) root.current?.focus();
    timer.current = setTimeout(() => setMenu(false), 3000);
    return () => { clearTimeout(timer.current); document.documentElement.style.overflow = overflow; document.title = title; };
  }, []);
  useEffect(() => {
    if (menu && toControls.current) closer.current?.focus();
    if (!menu && (!document.activeElement || document.activeElement === document.body || document.activeElement.closest(".controls"))) root.current?.focus();
    toControls.current = false;
    if (!menu) setOpen("");
  }, [menu]);
  const panel = (which: Panel) => (e: MouseEvent) => {
    e.stopPropagation();
    used();
    opener.current = e.currentTarget as HTMLElement;
    setMenu(true);          // pressed as the controls were leaving
    setOpen(open === which ? "" : which);
  };
  const shut = () => { setOpen(""); opener.current?.focus(); };
  const change = (next: Partial<BookLook>) => { const all = { ...settings.book, ...next }; shareSettings({ book: all }); setLook(all); };

  const toSearch = () => { used(); setMenu(true); opener.current = root.current; setOpen("search"); };
  const back = () => { if (asked) return explained(); if (!chosen) return close(); setChosen(""); root.current?.focus(); };

  /** Closes what is over the text. */
  const over = asking ? () => setAsking(false) : keys ? () => setKeys(false) : null, covered = useRef(!!over);
  useEffect(() => { if (covered.current && !over) root.current?.focus(); covered.current = !!over; }, [!over]);
  /** To the first or the last chapter, to look at. */
  const far = (to: number) => { setFrom(null); setFound(null); go(to, { part: 0 }, "looked"); };

  const latest = useRef({ fill, silent, over, far, setKeys, move, back, bookmark, shut, open, at, sizes, known: !!about, near_end: me.near_end, flowed, toSearch });
  latest.current = { fill, silent, over, far, setKeys, move, back, bookmark, shut, open, at, sizes, known: !!about, near_end: me.near_end, flowed, toSearch };
  useLayoutEffect(() => {       // before the page shows, or a key pressed at once is lost
    const key = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.altKey || e.metaKey || root.current?.closest("[inert]")) return;
      const { move, back, bookmark, shut, open, toSearch, over, far } = latest.current, target = e.target as HTMLElement;
      if (over) return e.key === "Escape" ? over() : undefined;
      if (e.key === "Escape" && document.fullscreenElement) return latest.current.fill();      // most browsers do this themselves, and do not tell
      if (e.key === "Escape") return open ? shut() : back();
      if (target.matches("input:not([type=range]), textarea")) return;
      if (e.key === "m") { clearTimeout(timer.current); return setMenu((on) => !on); }
      if (e.key === "f" && !e.repeat) return latest.current.fill();
      if (e.key === "?") return latest.current.setKeys(true);
      if ((e.key === "Home" || e.key === "End") && !target.matches("input, select")) { e.preventDefault(); return far(e.key === "Home" ? 0 : end); }
      if (e.key === "/") { e.preventDefault(); return toSearch(); }
      if (e.key === "b" && !e.repeat) { e.preventDefault(); return bookmark(); }
      if ((e.key === "ArrowUp" || e.key === "ArrowDown") && !target.closest(".controls, .book-panel, .note") && settings.book.flow === "scroll") {
        e.preventDefault();
        return void (sheet.current!.scrollTop += e.key === "ArrowDown" ? 60 : -60);
      }
      const forward = { ArrowRight: !rtl.current, ArrowLeft: rtl.current, " ": !e.shiftKey, PageDown: true, PageUp: false }[e.key];
      if (forward === undefined || target.matches("input, select") || (e.key === " " && target.matches("button, a"))) return;
      e.preventDefault();
      move(forward);
    };
    addEventListener("keydown", key);
    return () => removeEventListener("keydown", key);
  }, []);

  const touch = useRef<{ x: number; y: number } | null>(null), swiped = useRef(false), wheeled = useRef(0);
  const click = (e: MouseEvent) => {
    keeper.current?.active();
    const link = (e.target as Element).closest?.("a");
    if (link) {
      e.preventDefault();
      if (link.dataset.chapter === undefined) return;
      setFound(null);
      return jump(Number(link.dataset.chapter), { to: link.dataset.to ?? "" });
    }
    if (hadPick.current) return void (hadPick.current = false);     // that only let go of the selected text
    if (swiped.current || !getSelection()?.isCollapsed) return void (swiped.current = false);
    if (open) return setOpen("");
    if (asked) return explained();
    const light = litAt(lit.current, e.clientX, e.clientY);
    if (light) beside(lit.current.find((l) => l.id === light)?.range);
    if (light || chosen) return setChosen(light ?? "");
    const x = e.clientX / innerWidth;
    if (!paged || (x > 0.32 && x < 0.68)) { used(); return setMenu((on) => !on); }
    move(x >= 0.68 !== rtl.current);
  };
  const lifted = (e: PointerEvent) => {
    const start = touch.current;
    touch.current = null;
    if (!start || !paged || !getSelection()?.isCollapsed) return;
    const x = e.clientX - start.x;
    if (Math.abs(x) < SWIPE || Math.abs(x) < 1.5 * Math.abs(e.clientY - start.y)) return;
    swiped.current = true;
    setTimeout(() => { swiped.current = false; }, 50);
    move(x < 0 !== rtl.current);
  };
  const wheel = useCallback((e: WheelEvent) => {
    keeper.current?.active();
    if (settings.book.flow !== "pages" || e.ctrlKey) return;
    const by = Math.abs(e.deltaY) > Math.abs(e.deltaX) ? e.deltaY : rtl.current ? -e.deltaX : e.deltaX;
    if (Math.abs(by) < 8 || Date.now() - wheeled.current < WHEEL) return;
    wheeled.current = Date.now();
    latest.current.move(by > 0);
  }, []);

  const loaded = drawn?.chapter === at.chapter, share = overall(sizes, at.chapter, shown.part), percent = `${Math.round((sliding ?? share) * 100)}%`;
  const title = about && about.contents[entryAt(about.contents, at.chapter, loaded ? reachedIt : undefined)]?.title;
  const position = [title, paged && loaded && t("page {{page}} of {{total}} in this chapter", { page: String(shown.screen + 1), total: String(shown.screens) }), percent].filter(Boolean).join(", ");
  return (
    <div class={menu ? "reader book" : "reader book hushed"} ref={root} tabIndex={-1} role="region" aria-label={comic.title}
      data-paper={look.paper} data-flow={look.flow} data-font={look.font} data-align={look.align} data-lines={look.lines} data-margins={look.margins}>
      <div inert={!!over}>
      {!menu && <button class="button reveal" onClick={() => { toControls.current = true; setMenu(true); }}>{t("Show controls")}</button>}
      <p class="unseen" role="status">{loaded ? position : t("Opening")}</p>
      <div class="desk" onClick={click} onWheel={wheel} onPointerDown={(e) => { hadPick.current = !!picked; touch.current = e.pointerType === "mouse" ? null : { x: e.clientX, y: e.clientY }; }} onPointerUp={lifted} onPointerCancel={() => { touch.current = null; }}>
        <div class="sheet" ref={sheet} onScroll={scrolled} style={{ fontSize: `${TEXT_SIZES[look.size]}px` }}>
          <div class="text" ref={text} hidden={!loaded} translate />
          {!paged && loaded && (
            <p class="ends">
              {at.chapter > 0 && <button class="button" onClick={(e) => { e.stopPropagation(); go(at.chapter - 1, { part: 0 }, "looked"); }}>{t("Previous chapter")}</button>}
              <button class="button" onClick={(e) => { e.stopPropagation(); setFrom(null); if (at.chapter === end) finish(); else go(at.chapter + 1, { part: 0 }, "read"); }}>{at.chapter === end ? t("Finish") : t("Next chapter")}</button>
            </p>
          )}
        </div>
      </div>
      {failed && (
        <div class="message"><Notice title={t("This chapter did not open")}>
          <p>{failed}</p><button class="button main" onClick={() => setAt({ ...at })}>{t("Try again")}</button>
          {at.chapter < end && <button class="button" onClick={() => go(at.chapter + 1, { part: 0 }, "looked")}>{t("Next chapter")}</button>}
        </Notice></div>
      )}
      <Dimmer dim={dim} />
      {ended && <End comic={comic} onRate={onRate} onNext={() => carry(silent)} onBack={() => move(false)} onClose={close} />}
      {from && !ended && !picked && !box && !asked && <button class="button to-return" onClick={() => { setFrom(null); setFound(null); go(from.page, { panel: from.panel }, before.current || reached.current ? "read" : "quiet"); }}>{t("Back to where you were")}</button>}
      {mine && !ended && <span class="ribbon" aria-hidden="true" />}
      {picked && !ended && (CAN_LIGHT || single) && (
        <div class="pick" role="group" aria-label={t("Selected text")} onPointerDown={(e) => e.preventDefault()}>
          {!CAN_LIGHT ? null : picked.text.length > LONGEST ? <span>{t("That is too much text for one highlight")}</span> : <><span aria-hidden="true">{t("Highlight")}</span><Colors onPick={highlight} /></>}
          {single && <button class="button" onClick={explain}>{t("Meaning")}</button>}
        </div>
      )}
      {asked && !ended && <Meaning key={asked} word={asked} language={comic.language} high={high.current} onClose={explained} />}
      {box && !ended && <LightBox key={box.id} high={high.current} light={box} onChange={(next) => { root.current?.focus(); void saveLight(box.id, next); }} onClose={() => { setChosen(""); root.current?.focus(); }} />}
      {mine && !ended && menu && !box && !asked && (
        <div class="note" onFocusIn={used} onPointerDown={used}>
          {writing ? <NoteForm note={mine.note} onSave={(n) => { setWritingAt(""); void setMark(mine, n); root.current?.focus(); }} onCancel={() => { setWritingAt(""); root.current?.focus(); }} />
            : <><p>{mine.note || t("Bookmarked")}</p><button class="button" onClick={() => setWritingAt(here)}>{mine.note ? t("Change note") : t("Add note")}</button></>}
        </div>
      )}
      {!saved && <p class="unsaved" role="status">{t("Place not saved yet")}</p>}
      <div class="controls upper" onFocusIn={used} onPointerDown={used} onClick={(e) => { if (e.detail) root.current?.focus(); }}>
        <button class="button" ref={closer} onClick={close}>{t("Close")}</button>
        <h1>{comic.title}</h1>
        {silent && <span class="unsaving">{t("Not saving")}</span>}
        {problem && <p class="problem" role="alert">{problem}</p>}
        <Fill full={full} onFill={fill} />
      </div>
      {open === "contents" && <ContentsPanel about={about} now={about ? entryAt(about.contents, at.chapter, (e) => reachedIt(e)) : -1} onClose={shut} edit={me.edit && !isAway()} book={comic.id}
        onChange={setAbout}
        onPick={(e) => { setFrom(null); setFound(null); go(e.chapter, e.panel ? { panel: e.panel } : { to: e.to }, "looked"); root.current?.focus(); }} />}
      {open === "search" && <SearchPanel search={search} count={end + 1} onSearch={(words) => void find(words)} onClose={shut}
        onPick={(f) => { setFound(f); jump(f.chapter, { char: f.start }); root.current?.focus(); }} />}
      {open === "look" && <LookPanel look={look} onChange={change} />}
      <div class="controls lower" onFocusIn={used} onPointerDown={used} onClick={(e) => { if (e.detail) root.current?.focus(); }}>
        <button class="button turn" onClick={() => { move(false); setMenu(true); }} disabled={!at.chapter && !shown.screen && (paged || !sheet.current?.scrollTop)}><Turn name={t("Back")} left={!rtl.current} /></button>
        <button class="button turn" onClick={() => { move(true); setMenu(true); }}><Turn name={t("Next")} left={rtl.current} /></button>
        <span class="slide"><input type="range" min={0} max={1000} value={Math.round((sliding ?? share) * 1000)} aria-label={t("Place in the book")} aria-valuetext={percent}
          onInput={(e) => setSliding(Number(e.currentTarget.value) / 1000)}
          onChange={(e) => { const { chapter, part } = whereIs(sizes, Number(e.currentTarget.value) / 1000); setSliding(null); setFrom(null); go(chapter, { part }, "looked"); }}
          onPointerUp={() => root.current?.focus()} /></span>
        <span class="where">{paged ? t("{{page}} of {{total}}, {{percent}}", { page: String(shown.screen + 1), total: String(shown.screens), percent }) : percent}</span>
        <button class="button" aria-expanded={open === "contents"} onClick={panel("contents")}>{t("Contents")}</button>
        <button class="button to-search" aria-expanded={open === "search"} aria-label={t("Search in the book")} title={t("Search in the book")} onClick={panel("search")}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5" /><path d="m15.5 15.5 5 5" /></svg>
        </button>
        <button class="button" aria-expanded={open === "look"} aria-label={t("Text and layout")} title={t("Text and layout")} onClick={panel("look")}>{t("Aa")}</button>
        {!ended && (
          <button class="button to-mark" aria-pressed={!!mine} onClick={(e) => { e.stopPropagation(); bookmark(); }}>
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 3h12v18l-6-5-6 5z" /></svg><span>{t("Bookmark")}</span>
          </button>
        )}
        <span class="further">
          <button class="button icon" aria-label={t("More")} title={t("More")} aria-expanded={open === "more"} onClick={panel("more")}><Dots /></button>
          {open === "more" && <span class="further-menu" role="group" aria-label={t("More")}><Comforts full={full} onFill={fill} dim={dim} onDim={setDim} silent={silent} onSilent={setSilent} onKeys={() => { setOpen(""); setKeys(true); }} /></span>}
        </span>
      </div>
      </div>
      {asking && <StartOver comic={comic} onContinue={() => setAsking(false)} onAgain={() => { setAsking(false); go(0, { panel: 0 }, "opened"); }} />}
      {keys && <Keys book rtl={rtl.current} onClose={() => setKeys(false)} />}
    </div>
  );

  /** Whether the screen is at this entry of the chapter, or past it. */
  function reachedIt(e: Entry) {
    const el = text.current?.querySelector(e.panel ? `[data-p="${e.panel}"]` : `#${CSS.escape(`b-${e.to}`)}`), where = el && sheet.current && whereOf(el);
    if (!el) return true;      // the text has no such place, so it is the whole chapter
    return where !== null && where !== undefined && where <= (paged ? shown.screen : (sheet.current?.scrollTop ?? 0) + 20);
  }
}

function ContentsPanel({ about, now, book, edit, onChange, onPick, onClose }: { about: Contents | null; now: number; book: string; /** Whether this user may change the table. */ edit: boolean; onChange: (about: Contents) => void; onPick: (e: Entry) => void; onClose: () => void }) {
  const current = useRef<HTMLButtonElement>(null), box = useRef<HTMLDivElement>(null);
  useEffect(() => { (current.current ?? box.current)?.focus(); current.current?.scrollIntoView({ block: "center" }); }, [about]);
  return (
    <div class="book-panel contents" role="dialog" aria-label={t("Contents")} tabIndex={-1} ref={box}>
      <div class="head"><h2>{t("Contents")}</h2><button class="button" onClick={onClose}>{t("Close contents")}</button></div>
      {!about ? <p>{t("Loading")}</p> : (
        <ul>
          {about.contents.map((e, i) => (
            <li key={i}><button ref={i === now ? current : undefined} aria-current={i === now ? "true" : undefined} style={{ paddingInlineStart: `${12 + e.depth * 18}px` }} onClick={() => onPick(e)}>{e.title}</button></li>
          ))}
        </ul>
      )}
      {about?.made && <p class="quiet">{t("PanelGlide made this list from the text of the book.")}</p>}
      {about?.few && edit && <div class="find"><FindChapters book={book} about={about} onChange={onChange} /></div>}
    </div>
  );
}

function LookPanel({ look, onChange }: { look: BookLook; onChange: (next: Partial<BookLook>) => void }) {
  return (
    <div class="book-panel look" role="dialog" aria-label={t("Text and layout")}>
      <div class="one"><span aria-hidden="true">{t("Text size")}</span><span class="sizes" role="group" aria-label={t("Text size")}>
        <button class="button" aria-label={t("Smaller text")} disabled={!look.size} onClick={() => onChange({ size: look.size - 1 })}>A−</button>
        <button class="button" aria-label={t("Larger text")} disabled={look.size === TEXT_SIZES.length - 1} onClick={() => onChange({ size: look.size + 1 })}>A+</button>
      </span></div>
      <div class="one"><span aria-hidden="true">{t("Layout")}</span><Choose label={t("Layout")} value={look.flow} choices={{ pages: t("Pages"), scroll: t("Scroll") }} onChange={(flow) => onChange({ flow })} /></div>
      <div class="one"><span aria-hidden="true">{t("Paper")}</span><Choose label={t("Paper")} value={look.paper} choices={{ light: t("Light"), sepia: t("Sepia"), dark: t("Dark") }} onChange={(paper) => onChange({ paper })} /></div>
      <div class="one"><span aria-hidden="true">{t("Font")}</span><select aria-label={t("Font")} value={look.font} onChange={(e) => onChange({ font: e.currentTarget.value as BookLook["font"] })}>
        {Object.entries(FONTS).map(([key, name]) => <option key={key} value={key}>{name}</option>)}</select></div>
      <div class="one"><span aria-hidden="true">{t("Alignment")}</span><Choose label={t("Alignment")} value={look.align} choices={{ start: t("Normal"), justify: t("Justified") }} onChange={(align) => onChange({ align })} /></div>
      <div class="one"><span aria-hidden="true">{t("Line spacing")}</span><Choose label={t("Line spacing")} value={look.lines} choices={{ tight: t("Tight"), normal: t("Normal"), loose: t("Loose") }} onChange={(lines) => onChange({ lines })} /></div>
      <div class="one"><span aria-hidden="true">{t("Margins")}</span><Choose label={t("Margins")} value={look.margins} choices={{ narrow: t("Narrow"), normal: t("Normal"), wide: t("Wide") }} onChange={(margins) => onChange({ margins })} /></div>
    </div>
  );
}
