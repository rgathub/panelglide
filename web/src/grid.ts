/** Several comics as rows of a grid: what each cell holds, and what is sent. */
import { t } from "./i18n";
import type { Comic } from "./types";

/** A row as typed: numbers stay text, names are told apart by commas. One with a comma in it is in quotes, as in CSV. */
export type Row = { id: string; title: string; series: string; series_index: string; year: string; publisher: string; authors: string; genres: string; labels: string; characters: string; teams: string; arcs: string; language: string };
export type Column = Exclude<keyof Row, "id">;
export const COLUMNS: [Column, string][] = [["title", t("Title")], ["series", t("Series", { count: 1 })], ["series_index", t("Number")], ["year", t("Year")],
  ["publisher", t("Publisher")], ["authors", t("Authors")], ["genres", t("Genres")], ["labels", t("Tags")],
  ["characters", t("Characters")], ["teams", t("Teams")], ["arcs", t("Story arcs")], ["language", t("Language")]];
export const LISTS = new Set<Column>(["authors", "genres", "labels", "characters", "teams", "arcs"]);
export type How = "replace" | "add" | "remove";

const typed = (n: number | null) => (n === null ? "" : String(n));
const fold = (s: string) => s.toLowerCase();
/** The names in a cell, each once. */
export function namesIn(text: string) {
  const found: string[] = [];
  for (const [, quoted, bare] of text.matchAll(/\s*(?:"((?:[^"]|"")*)"\s*(?=,|$)|([^,]*))(?:,|$)/g)) {
    const name = (quoted?.replaceAll('""', '"') ?? bare ?? "").trim().replace(/\s+/g, " ");
    if (name && !found.some((n) => fold(n) === fold(name))) found.push(name);
  }
  return found;
}

const quoted = (name: string) => (name.includes(",") || name.startsWith('"') ? `"${name.replaceAll('"', '""')}"` : name);
export const namesAs = (names: string[]) => names.map(quoted).join(", ");

export const rowOf = (c: Comic): Row => ({
  id: c.id, title: c.title, series: c.series_spelled, series_index: typed(c.series_index), year: typed(c.year), publisher: c.publisher,
  authors: namesAs(c.authors), genres: namesAs(c.genres), labels: namesAs(c.labels ?? []),
  characters: namesAs(c.characters ?? []), teams: namesAs(c.teams ?? []), arcs: namesAs(c.arcs ?? []), language: c.language ?? "",
});

/** What a cell means to the server. */
function value(column: Column, text: string): unknown {
  if (LISTS.has(column)) return namesIn(text);
  if (column === "series_index" || column === "year") {
    if (!text.trim()) return null;
    const n = Number(text);
    return Number.isFinite(n) ? n : text;      // as typed, so the server refuses it and the cell is marked
  }
  return text.trim().replace(/\s+/g, " ");
}

/** Only the rows that changed, each with only its changed fields. */
export function rowsToSave(before: Row[], now: Row[]) {
  const was = new Map(before.map((r) => [r.id, r]));
  return now.flatMap((row) => {
    const old = was.get(row.id);
    if (!old) return [];
    const changed = Object.fromEntries(COLUMNS.flatMap(([c]) => {
      const v = value(c, row[c]);
      return JSON.stringify(v) === JSON.stringify(value(c, old[c])) ? [] : [[c, v]];
    }));
    return Object.keys(changed).length ? [{ id: row.id, ...changed }] : [];
  });
}

/** One value for a column on every row; for names, added to or removed from each. */
export function applyAll(rows: Row[], column: Column, text: string, how: How = "replace"): Row[] {
  const names = namesIn(text), has = (list: string[], name: string) => list.some((n) => fold(n) === fold(name));
  return rows.map((row) => {
    if (!LISTS.has(column) || how === "replace") return { ...row, [column]: LISTS.has(column) ? namesAs(names) : text };
    const now = namesIn(row[column]);
    const next = how === "add" ? [...now, ...names.filter((n) => !has(now, n))] : now.filter((n) => !has(names, n));
    return { ...row, [column]: namesAs(next) };
  });
}

/** Numbers in the order of the rows, from `start`, for each row in a series. */
export function numberFrom(rows: Row[], start: number): Row[] {
  let next = start;
  return rows.map((row) => (row.series.trim() ? { ...row, series_index: String(next++) } : { ...row, series_index: "" }));
}
