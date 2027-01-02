/** Sorting, filtering, grouping and searching the comic list. */
import { t, locale } from "./i18n";
import type { Comic } from "./types";

export const SORTS = { title: t("Title"), author: t("Author"), surname: t("Author, last name"), added: t("Date added"), year: t("Year"), rating: t("Rating"), progress: t("Progress"), updated: t("Last read"), started: t("Date started"),
  finished: t("Date finished"), pages: t("Page count"), size: t("File size"), random: t("Random") } as const;
export type Sort = keyof typeof SORTS;
export const SHOWS = ["not started", "in progress", "finished", "shown whole", "not processed", "failed", "missing"] as const;
/** What a comic can be without, as the server calls it, and the name to show. */
export const LACKS = { series: t("No series"), number: t("No number in its series"), author: t("No author"), year: t("No year"), publisher: t("No publisher"), genre: t("No genre or tag"), description: t("No description"), cover: t("No cover file") } as const;
export type Lack = keyof typeof LACKS;
/** When it was last read. */
export const READ = { week: t("Read in the last week"), month: t("Read in the last month"), year: t("Read in the last year"), before: t("Not read for a year"), never: t("Never read") } as const;
export type Filter =
  | { kind: "lacks"; value: Lack }
  | { kind: "decade"; /** Its first year. */ value: string }
  | { kind: "genre" | /** A tag of the file. */ "label" | "author" | "publisher" | "character" | "team" | "arc"; value: string }
  | { kind: "language"; /** Nothing for titles without one. */ value: string }
  | { kind: "years"; /** "1990-1999", or without one of them. */ value: string }
  | { kind: "read"; value: keyof typeof READ }
  | { kind: "own"; /** The name of the column and the value, as JSON. */ value: string }
  | { kind: "tag"; /** Nothing for comics without a tag. */ value: string }
  | { kind: "age"; /** Nothing for comics without a rating. */ value: string }
  | { kind: "stars"; /** At least so many, or nothing for comics that are not rated. */ value: "5" | "4" | "3" | "" }
  | { kind: "direction"; value: "ltr" | "rtl" }
  | { kind: "kind"; value: KindOf }
  | { kind: "show"; value: (typeof SHOWS)[number] };
const FREE = ["genre", "label", "author", "publisher", "character", "team", "arc", "language", "tag", "age"];
/** Whether this version knows it. */
export function isFilter(f: { kind: string; value: string }): f is Filter {
  const { kind, value } = f;
  return FREE.includes(kind) || (kind === "lacks" && value in LACKS) || (kind === "read" && value in READ) || (kind === "show" && (SHOWS as readonly string[]).includes(value))
    || (kind === "decade" && /^\d+$/.test(value)) || (kind === "years" && /^(\d+-\d*|-\d+)$/.test(value)) || (kind === "stars" && ["5", "4", "3", ""].includes(value))
    || (kind === "direction" && ["ltr", "rtl"].includes(value)) || (kind === "kind" && ["comic", "magazine", "book"].includes(value)) || (kind === "own" && !!ownOf(value));
}
/** The column and the value that a filter of one's own columns is about. */
export function ownOf(value: string): [string, unknown] | null {
  try {
    const own = JSON.parse(value);
    return Array.isArray(own) && own.length === 2 && typeof own[0] === "string" ? own as [string, unknown] : null;
  } catch {
    return null;
  }
}
/** The filter for years that were typed, or nothing if they are none. The first can be the later one. */
export function yearsOf(from: string, to: string): string {
  const [a, b] = [from.trim(), to.trim()];
  if (![a, b].every((y) => /^\d{0,4}$/.test(y)) || !(a || b)) return "";
  return a && b && Number(a) > Number(b) ? `${b}-${a}` : `${a}-${b}`;
}
export type Group = { key: string; name: string; comics: Comic[] };

