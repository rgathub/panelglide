/** Choices remembered on this device. */
import type { Filter, Sort } from "./library";
import type { View } from "./steps";

export type Settings = {
  view: View; shelves: "slate" | "wood"; sort: Sort; descending: boolean; filters: Filter[]; /** Of the random order. */ seed: number; group: boolean;
  library: string; /** Whose filter and library these are, and their name. */ user: string; name: string;
};
const DEFAULTS: Settings = { view: "panels", shelves: "slate", sort: "title", descending: false, filters: [], seed: 0, group: false, library: "", user: "", name: "" };

function read(): Settings {
  try {
    const { filter, ...saved } = JSON.parse(localStorage.getItem("panelglide") ?? "{}");       // there was only one before
    return { ...DEFAULTS, ...(filter && { filters: [filter] }), ...saved };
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
