/** What the forms for details hold, and what they send. */
import { t } from "./i18n";
import type { Field, Values } from "./types";

/** Names chosen so far, and what is still in the box. */
export type Names = { list: string[]; text: string };
/** Numbers stay as typed, so that "1.0" can become "1.05". */
export type Draft = {
  title: string; authors: Names; series: string; series_index: string; publisher: string; year: string; genres: Names; labels: Names; description: string;
  roles: [string, string][];
  characters: Names; teams: Names; arcs: Names; language: string; isbn: string;
};
const FIELDS: Field[] = ["title", "authors", "series", "series_index", "publisher", "year", "genres", "labels", "description", "roles", "characters", "teams", "arcs", "language", "isbn"];
/** Fields that hold names. */
export const LISTS = ["authors", "genres", "labels", "characters", "teams", "arcs"] as const;
export type ListField = (typeof LISTS)[number];
export const isList = (f: Field): f is ListField => (LISTS as readonly Field[]).includes(f);

/** What an author can have done, as the server names it and as it is shown. */
export const ROLES: [string, string][] = [["Writer", t("Writer")], ["Penciller", t("Pencils")], ["Inker", t("Inks")], ["Colorist", t("Colors")],
  ["Letterer", t("Letters")], ["CoverArtist", t("Cover")], ["Editor", t("Editor")]];
const order = (role: string) => ROLES.findIndex(([r]) => r === role);

/** The roles with this one ticked or unticked, in the order of ROLES. */
export function toggled(roles: [string, string][], name: string, role: string): [string, string][] {
  const has = roles.some(([n, r]) => n === name && r === role);
  return has ? roles.filter(([n, r]) => !(n === name && r === role)) : [...roles, [name, role]];
}

const fold = (name: string) => name.toLowerCase();
/** These are told apart by commas. The name of an author can have one in it. */
export const COMMAS: Partial<Record<Field, boolean>> = { genres: true, labels: true, characters: true, teams: true, arcs: true };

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
  ...v, ...Object.fromEntries(LISTS.map((f) => [f, { list: v[f], text: "" }])) as Record<ListField, Names>, series_index: typed(v.series_index), year: typed(v.year),
});
export function valuesOf(d: Draft): Values {
  const authors = all("authors", d.authors);
  // Roles go with their author, and are kept in one order so that the same ones are no change
  const roles: [string, string][] = [];
  for (const [name, role] of d.roles) {
    const author = authors.find((a) => fold(a) === fold(name));       // spelled as the author is
    if (author !== undefined && !roles.some(([n, r]) => n === author && r === role)) roles.push([author, role]);
  }
  roles.sort((a, b) => order(a[1]) - order(b[1]));      // as the server keeps them
  return { ...d, authors, roles, genres: all("genres", d.genres), labels: all("labels", d.labels), characters: all("characters", d.characters), teams: all("teams", d.teams), arcs: all("arcs", d.arcs), isbn: d.isbn.trim(), series_index: number(d.series_index), year: number(d.year) };
}

/** Only the fields that differ, so that nobody else's change to another field is undone. */
export function changes(before: Values, now: Values): Partial<Values> {
  return Object.fromEntries(FIELDS.filter((f) => JSON.stringify(before[f]) !== JSON.stringify(now[f])).map((f) => [f, now[f]]));
}

/** The comics to edit together. Kept for this tab, so that loading the page again does not lose them. */
type Chosen = { ids: string[]; /** Where they were chosen. */ from: string };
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
