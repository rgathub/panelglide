/** Finding words in a text without regard to capitals, accents, kinds of quotes and line breaks. */
export type Folded = { text: string; /** Which letter of the original each one was, and the length at the end. */ at: Uint32Array };

const SAME: Record<string, string> = { "\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u2013": "-", "\u2014": "-", "\u00ad": "", "\u200b": "" };

export function fold(original: string): Folded {
  const out: string[] = [], at: number[] = [];
  let space = false, i = 0;
  for (const letter of original) {
    const place = i;
    i += letter.length;
    let plain: string;
    if (/\s/.test(letter)) {
      if (space) continue;
      plain = " ";
    } else if (letter < "\u0080") plain = letter.toLowerCase();
    else plain = SAME[letter] ?? letter.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase();
    if (!plain) continue;
    space = plain === " ";
    out.push(plain);
    for (let n = 0; n < plain.length; n++) at.push(place);
  }
  at.push(original.length);
  return { text: out.join(""), at: Uint32Array.from(at) };
}

const AROUND = 60;
export type Match = { start: number; end: number; before: string; text: string; after: string };

/** Where these words are, at most `most` times, each with what is around it. */
export function matches(original: string, folded: Folded, words: string, most: number): Match[] {
  const wanted = fold(words.trim()).text, found: Match[] = [];
  if (!wanted) return found;
  for (let i = folded.text.indexOf(wanted); i >= 0 && found.length < most; i = folded.text.indexOf(wanted, i + wanted.length)) {
    const start = folded.at[i]!, end = Math.max(start + 1, folded.at[i + wanted.length]!);
    // Not the space, or the accents, that come after it
    const text = original.slice(start, end).trimEnd();
    found.push({ start, end: start + text.length, text, before: cut(original.slice(Math.max(0, start - AROUND), start), true, start > AROUND), after: cut(original.slice(start + text.length, start + text.length + AROUND), false, start + text.length + AROUND < original.length) });
  }
  return found;
}

/** Ends at a word, with an ellipsis. */
function cut(text: string, before: boolean, more: boolean) {
  if (!more) return text;
  return before ? `…${text.replace(/^\S*\s/, "")}` : `${text.replace(/\s\S*$/, "")}…`;
}
