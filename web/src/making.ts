/** Draws a cover from a page or a panel of the comic, its title and a colour. */
import { t } from "./i18n";
import { UNSPACED } from "./library";
import type { Box } from "./types";

export const WIDTH = 1200, HEIGHT = 1800;
export type Style = "picture" | "band" | "framed" | "title";
export const STYLES: [Style, string][] = [["band", t("Title band")], ["framed", t("Framed")], ["picture", t("Picture only")], ["title", t("Title only")]];
type Size = { w: number; h: number };
/** What is in the middle of the frame, as a part of the picture. At a zoom of 1 the picture just fills the frame. */
export type View = { x: number; y: number; zoom: number };
export const MIDDLE: View = { x: 0.5, y: 0.5, zoom: 1 }, LARGEST = 4;

/** Where the picture goes. */
export function frameOf(style: Style): Box | null {
  if (style === "title") return null;
  return style === "picture" ? { x: 0, y: 0, w: WIDTH, h: HEIGHT } : style === "band" ? { x: 0, y: 0, w: WIDTH, h: 1260 } : { x: 80, y: 450, w: WIDTH - 160, h: 1130 };
}

/** The zoom at which all of the picture shows. */
export const smallest = (picture: Size, frame: Size) =>
  Math.min(frame.w / picture.w, frame.h / picture.h) / Math.max(frame.w / picture.w, frame.h / picture.h);

/** Where the whole picture is, from the corner of the frame. */
export function placed(picture: Size, frame: Size, view: View): Box {
  const scale = Math.max(frame.w / picture.w, frame.h / picture.h) * view.zoom, w = picture.w * scale, h = picture.h * scale;
  const along = (size: number, room: number, at: number) => (size <= room ? (room - size) / 2 : Math.min(0, Math.max(room - size, room / 2 - at * size)) + 0);
  return { x: along(w, frame.w, view.x), y: along(h, frame.h, view.y), w, h };
}

/** The same view, without what is past an edge. */
export function settled(picture: Size, frame: Size, view: View): View {
  const at = placed(picture, frame, view);
  return { x: (frame.w / 2 - at.x) / at.w, y: (frame.h / 2 - at.y) / at.h, zoom: view.zoom };
}

export function moved(picture: Size, frame: Size, view: View, right: number, down: number): View {
  const at = placed(picture, frame, view), from = settled(picture, frame, view);
  return settled(picture, frame, { ...from, x: from.x - right / at.w, y: from.y - down / at.h });
}

const SPARE = ["#1b1f26", "#7a2f28", "#24506b", "#e9dfc8"];
const parts = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16)) as [number, number, number];
const apart = (a: string, b: string) => Math.hypot(...parts(a).map((v, i) => v - parts(b)[i]!));

/** Four colours of these pixels (red, green, blue, alpha), the strongest first. */
export function palette(pixels: Uint8ClampedArray): string[] {
  const bins = new Map<number, [number, number, number, number]>();
  for (let i = 0; i < pixels.length; i += 4) {
    const [r, g, b] = [pixels[i]!, pixels[i + 1]!, pixels[i + 2]!], key = ((r >> 5) << 6) | ((g >> 5) << 3) | (b >> 5), bin = bins.get(key);
    if (bin) { bin[0] += 1; bin[1] += r; bin[2] += g; bin[3] += b; } else bins.set(key, [1, r, g, b]);
  }
  const ranked = [...bins.values()].map(([n, ...sums]) => {
    const rgb = sums.map((v) => Math.round(v / n)), strong = (Math.max(...rgb) - Math.min(...rgb)) / 255;
    return { weight: n * (0.1 + strong), hex: `#${rgb.map((v) => v.toString(16).padStart(2, "0")).join("")}` };
  }).sort((a, b) => b.weight - a.weight);
  const found: string[] = [];
  for (const hex of [...ranked.map((c) => c.hex), ...SPARE]) {
    if (found.length < 4 && found.every((other) => apart(hex, other) > 70)) found.push(hex);
  }
  for (const hex of SPARE) if (found.length < 4 && !found.includes(hex)) found.push(hex);
  return found;
}

/** Black or white, whichever is easier to read on this colour. */
export function inkOn(ground: string) {
  const light = parts(ground).map((v) => v / 255).map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)).reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i]!, 0);
  return 1.05 / (light + 0.05) >= (light + 0.05) / 0.05 ? "#ffffff" : "#000000";
}

const LINE = 1.1;
type Measure = (text: string, size: number) => number;

const SPACELESS = new RegExp(`[${UNSPACED}]`, "u"), OPENS = /[\p{Ps}\p{Pi}]$/u, LETTER = /[\p{L}\p{N}]/u;
// They stay with the letter before them
const SMALL = /^[ぁぃぅぇぉっゃゅょゎゕゖァィゥェォッャュョヮヵヶー々ゝゞヽヾ]/;
// Older browsers cannot tell, and then every character is one
const segments = (text: string, by: "word" | "grapheme") => !("Segmenter" in Intl) ? [...text] : [...new Intl.Segmenter(undefined, { granularity: by }).segment(text)].map((s) => s.segment);

/** The parts of a word that can each be on another line: it has several only in a script without spaces. */
function pieces(word: string): string[] {
  if (!SPACELESS.test(word)) return [word];
  const found: string[] = [];
  for (const next of segments(word, "word")) {
    const last = found.at(-1);
    // A bracket stays with what it opens, and other signs with what is before them
    const apart = last && !OPENS.test(last) && !SMALL.test(next) && (LETTER.test(next) || OPENS.test(next)) && (SPACELESS.test(last) || SPACELESS.test(next));
    if (last === undefined || apart) found.push(next);
    else found[found.length - 1] = last + next;
  }
  return found;
}

