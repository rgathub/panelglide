/** Words of a book that are looked up. */
const LONGEST = 60;

/** The word that was selected, or nothing if it is not just one. */
export function oneWord(text: string) {
  if (text.length > 10 * LONGEST) return "";     // a whole chapter can be selected, and looking for its ends takes long
  const word = text.trim().replace(/^[^\p{L}\p{M}\p{N}]+|[^\p{L}\p{M}\p{N}]+$/gu, "");
  return word.length <= LONGEST && /^\p{L}[\p{L}\p{M}'’\u00ad-]*$/u.test(word) ? word : "";
}

/** The dictionary knows English only. A book that does not say what it is in is taken to be English. */
export const inEnglish = (language: string | undefined) => !language || language === "en";

/** The word on Wiktionary, in the language of the book. */
export const wiktionary = (word: string, language: string | undefined) =>
  `https://${language && /^[a-z]{2,3}$/.test(language) ? language : "en"}.wiktionary.org/wiki/${encodeURIComponent(word.replaceAll("\u00ad", "").replaceAll("’", "'"))}`;
