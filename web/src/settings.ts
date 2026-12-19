/** Choices remembered on this device. */
import type { Filter, Sort } from "./library";
import type { View } from "./steps";

export type Settings = {
  view: View; shelves: "slate" | "wood"; sort: Sort; descending: boolean; filter: Filter | null; group: boolean;
  library: string; /** Whose filter and library these are, and their name. */ user: string; name: string;
};
const DEFAULTS: Settings = { view: "panels", shelves: "slate", sort: "title", descending: false, filter: null, group: false, library: "", user: "", name: "" };

function read(): Settings {
  try {
    return { ...DEFAULTS, ...JSON.parse(localStorage.getItem("panelglide") ?? "{}") };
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
