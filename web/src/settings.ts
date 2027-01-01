/** Choices remembered on this device. Some go with the account too, see travel.ts. */
import { t } from "./i18n";
import type { Filter, Sort } from "./library";
import { LOOK_NAMES, LOOKS, type Own, shades } from "./looks";
import type { View } from "./steps";
import type { Travels } from "./travel";

/** How a comic opens: "two" shows two pages side by side where there is room, else one. "scroll" has the pages below each other. */
export type Opening = View | "two" | "scroll" | "width" | "columns";
/** For comics, which have no "width" and no "columns": those are for magazines, which have no panels. */
export const OPENINGS: Record<Exclude<Opening, "width" | "columns">, string> = { panels: t("Panels"), full: t("Full pages"), two: t("Two pages"), scroll: t("Scroll") };
export const MAGAZINES: Record<Exclude<Opening, "panels" | "columns">, string> = { width: t("Page width"), full: t("Full pages"), two: t("Two pages"), scroll: t("Scroll") };
/** Strips have no other: one is as wide as the screen already, and never has another beside it. */
export type OpenStrips = "panels" | "scroll";
/** The text of a strip is small on an upright phone, where a panel fills the width. */
export const openStrips = (): OpenStrips => settings.strips ?? (innerWidth < 640 && innerHeight > innerWidth ? "panels" : "scroll");
/** The steps for covers: the middle one is the usual size. The factors are in style.css too. */
export const COVER_SIZES = [0.65, 0.8, 1, 1.3, 1.65];
/** Steps for the text of books, in pixels. */
export const TEXT_SIZES = [14, 16, 18, 20, 22, 25, 28, 32, 38];
/** The fonts for books. The first two are of the device and of the app, the others come with the app and load when chosen. */
export const FONTS = { serif: t("Serif"), sans: t("Sans serif"), literata: "Literata", lora: "Lora", atkinson: "Atkinson Hyperlegible", dyslexic: "OpenDyslexic" };
export type BookLook = {
  /** A place in TEXT_SIZES. */ size: number; font: keyof typeof FONTS; align: "start" | "justify"; lines: "tight" | "normal" | "loose"; margins: "narrow" | "normal" | "wide";
  paper: "light" | "sepia" | "dark"; flow: "pages" | "scroll";
};
const MOST_SHIFTED = 200;
export const DARKEST = 80;

export type Settings = {
  /** Of the app, or nothing for that of the browser. */ language: string;
  book: BookLook;
  /** Asks whether to start over after a long time. */ ask: boolean; /** How much darker pages are, up to DARKEST percent. */ dim: number; /** How dark it is around the panel, in percent. */ around: number; /** How fast auto-read goes, from SLOWEST to FASTEST. */ speed: number; /** Cuts empty margins off the pages of comics. */ trim: boolean;
  view: keyof typeof OPENINGS; /** How magazines open. */ magazines: keyof typeof MAGAZINES; /** Those that would open in page width go down their columns instead, where these were found. */ columns: boolean; /** The same for comic strips, once it was chosen. See `openStrips`. */ strips?: OpenStrips; /** A place in COVER_SIZES. */ covers: number; /** Comics whose pages pair up another way, see `spreads`. */ shifted: Record<string, number[]>; /** The look: a key of LOOK_NAMES, or the id of one in `looks`. */ shelves: string; /** Changes with the device between `day` and `night` instead. */ follow: boolean; day: string; night: string; /** Those this person made. */ looks: Record<string, Own>; sort: Sort; descending: boolean; filters: Filter[]; /** Of the random order. */ seed: number; group: boolean;
  /** Has settings of its own, whatever the account has. */ apart: boolean; /** What the account had when this device last heard of it. */ base?: Travels;
  library: string; /** Whose filter and library these are, and their name. */ user: string; name: string;
};
export const DEFAULTS: Settings = { language: "", book: { size: 3, font: "serif", align: "start", lines: "normal", margins: "normal", paper: "dark", flow: "pages" }, ask: true, dim: 0, around: 85, speed: 1, trim: false, view: "panels", magazines: "width", columns: true, covers: 2, shifted: {}, shelves: "slate", follow: false, day: "daylight", night: "slate", looks: {}, sort: "title", descending: false, filters: [], seed: 0, group: false, apart: false, library: "", user: "", name: "" };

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

const night = matchMedia("(prefers-color-scheme: dark)");
/** The look to show now. One that was deleted meanwhile, or is of a newer version, is Slate. */
export function lookNow({ shelves, follow, day, night: dark, looks }: Pick<Settings, "shelves" | "follow" | "day" | "night" | "looks">, isNight: boolean) {
  const look = !follow ? shelves : isNight ? dark : day;
  return Object.hasOwn(LOOK_NAMES, look) || Object.hasOwn(looks, look) ? look : "slate";
}

let worn: string[] = [], trying: Own | undefined;
/** Shows a look while someone is making it, whatever else happens. Nothing ends that. */
export function tryOn(look?: Own) {
  trying = look;
  wear();
}
/** Puts on the chosen look. */
export function wear() {
  const look = lookNow(settings, night.matches), body = document.body, colors = trying ?? settings.looks[look] ?? (LOOKS as Record<string, (typeof LOOKS)["daylight"]>)[look];
  const all: Record<string, string> = colors ? shades(colors) : {};
  for (const name of worn) body.style.removeProperty(name);
  worn = Object.keys(all);
  for (const name of worn) body.style.setProperty(name, all[name]!);
  body.dataset.shelves = colors ? "slate" : look;
  body.toggleAttribute("data-light", all["color-scheme"] === "light");
  document.documentElement.style.colorScheme = all["color-scheme"] ?? "";       // the scroll bar of the page
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", all["--frame"] ?? (look === "wood" ? "#1f1711" : "#1b1f26"));
}
night.addEventListener("change", () => wear());