const RIGHT = "\\p{Script=Arabic}\\p{Script=Hebrew}\\p{Script=Syriac}\\p{Script=Thaana}\\p{Script=Nko}";
const FROM_RIGHT = new RegExp(`^\\P{L}*(?=\\p{L})[${RIGHT}]`, "u");
/** Its first letter is of a script that is written from right to left. */
export const fromRight = (text: string) => FROM_RIGHT.test(text);

/** The text in lines of this width. With `cut`, words that are too long are broken. */
function wrapped(text: string, width: number, size: number, measure: Measure, cut: boolean): string[] | null {
  const lines: string[] = [];
  let line = "";
  const words = text.split(/\s+/).filter(Boolean).flatMap((w) => pieces(w).map((piece, i) => ({ word: piece, space: i ? "" : " " })));
  for (const { word, space } of words) {
    const longer = line ? line + space + word : word;
    if (measure(longer, size) <= width) { line = longer; continue; }
    if (line) lines.push(line);
    line = word;
    if (measure(word, size) <= width) continue;
    if (!cut) return null;
    line = "";
    for (const letter of segments(word, "grapheme")) {
      if (line && measure(line + letter, size) > width) { lines.push(line); line = ""; }
      line += letter;
    }
  }
  return line ? [...lines, line] : lines;
}

/** The text at the first of these sizes at which it fits. If it fits at none, the end is left out. */
export function fitted(text: string, room: Size, sizes: number[], measure: Measure): { size: number; lines: string[] } {
  for (const size of sizes) {
    const lines = wrapped(text, room.w, size, measure, false);
    if (lines && lines.length * size * LINE <= room.h) return { size, lines };
  }
  const size = sizes.at(-1)!, most = Math.max(1, Math.floor(room.h / (size * LINE))), all = wrapped(text, room.w, size, measure, true)!;
  if (all.length <= most) return { size, lines: all };
  const lines = all.slice(0, most), last = segments(lines.pop()!, "grapheme");
  while (last.length && measure(`${last.join("").trimEnd()}…`, size) > room.w) last.pop();
  return { size, lines: [...lines, `${last.join("").trimEnd()}…`] };
}

export type Design = { style: Style; title: string; number: string; author: string; ground: string; view: View };
/** A picture, and the part of it to use, in its own pixels. */
export type Art = { image: HTMLImageElement; part: Box };

const font = (size: number) => `600 ${size}px Barlow, system-ui, sans-serif`;
const sizes = (from: number, to: number) => Array.from({ length: Math.floor((from - to) / 8) + 1 }, (_, i) => from - i * 8);

/** Draws it, in the size of a finished cover. */
export function drawCover(canvas: HTMLCanvasElement, art: Art | null, { style, title, number, author, ground, view }: Design) {
  const c = canvas.getContext("2d")!, frame = frameOf(style), ink = inkOn(ground), SIDE = 80, room = WIDTH - 2 * SIDE;
  if (canvas.width !== WIDTH || canvas.height !== HEIGHT) { canvas.width = WIDTH; canvas.height = HEIGHT; }
  c.fillStyle = ground;
  c.fillRect(0, 0, WIDTH, HEIGHT);
  if (frame && art) {
    const at = placed(art.part, frame, view);
    c.save();
    c.beginPath(); c.rect(frame.x, frame.y, frame.w, frame.h); c.clip();
    c.imageSmoothingQuality = "high";
    c.drawImage(art.image, art.part.x, art.part.y, art.part.w, art.part.h, frame.x + at.x, frame.y + at.y, at.w, at.h);
    c.restore();
  }
  if (style === "framed" && frame) { c.strokeStyle = ink; c.lineWidth = 6; c.strokeRect(frame.x, frame.y, frame.w, frame.h); }
  if (style === "picture") return;
  c.fillStyle = ink;
  c.textBaseline = "alphabetic";
  const measure: Measure = (text, size) => { c.font = font(size); return c.measureText(text).width; };
  const [top, high, largest] = style === "band" ? [1310, 310, 170] : style === "framed" ? [70, 340, 190] : [130, 1250, 300];
  // Arabic and Hebrew begin at the right, so the whole cover does
  const turned = fromRight(title.trim() ? title : author), start = turned ? WIDTH - SIDE : SIDE, end = WIDTH - start;
  const write = (text: string, x: number, y: number, rtl: boolean, most?: number) => {
    c.textAlign = x === SIDE ? "left" : "right";
    c.direction = rtl ? "rtl" : "ltr";
    c.fillText(text, x, y, most);
  };
  const { size, lines } = fitted(title, { w: room, h: high }, sizes(largest, 64), measure);
  c.font = font(size);
  lines.forEach((line, i) => write(line, start, top + size * 0.85 + i * size * LINE, turned));
  const foot = 1715, mark = number.trim() && `#${number.trim()}`, wide = mark ? Math.min(measure(mark, 60), room / 3) : 0;
  if (mark) { c.font = font(60); write(mark, end, foot, false, room / 3); }
  const [by] = fitted(author, { w: room - wide - (wide && 40), h: 60 }, [52], measure).lines;
  if (by) { c.font = font(52); write(by, start, foot, fromRight(by)); }
}
