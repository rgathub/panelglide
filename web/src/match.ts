/** What a match brings into the form: only the fields that were ticked. */
import { type Draft, draftOf, valuesOf } from "./edit";
import type { Field, Result } from "./types";

/** In the order they are shown. Roles come with authors. */
export const MATCHED: Field[] = ["title", "authors", "series", "series_index", "publisher", "year", "genres", "description"];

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
