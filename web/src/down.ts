/** Columns, the view that goes down each column of a magazine: from its pieces in reading order to what each step shows on this screen. */
import { STEP } from "./across";
import { frame, MAX_SCALE, panelNear, type Size } from "./steps";
import type { Box, OpenComic, Page, Piece } from "./types";

/** On a large screen a column is no wider than this, or its lines are too long to follow. */
export const WIDEST_COLUMN = 700;
/** How much of the screen a step can fill, as with panels. */
export const ROOM = { w: 0.95, h: 0.93 };
/** A text piece at least this high is a column, whose zoom smaller ones do not go over. */
const COLUMN = 0.15;
const SPARE = 0.01;
/** A piece that is higher than the screen by no more than this part is made to fit, so that no step moves by hardly anything. */
const LITTLE = 0.1;

/** The box around both. */
function around(a: Box, b: Box): Box {
  const x = Math.min(a.x, b.x), y = Math.min(a.y, b.y);
  return { x, y, w: Math.max(a.x + a.w, b.x + b.w) - x, h: Math.max(a.y + a.h, b.y + b.h) - y };
}
const below = (a: Box, b: Box) => b.y >= a.y + a.h - SPARE && Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x) >= Math.min(a.w, b.w) / 2;

/** What each step on this page shows, with its scale. A piece that is higher than the screen is gone down in even steps, and small ones below each other are one step. */
export function route(page: Size, pieces: Piece[], screen: Size): Box[] {
  const fit = frame(page, null, screen), filling = (p: Piece) => Math.min(ROOM.w * screen.w, WIDEST_COLUMN) / (p.w * fit.w);
  const text = pieces.filter((p) => p.text && p.h >= COLUMN).map(filling), most = Math.min(MAX_SCALE, text.length ? Math.max(...text) : MAX_SCALE);
  /** How much of the page is seen at once. */
  const seen = (scale: number) => ({ w: (ROOM.w * screen.w) / (fit.w * scale), h: (ROOM.h * screen.h) / (fit.h * scale) });
  const steps: (Box & { scale: number })[] = [];
  let last: (Box & { scale: number }) | null = null, reads = 0;       // one that others can join, and how large its columns are to be
  for (const piece of pieces) {
    const { x, y, w, h } = piece, filled = Math.max(1, Math.min(most, filling(piece))), fits = (filled * seen(filled).h) / h;
    const least = Math.max(1, fits), scale = least * (1 + LITTLE) >= filled ? Math.min(least, filled) : filled, high = scale === 1 ? 1 : seen(scale).h;       // at 1 the whole page is there
    if (h > high + 1e-6) {
      const windows = Math.ceil((h - high) / (STEP * high) - 1e-6) + 1;
      for (let i = 0; i < windows; i++) steps.push({ x, y: y + (i * (h - high)) / (windows - 1), w, h: high, scale });
      last = null;
      continue;
    }
    const own = piece.text && h >= COLUMN ? scale : 0;
    if (last && below(last, piece)) {
      const both: Box & { scale: number } = { ...around(last, piece), scale: Math.min(last.scale, scale) }, room = seen(both.scale);
      // Not with a headline over all columns, as the lines of this one would be small then
      if (both.h <= room.h + 1e-6 && both.w <= room.w + 1e-6 && Math.max(reads, own) <= both.scale * (1 + LITTLE)) {
        steps[steps.length - 1] = last = both;
        reads = Math.max(reads, own);
        continue;
      }
    }
    steps.push(last = { x, y, w, h, scale });
    reads = own;
  }
  return steps;
}

/** How far to move a step, so that the controls do not cover it: between them if it fits there, else with its top below the upper ones. */
export function clearOf(top: number, high: number, screen: number, covered: { top: number; bottom: number }): number {
  const room = screen - covered.top - covered.bottom;
  if (top >= covered.top && top + high <= screen - covered.bottom) return 0;
  return covered.top + Math.max(0, (room - high) / 2) - top;
}

/** The step that shows most of what was on the screen, or of its beginning where not all of it fits, after the screen changed. */
export function again(steps: Box[], before: Box): number {
  const x = before.x + before.w / 2;
  let at = -1, most = 0, unlike = 0;
  steps.forEach((s, i) => {
    if (x < s.x || x > s.x + s.w) return;
    const part = Math.min(s.h, before.h), both = (Math.min(s.y + s.h, before.y + part) - Math.max(s.y, before.y)) / part;
    const other = Math.abs(s.x - before.x) + Math.abs(s.w - before.w);       // a wide step can hold all of a narrow one
    if (both > most + 1e-6 || at >= 0 && both > most - 1e-6 && other < unlike - 1e-6) { at = i; most = both; unlike = other; }
  });
  return at >= 0 ? at : panelNear(steps, x, before.y);
}

/** Whether there is anything to go down, or panel to panel, in this magazine. */
export const hasColumns = (comic: OpenComic) => !!comic.magazine && comic.pages.some((p) => p.flow);

/** The pages as the reader takes them in this view: the steps down a column are its panels. */
export function guided(pages: Page[], screen: Size): Page[] {
  return pages.map((p) => {
    const steps = !p.width || !p.height || !p.boxes?.length ? [] : p.flow === "columns" ? route({ w: p.width, h: p.height }, p.boxes, screen) : p.flow === "panels" ? p.boxes : [];
    return { ...p, mode: steps.length ? "panels" : "full", panels: steps };
  });
}
