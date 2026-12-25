/** What a match brings into the form: only the fields that were ticked. */
import { type Draft, draftOf, valuesOf } from "./edit";
import type { Field, Provider, Result } from "./types";

/** Comic Vine and Metron know only comics. */
export const providersFor = (book: boolean, all: Provider[]) => (book ? all.filter((p) => p.id === "google") : all);

/** In the order they are shown. Roles come with authors. */
export const MATCHED: Field[] = ["title", "authors", "series", "series_index", "publisher", "year", "genres", "description", "characters", "teams", "arcs", "language", "isbn"];

const NUMBERED = "(?:#|(?:volume|vol|v|book|band|tome|tomo|issue|part|chapter|ch)(?:\\b\\.?|(?=\\d)))\\s*#?(?:\\d+(?:\\.\\d+)?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\\b";
const BOUND = "(?:tpb|hc|sc|gn|ogn|hardcover|softcover|paperback|trade paperback|graphic novel)";
const ONLY = new RegExp(`^(?:${BOUND}|(?:${BOUND}[\\s,:-]*)?${NUMBERED}|${BOUND}\\s*\\d+)$`, "i"), STARTS = new RegExp(`^${NUMBERED}`, "i");

/** Whether a title only says which volume or binding it is, such as "TPB" or "Vol. 2". */
export const emptyTitle = (title: string) => ONLY.test(title.trim());

const words = (s: string) => ` ${s.toLowerCase().split(/[^\p{L}\p{N}]+/u).filter(Boolean).join(" ")} `;

/** What to search for: a title that is only a number, or starts with one, says little without its series. */
export function searchFor(title: string, series: string): string {
  const t = title.trim(), s = series.trim();
  const little = STARTS.test(t) || emptyTitle(t) || /^\d+$/.test(t);
  return s && little && !words(t).includes(words(s)) ? `${s} ${t}` : t;
}

const empty = (v: unknown) => v === null || v === "" || (Array.isArray(v) && !v.length);

/** The fields where the result found something other than the form has now. */
export function differing(draft: Draft, result: Result): Field[] {
  const now = valuesOf(draft);
  return MATCHED.filter((f) => !empty(result[f]) && JSON.stringify(now[f]) !== JSON.stringify(result[f]));
}

/** The draft with the ticked fields from the result. A number needs its series, and authors bring what each did. */
export function apply(draft: Draft, result: Result, ticked: Field[]): Draft {
  const fields = new Set(ticked);
  if (fields.has("series_index") && result.series) fields.add("series");
  if (fields.has("authors")) fields.add("roles");
  const found = draftOf({ ...valuesOf(draft), ...result });
  return { ...draft, ...Object.fromEntries([...fields].map((f) => [f, found[f]])) };
}
