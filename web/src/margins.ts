/** The empty margins of a page, found in its picture. */
import type { Box } from "./types";

/** The most that is cut from a side, as a part of the page. */
const MOST = .2;
/** How far a color may be from that of the margin, as pictures are never exact. */
const NEAR = 28;
/** The part of a line that may be something else. A page number is more. */
const DIRT = .005;
/** Paper is lighter than this. Dark, even art goes up to the edge of many pages, and is no margin. */
const PAPER = 150;

/** What is left of a page without its margins, or null if there is nothing to cut. `data` has four numbers for each pixel. */
export function margins(data: Uint8ClampedArray, w: number, h: number): Box | null {
  /** How many lines from a side are of one color. `at` is the pixel `i` of a line. */
  const empty = (lines: number, long: number, at: (line: number, i: number) => number) => {
    const color = [0, 0, 0];
    for (let i = 0; i < long; i++) for (let c = 0; c < 3; c++) color[c]! += data[at(0, i) * 4 + c]! / long;
    if (Math.min(...color) < PAPER) return 0;
    let line = 0;
    for (; line < lines; line++) {
      let other = 0;
      for (let i = 0; i < long; i++) {
        const p = at(line, i) * 4;
        if (Math.abs(data[p]! - color[0]!) > NEAR || Math.abs(data[p + 1]! - color[1]!) > NEAR || Math.abs(data[p + 2]! - color[2]!) > NEAR) other++;
      }
      if (other > long * DIRT) break;
    }
    return line;
  };
  const top = empty(h, w, (l, i) => l * w + i);
  if (top === h) return null;       // an empty page
  const bottom = empty(h, w, (l, i) => (h - 1 - l) * w + i);
  const left = empty(w, h, (l, i) => i * w + l), right = empty(w, h, (l, i) => i * w + w - 1 - l);
  const cut = (lines: number, of: number) => Math.min(MOST * of, Math.max(0, lines - 1)) / of;       // one line stays
  const x = cut(left, w), y = cut(top, h), box = { x, y, w: round(1 - x - cut(right, w)), h: round(1 - y - cut(bottom, h)) };
  return box.w > .99 && box.h > .99 ? null : box;
}
const round = (n: number) => Math.round(n * 1e6) / 1e6;

const LOOKED_AT = 300;
/** The same for a picture that has loaded. */
export function marginsOf(image: HTMLImageElement): Box | null {
  if (image.naturalHeight > 2 * image.naturalWidth) return null;     // a part of a long picture, which has to stay as wide as the others
  const w = Math.min(LOOKED_AT, image.naturalWidth), h = Math.round((w * image.naturalHeight) / image.naturalWidth);
  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h;
  const on = canvas.getContext("2d", { willReadFrequently: true });
  if (!on || !w || !h) return null;
  on.drawImage(image, 0, 0, w, h);
  return margins(on.getImageData(0, 0, w, h).data, w, h);
}

/** Where a panel is on what is left of its page. */
export const inside = (box: Box, left: Box | null | undefined): Box =>
  (left ? { ...box, x: (box.x - left.x) / left.w, y: (box.y - left.y) / left.h, w: box.w / left.w, h: box.h / left.h } : box);
