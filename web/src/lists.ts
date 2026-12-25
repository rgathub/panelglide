/** Collections as reading lists: what is read from one goes on in it. */
import type { Collection, Gap } from "./types";

const KEY = "panelglide-list";

/** Called for each screen: a list is left by going anywhere but to its titles. */
export function moved([place, id]: string[]) {
  if (place === "collections" && id) sessionStorage.setItem(KEY, id);
  else if (!["comic", "read", "edit"].includes(place ?? "")) sessionStorage.removeItem(KEY);
}

/** The id of the collection that is being read from. */
export const listFor = () => sessionStorage.getItem(KEY);

/** The titles after this one in the collection, or nothing if it is not in there. */
export function nextIn(all: Collection[], list: string, comic: string) {
  const one = all.find((c) => c.id === list), at = one?.comics.indexOf(comic) ?? -1;
  return one && at >= 0 ? { name: one.name, next: one.comics.slice(at + 1) } : null;
}

/** The titles with the gaps between them. */
export function withGaps(ids: string[], gaps: Gap[]): (string | Gap)[] {
  const at = (n: number) => gaps.filter((g) => (n === ids.length ? g.at >= n : g.at === n));
  return [...ids.flatMap((id, i) => [...at(i), id]), ...at(ids.length)];
}

/** How a title that is not here is called. */
export const calledIn = (e: { series: string; number: string; year: string }) => `${e.series}${e.number && ` ${e.number}`}${e.year && ` (${e.year})`}`;
