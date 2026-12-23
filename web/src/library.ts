/** Sorting, filtering, grouping and searching the comic list. */
import type { Comic } from "./types";

export const SORTS = { title: "Title", author: "Author", added: "Date added", year: "Year", progress: "Progress", updated: "Last read", started: "Date started",
  finished: "Date finished", pages: "Page count", size: "File size", random: "Random" } as const;
export type Sort = keyof typeof SORTS;
export const SHOWS = ["not started", "in progress", "finished", "shown whole", "not processed", "failed", "missing"] as const;
/** What a comic can be without, as the server calls it, and the name to show. */
export const LACKS = { series: "No series", number: "No number in its series", author: "No author", year: "No year", publisher: "No publisher", genre: "No genre", description: "No description" } as const;
export type Lack = keyof typeof LACKS;
export type Filter =
  | { kind: "lacks"; value: Lack }
  | { kind: "decade"; /** Its first year. */ value: string }
  | { kind: "genre" | "author" | "publisher"; value: string }
  | { kind: "tag"; /** Nothing for comics without a tag. */ value: string }
  | { kind: "age"; /** Nothing for comics without a rating. */ value: string }
  | { kind: "direction"; value: "ltr" | "rtl" }
  | { kind: "kind"; value: Comic["kind"] }
  | { kind: "show"; value: (typeof SHOWS)[number] };
export type Group = { key: string; name: string; comics: Comic[] };

const collator = new Intl.Collator("en", { numeric: true, sensitivity: "base" });
export const compare = (a: string, b: string) => collator.compare(a, b);
const bare = (title: string) => title.replace(/^(the|an?)\s+(?=\S)/i, "");
// Two vowels of Thai and Lao stay whole: their first half would go as an accent does
const ALIKE: Record<string, string> = { ß: "ss", æ: "ae", œ: "oe", ø: "o", ł: "l", đ: "d", ð: "d", þ: "th", ħ: "h", ŧ: "t", ı: "i" };
export const plain = (text: string) => text.replace(/[^ำຳ]+/g, (t) => t.normalize("NFKD")).replace(/\p{M}/gu, "").toLowerCase().replace(/[ßæœøłđðþħŧı]/g, (c) => ALIKE[c]!);

export function progress(c: Comic): number {
  if (c.finished) return 1;
  return c.place && c.page_count ? Math.min(1, (c.place.page + 1) / c.page_count) : 0;
}

/** A number for each comic that looks like chance, and stays with the seed. */
function chance(id: string, seed: number): number {
  let h = 2166136261 ^ seed;
  for (const c of id) h = Math.imul(h ^ c.charCodeAt(0), 16777619);
  h = Math.imul(h ^ (h >>> 15), 2246822507);
  return (h ^ (h >>> 13)) >>> 0;
}

export const decade = (year: number) => String(Math.floor(year / 10) * 10);

/** Comics that have no such value come last, whatever the order. */
export function sortComics(list: Comic[], by: Sort, descending: boolean, seed = 0): Comic[] {
  const value = (c: Comic): string | number | null => {
    if (by === "title") return bare(c.title);
    if (by === "author") return c.authors[0] ?? null;
    if (by === "random") return chance(c.id, seed);
    if (by === "pages") return c.page_count || null;
    return by === "progress" ? progress(c) : c[by];
  };
  const sign = descending ? -1 : 1;
  return list.map((c) => ({ c, v: value(c) })).sort((a, b) => {
    if (a.v === null || b.v === null) return Number(a.v === null) - Number(b.v === null) || compare(bare(a.c.title), bare(b.c.title));
    const order = typeof a.v === "string" ? compare(a.v, b.v as string) : a.v - (b.v as number);
    return sign * order || compare(bare(a.c.title), bare(b.c.title));
  }).map(({ c }) => c);
}

/** The genres of these comics, and how many have each. */
export function countGenres(list: Comic[]): [string, number][] {
  const found = new Map<string, number>();
  for (const c of list) for (const g of new Set(c.genres)) found.set(g, (found.get(g) ?? 0) + 1);
  return [...found].sort(([a], [b]) => compare(a, b));
}

/** With another filter: one of a kind, so a second genre takes the place of the first. */
export const withFilter = (filters: Filter[], one: Filter): Filter[] =>
  filters.some((f) => f.kind === one.kind) ? filters.map((f) => (f.kind === one.kind ? one : f)) : [...filters, one];

/** The comics that all the filters let through. */
export const filterComics = (list: Comic[], filters: Filter[]): Comic[] => filters.reduce(filtered, list);

function filtered(list: Comic[], { kind, value }: Filter): Comic[] {
  return list.filter((c) => {
    switch (kind) {
      case "genre": return c.genres.includes(value);
      case "tag": return value ? c.tags.includes(value) : !c.tags.length;
      case "author": return c.authors.includes(value);
      case "publisher": return c.publisher === value;
      case "age": return value ? c.age === Number(value) : c.age === null;
      case "direction": return c.direction === value;
      case "kind": return c.kind === value;
      case "lacks": return c.lacks.includes(value);
      case "decade": return c.year !== null && decade(c.year) === value;
    }
    switch (value) {
      case "not started": return !c.place;
      case "in progress": return !!c.place && !c.finished;
      case "finished": return !!c.finished;
      case "shown whole": return c.unsure_pages > 0;
      case "not processed": return c.state === "queued" || c.state === "processing";
      case "failed": return c.state === "failed";
      case "missing": return c.missing;
    }
  });
}

