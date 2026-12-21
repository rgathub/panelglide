/** What the forms for details hold, and what they send. */
import type { Comic, Field, Values } from "./types";

/** Names chosen so far, and what is still in the box. */
export type Names = { list: string[]; text: string };
/** Numbers stay as typed, so that "1.0" can become "1.05". */
export type Draft = {
  title: string; authors: Names; series: string; series_index: string; publisher: string; year: string; genres: Names; description: string;
  roles: [string, string][];
};
export const FIELDS: Field[] = ["title", "authors", "series", "series_index", "publisher", "year", "genres", "description", "roles"];

/** What an author can have done, as the server names it and as it is shown. */
export const ROLES: [string, string][] = [["Writer", "Writer"], ["Penciller", "Pencils"], ["Inker", "Inks"], ["Colorist", "Colors"],
  ["Letterer", "Letters"], ["CoverArtist", "Cover"], ["Editor", "Editor"]];
const order = (role: string) => ROLES.findIndex(([r]) => r === role);

/** The roles with this one ticked or unticked, in the order of ROLES. */
export function toggled(roles: [string, string][], name: string, role: string): [string, string][] {
  const has = roles.some(([n, r]) => n === name && r === role);
  return has ? roles.filter(([n, r]) => !(n === name && r === role)) : [...roles, [name, role]];
}

const fold = (name: string) => name.toLowerCase();
/** Genres are told apart by commas. A name can have one in it. */
const COMMAS: Partial<Record<Field, boolean>> = { genres: true };

/** The names with what is in the box added, each once. */
export function all(field: Field, { list, text }: Names): string[] {
  const found = [...list];
  for (const part of COMMAS[field] ? text.split(",") : [text]) {
    const name = part.trim().replace(/\s+/g, " ");
    if (name && !found.some((n) => fold(n) === fold(name))) found.push(name);
  }
  return found;
}

const typed = (n: number | null) => (n === null ? "" : String(n));
const number = (text: string) => (text.trim() ? Number(text) : null);

export const draftOf = (v: Values): Draft => ({
  ...v, authors: { list: v.authors, text: "" }, genres: { list: v.genres, text: "" }, series_index: typed(v.series_index), year: typed(v.year),
});
export function valuesOf(d: Draft): Values {
  const authors = all("authors", d.authors);
  // Roles go with their author, and are kept in one order so that the same ones are no change
  const roles = d.roles.filter(([name]) => authors.includes(name)).sort((a, b) => order(a[1]) - order(b[1]));      // as the server keeps them
  return { ...d, authors, roles, genres: all("genres", d.genres), series_index: number(d.series_index), year: number(d.year) };
}

/** Only the fields that differ, so that nobody else's change to another field is undone. */
export function changes(before: Values, now: Values): Partial<Values> {
  return Object.fromEntries(FIELDS.filter((f) => JSON.stringify(before[f]) !== JSON.stringify(now[f])).map((f) => [f, now[f]]));
}

/** For several comics: null and "" leave a field as it is. */
export type How = "" | "add" | "remove" | "replace";
export type Several = {
  series: string | null; publisher: string | null; year: string | null; number: string | null;
  authors: Names & { how: How }; genres: Names & { how: How };
};
export const NOTHING: Several = {
  series: null, publisher: null, year: null, number: null, authors: { how: "", list: [], text: "" }, genres: { how: "", list: [], text: "" },
};

function applied(how: How, names: string[], now: string[]) {
  const has = (list: string[], name: string) => list.some((n) => fold(n) === fold(name));
  if (how === "replace") return names;
  return how === "remove" ? now.filter((n) => !has(names, n)) : [...now, ...names.filter((n) => !has(now, n))];
}

const some = (n: number) => `${n} ${n === 1 ? "comic" : "comics"}`;

/** What to send, and what it does in words. Says nothing when nothing changes. */
export function plan(comics: Comic[], d: Several) {
  const body: Record<string, unknown> = {}, says: string[] = [];
  const note = (what: string, changed: (c: Comic) => boolean) => {
    const n = comics.filter(changed).length;
    if (n) says.push(`${what} on ${some(n)}`);
  };
  const clean = (text: string) => text.trim().replace(/\s+/g, " ");
  if (d.series !== null) {
    const name = body.series = clean(d.series);
    note(name ? `Series becomes “${name}”` : "Series is removed", (c) => c.series_spelled !== name);
  }
  if (d.number !== null) {
    const first = number(d.number);
    const given = comics.flatMap((c, i) => ((d.series === null ? c.series : clean(d.series)) ? [(first ?? 0) + i] : []));      // a number is one in a series
    const without = comics.length - given.length;
    if (first !== null && given.length) {
      body.number_from = first;
      says.push((given.length === 1 ? `Number becomes ${given[0]}` : `Numbers become ${given[0]} to ${given.at(-1)}, in the order below`)
        + (without ? `, but not on ${some(without)} without a series` : ""));
    }
  }
  if (d.publisher !== null) {
    const name = body.publisher = clean(d.publisher);
    note(name ? `Publisher becomes “${name}”` : "Publisher is removed", (c) => c.publisher !== name);
  }
  if (d.year !== null) {
    const year = body.year = number(d.year);
    note(year === null ? "Year is removed" : `Year becomes ${year}`, (c) => c.year !== year);
  }
  for (const field of ["authors", "genres"] as const) {
    const { how } = d[field], names = all(field, d[field]);
    if (!how || (how !== "replace" && !names.length)) continue;
    body[field] = { how, names };
    const named = `“${names.join(", ")}”`, what = field === "authors" ? "Authors" : "Genres";
    note(how !== "replace" ? `${what}: ${named} ${how === "add" ? "added" : "removed"}` : names.length ? `${what} become ${named}` : `All ${field} are removed`, (c) => JSON.stringify(applied(how, names, c[field])) !== JSON.stringify(c[field]));
  }
  return { body, says };
}

/** The comics to edit together. Kept for this tab, so that loading the page again does not lose them. */
export type Chosen = { ids: string[]; /** Where they were chosen. */ from: string };
const KEY = "panelglide-edit";
let chosen: Chosen | null = null;
export function choose(ids: string[], from = location.hash) {
  chosen = { ids, from };
  try { sessionStorage.setItem(KEY, JSON.stringify(chosen)); } catch { /* kept until the page is closed */ }
  location.hash = "#/edit";
}
export function chosenComics(): Chosen | null {
  try { chosen ??= JSON.parse(sessionStorage.getItem(KEY) ?? "null"); } catch { /* none */ }
  return chosen;
}