const collator = new Intl.Collator(locale(), { numeric: true, sensitivity: "base" });
export const compare = (a: string, b: string) => collator.compare(a, b);
/** Without the signs it begins with, which do not decide its place. */
const unsigned = (name: string) => name.replace(/^[^\p{L}\p{N}]+(?=[\p{L}\p{N}])/u, "");
const bare = (title: string) => unsigned(title).replace(/^(the|an?)\s+(?=\S)/i, "");
/** Names of people and series, in order. */
export const byName = (a: string, b: string) => compare(unsigned(a), unsigned(b)) || compare(a, b);
// Two vowels of Thai and Lao stay whole: their first half would go as an accent does
const ALIKE: Record<string, string> = { ß: "ss", æ: "ae", œ: "oe", ø: "o", ł: "l", đ: "d", ð: "d", þ: "th", ħ: "h", ŧ: "t", ı: "i" };
export const plain = (text: string) => text.replace(/[^ำຳ]+/g, (t) => t.normalize("NFKD")).replace(/\p{M}/gu, "").toLowerCase().replace(/[ßæœøłđðþħŧı]/g, (c) => ALIKE[c]!);

export function progress(c: Comic): number {
  if (c.finished) return 1;
  if (c.kind === "book") return c.place ? c.place.share ?? (c.page_count ? Math.min(1, c.place.page / c.page_count) : 0) : 0;      // its parts are not alike
  return c.place && c.page_count ? Math.min(1, (c.place.page + 1) / c.page_count) : 0;
}

/** One's own stars, or else those of its file. */
export const rating = (c: Pick<Comic, "stars" | "stars_file">) => c.stars ?? c.stars_file ?? null;

/** A number for each comic that looks like chance, and stays with the seed. */
function chance(id: string, seed: number): number {
  let h = 2166136261 ^ seed;
  for (const c of id) h = Math.imul(h ^ c.charCodeAt(0), 16777619);
  h = Math.imul(h ^ (h >>> 15), 2246822507);
  return (h ^ (h >>> 13)) >>> 0;
}

export const decade = (year: number) => String(Math.floor(year / 10) * 10);

/** What this has for a name from a file, which can also be "constructor". */
export const own = <T,>(all: Record<string, T> | null | undefined, name: string): T | undefined => (all && Object.hasOwn(all, name) ? all[name] : undefined);

/** How a name sorts by last name: as the files say, or by its last word. */
export function sortName(c: Pick<Comic, "sorts"> | undefined, name: string): string {
  const words = name.split(/\s+/).filter(Boolean);
  return own(c?.sorts, name) ?? (name.includes(",") || words.length < 2 ? name : `${words.at(-1)}, ${words.slice(0, -1).join(" ")}`);
}
/** 20110300 for March 2011, so that the date decides within a year. */
const dated = (c: Comic) => (c.year === null ? null : Number(`${c.year}${(c.published ?? "").slice(5, 7).padEnd(2, "0")}${(c.published ?? "").slice(8, 10).padEnd(2, "0")}`));

