/** Sorting, filtering, grouping and searching the comic list. */
import type { Comic } from "./types";

export const SORTS = { title: "Title", author: "Author", added: "Date added", year: "Year", progress: "Progress" } as const;
export type Sort = keyof typeof SORTS;
export const SHOWS = ["not started", "in progress", "finished", "shown whole", "not processed", "failed", "missing"] as const;
export type Filter =
  | { kind: "genre" | "author" | "publisher"; value: string }
  | { kind: "tag"; /** Nothing for comics without a tag. */ value: string }
  | { kind: "direction"; value: "ltr" | "rtl" }
  | { kind: "show"; value: (typeof SHOWS)[number] };
export type Group = { key: string; name: string; comics: Comic[] };

const collator = new Intl.Collator("en", { numeric: true, sensitivity: "base" });
export const compare = (a: string, b: string) => collator.compare(a, b);
const bare = (title: string) => title.replace(/^the\s+/i, "");
export const plain = (text: string) => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

export function progress(c: Comic): number {
  if (c.finished) return 1;
  return c.place && c.page_count ? Math.min(1, (c.place.page + 1) / c.page_count) : 0;
}

export function sortComics(list: Comic[], by: Sort, descending: boolean): Comic[] {
  const value = (c: Comic): string | number | null => {
    if (by === "title") return bare(c.title);
    if (by === "author") return c.authors[0] ?? null;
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

export function filterComics(list: Comic[], filter: Filter | null): Comic[] {
  if (!filter) return list;
  const { kind, value } = filter;
  return list.filter((c) => {
    switch (kind) {
      case "genre": return c.genres.includes(value);
      case "tag": return value ? c.tags.includes(value) : !c.tags.length;
      case "author": return c.authors.includes(value);
      case "publisher": return c.publisher === value;
      case "direction": return c.direction === value;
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

export function search(list: Comic[], text: string) {
  const words = plain(text).split(/\s+/).filter(Boolean);
  const matches = (value: string) => words.every((w) => plain(value).includes(w));
  if (!words.length) return { comics: [], series: [], authors: [] };
  const series = new Map(list.filter((c) => c.series_key).map((c) => [c.series_key, c.series]));
  return {
    comics: list.filter((c) => matches([c.title, c.series, ...c.authors].join(" "))),
    series: [...series].filter(([, name]) => matches(name)).map(([key, name]) => ({ key, name })),
    authors: [...new Set(list.flatMap((c) => c.authors))].filter(matches).sort(compare),
  };
}
