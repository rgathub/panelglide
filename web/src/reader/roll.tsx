import { t } from "../i18n";
import type { RefObject } from "preact";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "preact/hooks";
import { LEAD, near, pageAt, panelAt, type Row, rows, WIDEST } from "../scrolling";
import { panelNear, type Size, stops } from "../steps";
import type { Box, Comic, Page, Spot } from "../types";
import { Picture, useCut, usePicture, useSharp } from "./stage";
import { screenSize } from "./width";

/** Room below the last page. Scrolling through it finishes the comic. */
const AFTER = 160;

export type Rolling = { /** Brings a page, or a panel of a long one, to the top. */ go: (to: Spot) => void; /** Scrolls by this many screens. */ by: (screens: number) => void; /** From the room below the last page, back to its end. */ up: () => void };
type Props = {
  comic: Comic; pages: Page[]; sizes: (Size | undefined)[]; at: Spot; handle: RefObject<Rolling | null>; onSize: (number: number, size: Size) => void;
  /** What is shown of a page, see `Sheet` of the stage. */ cut: (number: number) => Box | null | undefined; onCut: (number: number, cut: Box | null) => void;
  /** Scrolled to here by hand. */ onMove: (to: Spot) => void; onEnd: () => void; onInput: () => void;
  onTap: () => void; /** With the panel under the tap, or the nearest. */ onTwice: (to: Spot) => void; /** One tap, or the second in a short time. */ tapped: (once: () => void, twice: () => void) => void;
};

function Sheet({ comic, page, number, row, width, cut, onSize, onCut }: { cut: Box | null | undefined; onCut: Props["onCut"]; comic: Comic; page: Page | undefined; number: number; row: Row; width: number; onSize: Props["onSize"] }) {
  const across = width / (cut?.w ?? 1), picture = usePicture(comic, { page, number, cut }, true, false, onSize, across);
  useSharp(comic, picture, across);
  useCut(picture, onCut);
  return (
    <div class="sheet-of" data-page={number} style={{ top: `${row.top}px`, height: `${row.height}px`, width: `${width}px` }}>
      {picture.state === "failed" ? (
        <div class="lost" role="alert"><p>{t("Page {{number}} did not load", { number: String(number + 1) })}</p>
          <button class="button" onClick={(e) => { e.stopPropagation(); picture.load(); }}>{t("Try again")}</button></div>
      ) : <Picture of={picture} />}
    </div>
  );
}

/** The pages below each other, to scroll through. Only those near the screen hold a picture. */
export function Roll({ comic, pages, sizes, at, handle, cut, onSize, onCut, onMove, onEnd, onInput, onTap, onTwice, tapped }: Props) {
  const [screen, setScreen] = useState(screenSize);
  const width = Math.min(screen.w, WIDEST), high = screen.h;
  const all = useMemo(() => rows(sizes, width), [sizes, width]);
  const last = all.at(-1)!, height = last.top + last.height + Math.max(0, high - LEAD - last.height) + AFTER;
  const box = useRef<HTMLDivElement>(null);
  /** Where the app itself scrolled to, which is not reading. */
  const own = useRef(-1);
  /** What is at the top, to stay there when sizes change: a page, and how much of it is above. */
  const held = useRef<{ page: number; part: number } | null>(null), told = useRef(at);
  const [loaded, setLoaded] = useState<[number, number]>([at.page, at.page]);

  const look = () => {
    const [from, to] = near(all, box.current!.scrollTop, high);
    setLoaded((now) => (now[0] === from && now[1] === to ? now : [from, to]));
  };
  const hold = () => {
    const top = box.current!.scrollTop + LEAD, page = pageAt(all, top, high - LEAD), row = all[page]!;
    held.current = { page, part: (top - row.top) / row.height };
    return { page, panel: panelAt(row, stops(pages[page]), top, high) };
  };
  const place = (top: number) => {
    box.current!.scrollTop = top;
    own.current = box.current!.scrollTop;
    look();
  };
  const go = (to: Spot) => {
    const row = all[to.page]!, panel = row.height > high ? stops(pages[to.page])[to.panel] : undefined;
    const part = panel?.y ?? 0;
    held.current = { page: to.page, part };
    told.current = to;
    place(row.top + part * row.height - LEAD);
  };
  useLayoutEffect(() => {
    const kept = held.current;
    if (!kept) return go(at);
    const row = all[kept.page]!;
    place(row.top + kept.part * row.height - LEAD);
  }, [all, high]);
  useLayoutEffect(() => {
    handle.current = { go, by: (screens) => { box.current!.scrollTop += screens * high; },
      up: () => { place(Math.min(box.current!.scrollTop, height - high - AFTER)); hold(); } };
    return () => { handle.current = null; };
  });
  useEffect(() => {
    const resize = () => setScreen(screenSize());
    addEventListener("resize", resize);
    return () => removeEventListener("resize", resize);
  }, []);

  const scrolled = () => {
    const { scrollTop, scrollHeight, clientHeight } = box.current!;
    if (Math.abs(scrollTop - own.current) < 2) return;
    own.current = -1;
    look();
    onInput();
    const to = hold();
    if (to.page !== told.current.page || (to.panel !== told.current.panel && all[to.page]!.height > high)) {
      told.current = to;
      onMove(to);
    }
    if (scrollTop + clientHeight >= scrollHeight - 2) onEnd();
  };
  /** A touch that ended on the page view before this one still sends its click here. */
  const pressed = useRef(false);
  const click = (e: MouseEvent) => {
    if (!pressed.current) return;
    pressed.current = false;
    onInput();
    const sheet = (e.target as HTMLElement).closest<HTMLElement>("[data-page]");
    tapped(onTap, () => {
      if (!sheet) return;
      const page = Number(sheet.dataset.page), r = sheet.getBoundingClientRect();
      onTwice({ page, panel: panelNear(stops(pages[page]), (e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height) });
    });
  };
  const shown = [];
  for (let n = loaded[0]; n <= loaded[1]; n++) shown.push(<Sheet key={n} comic={comic} page={pages[n]} number={n} row={all[n]!} width={width} cut={cut(n)} onSize={onSize} onCut={onCut} />);
  return (
    <div class="roll" ref={box} onScroll={scrolled} onPointerDown={() => { pressed.current = true; }} onClick={click}>
      <div class="rolled" style={{ height: `${height}px`, width: `${width}px` }}>
        {shown}
        <p class="onward" style={{ top: `${last.top + last.height}px` }}>{t("Scroll on to finish")}</p>
      </div>
    </div>
  );
}
