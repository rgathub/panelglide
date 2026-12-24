/** Choices remembered on this device. */
import type { Filter, Sort } from "./library";
import type { View } from "./steps";

/** How a comic opens: "two" shows two pages side by side where there is room, else one. "scroll" has the pages below each other. */
export type Opening = View | "two" | "scroll";
/** Strips have no other: one is as wide as the screen already, and never has another beside it. */
export type OpenStrips = "panels" | "scroll";
/** The text of a strip is small on an upright phone, where a panel fills the width. */
export const openStrips = (): OpenStrips => settings.strips ?? (innerWidth < 640 && innerHeight > innerWidth ? "panels" : "scroll");
/** The steps for covers: the middle one is the usual size. The factors are in style.css too. */
export const COVER_SIZES = [0.65, 0.8, 1, 1.3, 1.65];
/** Steps for the text of books, in pixels. */
export const TEXT_SIZES = [14, 16, 18, 20, 22, 25, 28, 32, 38];
/** The fonts for books. The first two are of the device and of the app, the others come with the app and load when chosen. */
export const FONTS = { serif: "Serif", sans: "Sans serif", literata: "Literata", lora: "Lora", atkinson: "Atkinson Hyperlegible", dyslexic: "OpenDyslexic" };
/** How books look on this device. */
export type BookLook = {
  /** A place in TEXT_SIZES. */ size: number; font: keyof typeof FONTS; align: "start" | "justify"; lines: "tight" | "normal" | "loose"; margins: "narrow" | "normal" | "wide";
  paper: "light" | "sepia" | "dark"; flow: "pages" | "scroll";
};
const MOST_SHIFTED = 200;

export type Settings = {
  book: BookLook;
  view: Opening; /** The same for comic strips, once it was chosen. See `openStrips`. */ strips?: OpenStrips; /** A place in COVER_SIZES. */ covers: number; /** Comics whose pages pair up another way, see `spreads`. */ shifted: Record<string, number[]>; shelves: "slate" | "wood"; sort: Sort; descending: boolean; filters: Filter[]; /** Of the random order. */ seed: number; group: boolean;
  library: string; /** Whose filter and library these are, and their name. */ user: string; name: string;
};
const DEFAULTS: Settings = { book: { size: 3, font: "serif", align: "start", lines: "normal", margins: "normal", paper: "dark", flow: "pages" }, view: "panels", covers: 2, shifted: {}, shelves: "slate", sort: "title", descending: false, filters: [], seed: 0, group: false, library: "", user: "", name: "" };

function read(): Settings {
  try {
    const { filter, ...saved } = JSON.parse(localStorage.getItem("panelglide") ?? "{}");       // there was only one before
    return { ...DEFAULTS, ...(filter && { filters: [filter] }), ...saved, book: { ...DEFAULTS.book, ...saved.book } };
  } catch {
    return DEFAULTS;
  }
}
export let settings = read();

export function remember(change: Partial<Settings>) {
  settings = { ...settings, ...change };
  try {
    localStorage.setItem("panelglide", JSON.stringify(settings));
  } catch { /* private windows may refuse; the choice then lasts until the page is closed */ }
}

export function rememberShifted(comic: string, starts: number[]) {
  const { [comic]: _, ...rest } = settings.shifted;
  remember({ shifted: Object.fromEntries([...Object.entries(rest), ...(starts.length ? [[comic, starts] as const] : [])].slice(-MOST_SHIFTED)) });
}

/** Shows covers in the size chosen on this device. */
export const sizeCovers = () => { document.documentElement.dataset.covers = String(settings.covers); };
