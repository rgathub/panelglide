/** One's own columns of Calibre, and saved filters. */
import { t } from "./i18n";
import { compare, type Filter, filterComics, isFilter, ownOf, type Sort, sortComics, SORTS } from "./library";
import type { Comic, Own, SavedFilter } from "./types";

type One = Own extends (infer T)[] | infer U ? T | U : never;
export const ownFilter = (name: string, value: One): Filter => ({ kind: "own", value: JSON.stringify([name, value]) });
/** "Read: yes" */
export const ownName = (value: string) => {
  const own = ownOf(value);
  return own ? `${own[0]}: ${shown(own[1])}` : t("Unknown");
};
/** For the screen. `said` is also what a value is found by. */
const shown = (value: unknown) => (value === true ? t("yes") : value === false ? t("no") : said(value));
export const said = (value: unknown) => (value === true ? "yes" : value === false ? "no" : String(value));

const order = (a: One, b: One) => (typeof a === "number" && typeof b === "number" ? a - b : typeof a === "boolean" ? Number(b) - Number(a) : compare(String(a), String(b)));
/** Each column that these comics have, with its values. */
export function columnsOf(list: Comic[]): [string, One[]][] {
  const found = new Map<string, Set<One>>();
  for (const c of list) for (const [name, value] of Object.entries(c.own ?? {})) {
    const values = found.get(name) ?? new Set<One>();
    for (const v of Array.isArray(value) ? value : [value]) values.add(v);
    found.set(name, values);
  }
  return [...found].map(([name, values]): [string, One[]] => [name, [...values].sort(order)]).sort(([a], [b]) => compare(a, b));
}

export type Shown = { filters: Filter[]; sort: Sort; descending: boolean; group: boolean };
/** What a saved filter shows here. Another version of the app can have saved something that this one does not know. */
export const viewOf = ({ filters, sort, descending, grouped }: SavedFilter["view"]): Shown =>
  ({ filters: filters.filter(isFilter), sort: sort in SORTS ? sort as Sort : "title", descending, group: grouped });

const FEW = 20;
/** The titles for its shelf on Home. In a random order they are others each day. */
export function shelfOf(list: Comic[], view: SavedFilter["view"], admin: boolean, today = new Date()): Comic[] {
  const { filters, sort, descending } = viewOf(view);
  const found = filterComics(list.filter((c) => !c.missing), admin ? filters : filters.filter((f) => f.kind !== "tag"));
  return sortComics(found, sort, descending, today.getFullYear() * 366 + today.getMonth() * 31 + today.getDate()).slice(0, FEW);
}
