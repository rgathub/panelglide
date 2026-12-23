/** Where one is in a book. */
export type Entry = { title: string; chapter: number; /** A place in it, by its id. */ to: string; /** Or its paragraph, in a table that was made. */ panel?: number; depth: number };
export type Contents = { /** Its own table is of little use, so one can be made. */ few: boolean; /** This one was made. */ made: boolean; contents: Entry[]; /** How long each chapter is. */ sizes: number[] };

/** How far in the whole book, from 0 to 1, this `part` of a chapter is. */
export function overall(sizes: number[], chapter: number, part: number): number {
  const all = sizes.reduce((a, b) => a + b, 0), before = sizes.slice(0, chapter).reduce((a, b) => a + b, 0);
  return all ? Math.min(1, (before + (sizes[chapter] ?? 0) * part) / all) : 0;
}

/** The chapter, and the part of it, that is this far in the book. */
export function whereIs(sizes: number[], share: number): { chapter: number; part: number } {
  let left = share * sizes.reduce((a, b) => a + b, 0);
  for (const [chapter, size] of sizes.entries()) {
    if (left < size) return { chapter, part: left / size };
    left -= size;
  }
  return { chapter: Math.max(0, sizes.length - 1), part: 1 };
}

const RTL = /[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufeff]/gu, LETTERS = /\p{L}/gu;
/** Whether this text runs from right to left, as Hebrew and Arabic do. */
export const isRtl = (text: string) => (text.match(RTL)?.length ?? 0) * 2 > (text.match(LETTERS)?.length ?? 0);

/** `at` is the screen, or the height, a paragraph begins on. They are in the order of the text. */
export type Mark = { p: number; at: number };
/** The paragraph to come back to: the first that begins here, else the one that goes on here. */
export function paragraphAt(marks: Mark[], from: number, to: number): number {
  let before = 0;
  for (const { p, at } of marks) {
    if (at >= from && at < to) return p;
    if (at < from) before = p;
  }
  return before;
}

/** The last paragraph that begins no later than here. */
export const lastAt = (marks: Mark[], here: number) => marks.reduce((last, { p, at }) => (at <= here ? Math.max(last, p) : last), 0);

/** Where one is, and the bookmarks are, by "page/panel", in the contents of a book. */
export type Named = { entry: number; title: string; share: number };
export type Whereabouts = { entries: number; now: Named | null; marks: Record<string, Named> };
export const percent = (share: number) => `${Math.round(share * 100)}%`;

/** The entry of the contents that this place belongs to. With several in a chapter, `reached` tells which of them were passed. */
export function entryAt(contents: Entry[], chapter: number, reached: (e: Entry) => boolean = () => true): number {
  let found = -1;
  contents.forEach((e, i) => { if (e.chapter < chapter || (e.chapter === chapter && ((!e.to && !e.panel) || reached(e)))) found = i; });
  return found;
}

/** Closing a book here finishes it: what comes last is often about other books. */
export const nearBookEnd = (share: number) => share >= 0.97;
