/** Two pages side by side, as in the printed comic. */
import type { Size } from "./steps";

/** A picture this wide is two pages already. */
const wide = (s: Size | undefined) => !!s && s.w > s.h;

/** The page after the last one that pairs up with this one or the ones after it. */
const endOf = (sizes: (Size | undefined)[], page: number) => {
  while (page < sizes.length && !wide(sizes[page])) page++;
  return page;
};
/** The first page after a wide picture, or the cover, stands alone. */
const startsAlone = (sizes: (Size | undefined)[], shifted: number[], start: number) => {
  const end = endOf(sizes, start), made = shifted.filter((s) => s >= start && s < end).at(-1);
  return made === undefined ? start === 0 : (made - start) % 2 === 1;
};

/** The pages that are shown together, in reading order. The cover stands alone, and pairing starts again after each wide picture.
 * `sizes` has nothing for a page whose size is not known yet. `shifted` has pages that a pair was made to start at. That holds up to
 * the wide pictures before and after it, whichever of them are known. */
export function spreads(sizes: (Size | undefined)[], shifted: number[] = []): number[][] {
  const all: number[][] = [];
  let start = 0;
  for (let i = 0; i < sizes.length;) {
    if (wide(sizes[i])) {
      all.push([i++]);
      start = i;
      continue;
    }
    const alone = i === start && startsAlone(sizes, shifted, start);
    const pair = !alone && i + 1 < sizes.length && !wide(sizes[i + 1]);
    all.push(pair ? [i, i + 1] : [i]);
    i += pair ? 2 : 1;
  }
  return all;
}

/** Which of them has this page. */
export const spreadOf = (all: number[][], page: number) => Math.max(0, all.findIndex((s) => s.includes(page)));

/** Pairs the pages around this one the other way: those up to the wide pictures before and after it. */
export function shift(sizes: (Size | undefined)[], shifted: number[], page: number) {
  const from = wide(sizes[page]) ? page + 1 : page, end = endOf(sizes, from);
  let start = from;
  while (start > 0 && !wide(sizes[start - 1])) start--;
  if (end - start < 2) return shifted;
  const pairing = start + (startsAlone(sizes, shifted, start) ? 1 : 0), made = (from - pairing) % 2 ? from : from + 1;
  return [...shifted.filter((s) => s < start || s >= end), made < end ? made : made - 2];
}

/** Closing a comic here finishes it: in its last tenth, with few pages left. */
export const MOST_LEFT = 5;
export const nearEnd = (last: number, pages: number) => pages - 1 - last <= MOST_LEFT && (pages - 1 - last) * 10 < pages;