/** Comics that have no such value come last, whatever the order. */
export function sortComics(list: Comic[], by: Sort, descending: boolean, seed = 0): Comic[] {
  const value = (c: Comic): string | number | null => {
    if (by === "title") return bare(c.title);
    if (by === "author") return c.authors.length ? unsigned(c.authors[0]!) : null;
    if (by === "surname") return c.authors.length ? unsigned(sortName(c, c.authors[0]!)) : null;
    if (by === "year") return dated(c);
    if (by === "random") return chance(c.id, seed);
    if (by === "rating") return rating(c);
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

/** Capitals make no other genre or tag. By way of capitals, as "ß" and "SS" are the same to the server too. */
/** So that names in other capitals are the same. */
export const fold = (name: string) => name.toUpperCase().toLowerCase();

/** The genres of these comics, or the tags of their files, and how many have each. Those that differ in capitals are one, spelled as most have it. */
export function countNames(list: Comic[], of: "genres" | "labels"): [string, number][] {
  const found = new Map<string, { n: number; spelled: Map<string, number> }>();
  for (const c of list) {
    const seen = new Set<string>();
    for (const name of c[of] ?? []) {
      const key = fold(name), one = found.get(key) ?? { n: 0, spelled: new Map() };
      found.set(key, one);
      one.spelled.set(name, (one.spelled.get(name) ?? 0) + 1);
      if (!seen.has(key)) one.n++;
      seen.add(key);
    }
  }
  return [...found.values()].map(({ n, spelled }): [string, number] => [[...spelled].sort(([a, x], [b, y]) => y - x || (a < b ? -1 : 1))[0]![0], n]).sort(([a], [b]) => compare(a, b));
}

export const sameFilter = (a: Filter, b: Filter) => a.kind === b.kind && (a.value === b.value || ((a.kind === "genre" || a.kind === "label") && fold(a.value) === fold(b.value)));

/** Each of one's own columns is a kind of filter. */
const kindOf = (f: Filter) => (f.kind === "own" ? `own ${ownOf(f.value)?.[0]}` : f.kind);
/** With another filter: one of a kind, so a second genre takes the place of the first. */
export const withFilter = (filters: Filter[], one: Filter): Filter[] =>
  filters.some((f) => kindOf(f) === kindOf(one)) ? filters.map((f) => (kindOf(f) === kindOf(one) ? one : f)) : [...filters, one];

/** The comics that all the filters let through. `all` are those of the library, where `list` is only some of them. */
export const filterComics = (list: Comic[], filters: Filter[], now = Date.now() / 1000, all = list): Comic[] => filters.reduce((left, f) => filtered(left, f, now, all), list);

const DAYS = { week: 7, month: 31, year: 366 };

function filtered(list: Comic[], { kind, value }: Filter, now: number, all: Comic[]): Comic[] {
  const [from, to] = kind === "years" ? value.split("-") : [], own = kind === "own" ? ownOf(value) : null;
  // A filter that was saved, or a link, from when the tags of files were genres
  const wanted = fold(value), has = (names?: string[]) => !!names?.some((name) => fold(name) === wanted);
  const tag = kind === "genre" && !all.some((c) => has(c.genres));
  return list.filter((c) => {
    switch (kind) {
      case "genre": return has(tag ? c.labels : c.genres);
      case "label": return has(c.labels);
      case "tag": return value ? c.tags.includes(value) : !c.tags.length;
      case "author": return c.authors.includes(value);
      case "character": return !!c.characters?.includes(value);
      case "team": return !!c.teams?.includes(value);
      case "arc": return !!c.arcs?.includes(value);
      case "language": return (c.language ?? "") === value;
      case "years": return c.year !== null && (!from || c.year >= Number(from)) && (!to || c.year <= Number(to));
      case "read": {
        if (value === "never" || !c.updated) return value === "never" && !c.updated && !c.finished;       // some were finished on an unknown day
        const days = (now - c.updated) / 86_400;
        return value === "before" ? days > DAYS.year : days <= DAYS[value];
      }
      case "own": {
        const has = own ? c.own?.[own[0]] : undefined;
        return has !== undefined && (Array.isArray(has) ? has.includes(own![1] as string) : has === own![1]);
      }
      case "publisher": return c.publisher === value;
      case "age": return value ? c.age === Number(value) : c.age === null;
      case "stars": return value ? (rating(c) ?? 0) >= Number(value) : rating(c) === null;
      case "direction": return c.direction === value;
      case "kind": return sortOf(c) === value;
      case "lacks": return !c.missing && c.lacks.includes(value);      // as in the check-up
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

type Kinded = Pick<Comic, "kind" | "magazine">;
export type KindOf = "comic" | "magazine" | "book";
/** What a title is for those who read it. */
export const sortOf = (c: Kinded): KindOf => (c.magazine ? "magazine" : c.kind);
const sortsOf = (list: Kinded[]) => new Set(list.map(sortOf));
/** What to call this many of these: a library can have comics, magazines and books. */
export function called(list: Kinded[], count = list.length): string {
  const [one, other] = sortsOf(list);
  return other ? t("{{count}} titles", { count }) : one === "book" ? t("{{count}} books", { count }) : one === "magazine" ? t("{{count}} magazines", { count }) : t("{{count}} comics", { count });
}
/** The same without a number, for headings. */
export function kindsOf(list: Kinded[]) {
  const sorts = sortsOf(list), [one, other] = sorts;
  return !other ? (one === "book" ? t("Books") : one === "magazine" ? t("Magazines") : t("Comics")) : sorts.has("magazine") ? t("Titles") : t("Comics and books");
}

/** Where a name is found in a list by letter. */
export function letterOf(name: string): string {
  const first = plain(unsigned(name))[0] ?? "";
  return /[a-z]/.test(first) ? first.toUpperCase() : /\d/.test(first) ? "0–9" : t("Others");
}
export const AUTHOR_SORTS = { name: t("Name"), surname: t("Last name"), titles: t("Number of titles"), added: t("Last added") } as const;
export type AuthorSort = keyof typeof AUTHOR_SORTS;
export type Author = [name: string, comics: Comic[]];
/** `letter` is one that `letterOf` gives, or nothing for all. */
export function arrangeAuthors(list: Author[], by: AuthorSort, descending: boolean, letter: string): Author[] {
  const named = ([name, comics]: Author) => (by === "surname" ? sortName(comics.find((c) => own(c.sorts, name)), name) : name), alphabetic = by === "name" || by === "surname";
  const sign = descending ? -1 : 1, value = ([, comics]: Author) => (by === "added" ? comics.reduce((most, c) => Math.max(most, c.added), 0) : comics.length);
  return list.map((a) => ({ a, n: named(a), v: alphabetic ? 0 : value(a) })).filter(({ n }) => !letter || letterOf(n) === letter)
    .sort((x, y) => (alphabetic ? sign * byName(x.n, y.n) : sign * (x.v - y.v) || byName(x.n, y.n))).map(({ a }) => a);
}

/** How many volumes are read, of those that have a file. */
export function readOf(volumes: Comic[]): { read: number; of: number; state: "not started" | "in progress" | "finished" } {
  const here = volumes.filter((c) => !c.missing), read = here.filter((c) => c.finished).length;
  const state = here.length && read === here.length ? "finished" : here.some((c) => c.place || c.finished) ? "in progress" : "not started";
  return { read, of: here.length, state };
}

export const SERIES_SORTS = { name: t("Name"), added: t("Last added"), volumes: t("Number of volumes"), progress: t("Progress") } as const;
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
    .sort((a, b) => (by === "name" ? sign * byName(a.g.name, b.g.name) : sign * (a.v - b.v) || byName(a.g.name, b.g.name))).map(({ g }) => g);
}

/** Written without spaces between words, so a word can begin anywhere. */
export const UNSPACED = ["Han", "Hiragana", "Katakana", "Thai", "Lao", "Khmer", "Myanmar"].map((s) => `\\p{Script_Extensions=${s}}`).join("");
const ANYWHERE = new RegExp(`^[${UNSPACED}]`, "u"), START = `(?:^|[^\\p{L}\\p{N}]|[${UNSPACED}])`;
/** What comes before a word. A number is found after letters and zeros too, as in "v2" and "Batman 001". */
const before = (word: string) => (ANYWHERE.test(word) ? "" : /^\d+$/.test(word) ? "(?:^|\\D)0*" : START);

/** Tells whether a text has every one of these words. Nothing without a word. */
function finder(text: string) {
  const words = plain(text).split(/\s+/).filter(Boolean).map((w) =>
    new RegExp(before(w) + w.replace(/^0+(?=\d+$)/, "").replace(/[\\^$.*+?()[\]{}|/]/g, "\\$&"), "u"));
  return words.length ? (value: string) => { const text = plain(value); return words.every((w) => w.test(text)); } : null;
}

/** The first names for what is typed so far, those that begin with it before others, and how many more there are. */
export function suggest(names: string[], text: string, most: number): { names: string[]; more: number } {
  const matches = finder(text), start = plain(text.trim()), found = matches ? names.filter(matches) : names;
  const first = matches ? found.filter((n) => plain(n).startsWith(start)) : found, all = first.length < found.length ? [...new Set([...first, ...found])] : first;
  return { names: all.slice(0, most), more: Math.max(0, all.length - most) };
}

/** Finds the comics, series and authors that have every word, each from its start: "son" is in "Red Sonja", not in "Davidson". */
export function search(list: Comic[], text: string) {
  const matches = finder(text);
  if (!matches) return { comics: [], series: [], authors: [] };
  const series = new Map(list.filter((c) => c.series_key).map((c) => [c.series_key, c.series]));
  return {
    comics: list.filter((c) => matches([c.title, c.series, ...c.authors].join(" "))),
    series: [...series].filter(([, name]) => matches(name)).map(([key, name]) => ({ key, name })),
    authors: [...new Set(list.flatMap((c) => c.authors))].filter(matches).sort(compare),
  };
}
