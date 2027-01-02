/** Collections as reading lists: what is read from one goes on in it. */
import type { Gap } from "./types";

const KEY = "panelglide-list", ORDER = "panelglide-order", FEWER = 500;

/** Called for each screen: a list is left by going anywhere but to its titles. */
export function moved([place, id]: string[]) {
  if (place === "collections" && id && id !== "new") sessionStorage.setItem(KEY, id);
  else if (!["comic", "read", "edit"].includes(place ?? "")) for (const key of [KEY, ORDER]) sessionStorage.removeItem(key);
}

type Order = { name: string; comics: string[] };
/** Keeps the order of a collection that fills itself, as it was shown: a title that one finishes can leave it. `from` is where one reads, if there is only room for some. */
export function keepOrder(id: string, name: string, comics: string[], from: number) {
  for (const some of [comics, comics.slice(from, from + FEWER)]) {
    try {
      return sessionStorage.setItem(ORDER, JSON.stringify({ id, name, comics: some }));
    } catch { /* full, or not allowed */ }
  }
  sessionStorage.removeItem(ORDER);
}
export function orderOf(id: string): Order | null {
  try {
    const kept = JSON.parse(sessionStorage.getItem(ORDER) ?? "null");
    return kept?.id === id && typeof kept.name === "string" && Array.isArray(kept.comics) ? { name: kept.name, comics: kept.comics } : null;
  } catch {
    return null;
  }
}

/** The id of the collection that is being read from. */
export const listFor = () => sessionStorage.getItem(KEY);

/** The titles after this one in the collection, or nothing if it is not in there. */
export function nextIn(one: Order | undefined | null, comic: string) {
  const at = one?.comics.indexOf(comic) ?? -1;
  return one && at >= 0 ? { name: one.name, next: one.comics.slice(at + 1) } : null;
}

/** The titles with the gaps between them. */
export function withGaps(ids: string[], gaps: Gap[]): (string | Gap)[] {
  const at = (n: number) => gaps.filter((g) => (n === ids.length ? g.at >= n : g.at === n));
  return [...ids.flatMap((id, i) => [...at(i), id]), ...at(ids.length)];
}

/** How a title that is not here is called. */
export const calledIn = (e: { series: string; number: string; year: string }) => `${e.series}${e.number && ` ${e.number}`}${e.year && ` (${e.year})`}`;
