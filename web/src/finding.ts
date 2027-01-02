/** One's own columns of Calibre, and saved filters. */
import { t } from "./i18n";
import { compare, type Filter, countNames, filterComics, fold, groupsOf, isFilter, ownOf, sameFilter, type Sort, sortComics, SORTS } from "./library";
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

/** What a collection with these rules has now, in the order on the screen. A random one is another each day.
 * With a rule that cannot be used here it has nothing: without that rule it would show too much. */
export function filled(list: Comic[], view: SavedFilter["view"], admin: boolean, today = new Date()): { comics: Comic[]; usable: boolean } {
  const { filters, sort, descending, group } = viewOf(view);
  if (!filters.length || filters.length < view.filters.length || !admin && filters.some((f) => f.kind === "tag")) return { comics: [], usable: false };
  const gone = filters.some((f) => f.kind === "show" && f.value === "missing");
  const comics = sortComics(filterComics(gone ? list : list.filter((c) => !c.missing), filters), sort, descending, seedOf(today));
  return { comics: group ? groupsOf(comics, sort, descending).flatMap((g) => g.comics) : comics, usable: true };
}
/** For a random order that stays for the day. */
export const seedOf = (day = new Date()) => day.getFullYear() * 366 + day.getMonth() * 31 + day.getDate();

/** What is shown, as the server keeps it. */
export const sent = ({ filters, sort, descending, group }: Shown): SavedFilter["view"] => ({ filters, sort, descending, grouped: group });

const FEW = 20;
/** The titles for its shelf on Home. */
export const shelfOf = (list: Comic[], view: SavedFilter["view"], admin: boolean, today?: Date) => filled(list, view, admin, today).comics.slice(0, FEW);

export type Offer = { kind: "publisher" | "genre"; value: string; count: number };
const ENOUGH = 10, OFFERS = 6;
/** What its collection is called. */
export const nameOf = (value: string) => value.trim().replace(/\s+/g, " ").slice(0, 100).trim();
/** Collections to make with one click: the largest publishers and genres, as many of each where there are.
 * Not what there is already, by the rules of those that fill themselves and the names of all. */
export function offers(list: Comic[], rules: SavedFilter["view"][] = [], names: string[] = []): Offer[] {
  const here = list.filter((c) => !c.missing), published = new Map<string, number>();
  for (const { publisher } of here) if (publisher) published.set(publisher, (published.get(publisher) ?? 0) + 1);
  const alone = rules.filter((r) => r.filters.length === 1).map((r) => r.filters[0] as Filter), taken = new Set(names.map(fold));
  const fresh = (kind: Offer["kind"], value: string) => !taken.has(fold(nameOf(value))) && !alone.some((f) => sameFilter(f, { kind, value }));
  const largest = (kind: Offer["kind"], counts: [string, number][]) =>
    counts.filter(([value, count]) => value && count >= ENOUGH && fresh(kind, value)).sort(([a, n], [b, m]) => m - n || compare(a, b)).map(([value, count]): Offer => ({ kind, value, count }));
  const publishers = largest("publisher", [...published]), genres = largest("genre", countNames(here, "genres")), half = OFFERS / 2;
  return [...publishers.slice(0, Math.max(half, OFFERS - genres.length)), ...genres.slice(0, Math.max(half, OFFERS - publishers.length))]
    .sort((a, b) => b.count - a.count || Number(a.kind === "genre") - Number(b.kind === "genre"));
}