/** One group per series, where its first comic stood; comics without a series stay single. */
export function groupSeries(list: Comic[]): Group[] {
  const groups = new Map<string, Group>();
  for (const c of list) {
    const key = c.series_key || `\0${c.id}`;
    const group = groups.get(key);
    if (group) group.comics.push(c);
    else groups.set(key, { key: c.series_key, name: c.series, comics: [c] });
  }
  for (const g of groups.values()) g.comics.sort((a, b) => a.position - b.position);
  return [...groups.values()];
}

/** The groups of a sorted list. By title, a series goes by its own name, not by that of its first comic. */
export function groupsOf(sorted: Comic[], by: Sort, descending: boolean): Group[] {
  const groups = groupSeries(sorted), sign = descending ? -1 : 1;
  const name = (g: Group) => bare(g.key ? g.name : g.comics[0]!.title);
  return by === "title" ? groups.sort((a, b) => sign * compare(name(a), name(b))) : groups;
}

/** What to call this many of these: a library can have comics, books or both. */
export function called(list: Pick<Comic, "kind">[], count = list.length): string {
  const books = list.some((c) => c.kind === "book"), comics = list.some((c) => c.kind === "comic");
  return books && comics ? `${count} ${count === 1 ? "title" : "titles"}` : books ? `${count} ${count === 1 ? "book" : "books"}` : `${count} ${count === 1 ? "comic" : "comics"}`;
}

/** How many volumes are read, of those that have a file. */
export function readOf(volumes: Comic[]): { read: number; of: number; state: "not started" | "in progress" | "finished" } {
  const here = volumes.filter((c) => !c.missing), read = here.filter((c) => c.finished).length;
  const state = here.length && read === here.length ? "finished" : here.some((c) => c.place || c.finished) ? "in progress" : "not started";
  return { read, of: here.length, state };
}

export const SERIES_SORTS = { name: "Name", added: "Last added", volumes: "Number of volumes", progress: "Progress" } as const;
export type SeriesSort = keyof typeof SERIES_SORTS;
export const SERIES_SHOWS = ["not started", "in progress", "finished"] as const;
export type SeriesShow = "" | (typeof SERIES_SHOWS)[number];

export function arrange(groups: Group[], by: SeriesSort, descending: boolean, show: SeriesShow): Group[] {
  const value = (g: Group) => {
    if (by === "added") return Math.max(...g.comics.map((c) => c.added));
    if (by === "volumes") return g.comics.length;
    const { read, of } = readOf(g.comics);
    return by === "progress" && of ? read / of : 0;
  };
  const sign = descending ? -1 : 1;
  return groups.map((g) => ({ g, v: value(g), state: readOf(g.comics).state })).filter(({ state }) => !show || state === show)
    .sort((a, b) => (by === "name" ? sign * compare(a.g.name, b.g.name) : sign * (a.v - b.v) || compare(a.g.name, b.g.name))).map(({ g }) => g);
}

/** Written without spaces between words, so a word can begin anywhere. */
export const UNSPACED = ["Han", "Hiragana", "Katakana", "Thai", "Lao", "Khmer", "Myanmar"].map((s) => `\\p{Script_Extensions=${s}}`).join("");
const ANYWHERE = new RegExp(`^[${UNSPACED}]`, "u"), START = `(?:^|[^\\p{L}\\p{N}]|[${UNSPACED}])`;
/** What comes before a word. A number is found after letters and zeros too, as in "v2" and "Batman 001". */
const before = (word: string) => (ANYWHERE.test(word) ? "" : /^\d+$/.test(word) ? "(?:^|\\D)0*" : START);

/** Finds the comics, series and authors that have every word, each from its start: "son" is in "Red Sonja", not in "Davidson". */
export function search(list: Comic[], text: string) {
  const words = plain(text).split(/\s+/).filter(Boolean).map((w) =>
    new RegExp(before(w) + w.replace(/^0+(?=\d+$)/, "").replace(/[\\^$.*+?()[\]{}|/]/g, "\\$&"), "u"));
  const matches = (value: string) => { const text = plain(value); return words.every((w) => w.test(text)); };
  if (!words.length) return { comics: [], series: [], authors: [] };
  const series = new Map(list.filter((c) => c.series_key).map((c) => [c.series_key, c.series]));
  return {
    comics: list.filter((c) => matches([c.title, c.series, ...c.authors].join(" "))),
    series: [...series].filter(([, name]) => matches(name)).map(([key, name]) => ({ key, name })),
    authors: [...new Set(list.flatMap((c) => c.authors))].filter(matches).sort(compare),
  };
}
