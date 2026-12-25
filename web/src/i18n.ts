/** The texts of the app in the language of the person. The English text is the key, so what is not translated is shown in English. */
import { createInstance } from "i18next";
import english from "./tongues/en.json";

export type Texts = Record<string, string>;

const one = createInstance();
void one.init({
  lng: "en", fallbackLng: "en", initAsync: false, resources: { en: { translation: english } }, returnEmptyString: false,
  // Texts have full stops and colons in them, and Preact makes them safe
  keySeparator: false, nsSeparator: false,
});

let now = "en";
export const tongue = () => now;
/** For dates, numbers and sorting: the language, with the region of the browser if it is of the same one. */
export const locale = () => globalThis.navigator?.languages?.find((l) => l.toLowerCase().split("-")[0] === now.toLowerCase().split("-")[0]) ?? now;
/** Shows the app in this language from now on. */
export function speak(code: string, texts: Texts) {
  now = code;
  if (code !== "en") {
    one.removeResourceBundle(code, "translation");
    one.addResourceBundle(code, "translation", texts);
  }
  void one.changeLanguage(code);
}
export type Values = Record<string, string | number>;
/** The text of the language, with {{name}} still in it. */
export const plainly = (text: string, values: Values = {}): string => one.t(text, { ...("count" in values && { count: Number(values.count) }), skipInterpolation: true });
/** Puts the values in. Not done by i18next: a title must not count as something that it knows. */
export const fill = (text: string, values: Values) => text.replace(/\{\{(\w+)\}\}/g, (whole, name: string) => {
  const value = Object.hasOwn(values, name) ? values[name]! : whole;
  return typeof value === "number" ? value.toLocaleString(locale()) : value;
});
/** The text for the screen. Values go in for {{name}}. With a `count`, the text follows the number. */
export const t = (text: string, values: Values = {}): string => fill(plainly(text, values), values);

/** The language to show for what the browser asks for, best first. */
export function best(wanted: readonly string[], has: readonly string[]): string {
  const root = (code: string) => code.toLowerCase().split("-")[0];
  for (const code of wanted) {
    const found = has.find((h) => h.toLowerCase() === code.toLowerCase()) ?? has.find((h) => h.toLowerCase() === root(code)) ?? has.find((h) => root(h) === root(code));
    if (found) return found;
  }
  return "en";
}

const ORDER = ["zero", "one", "two", "few", "many", "other"], FORM = /_(zero|one|two|few|many|other)$/;
/** Every text of the app for someone to translate, with the numbers that the language tells apart. The texts are still English. */
export function blank(code: string, from: Texts = english): Texts {
  const has = new Intl.PluralRules(code).resolvedOptions().pluralCategories as string[], forms = ORDER.filter((f) => has.includes(f)), all: Texts = {};
  for (const [key, text] of Object.entries(from)) {
    if (!FORM.test(key)) all[key] = text;
    else for (const f of forms) all[key.replace(FORM, `_${f}`)] ??= from[key.replace(FORM, `_${f}`)] ?? from[key.replace(FORM, "_other")] ?? text;
  }
  return all;
}

const valuesOf = (text: string) => [...new Set(text.match(/\{\{\w+\}\}|<\/?\w+>/g))].sort().join();
/** What is wrong with a translation. A number may be left out where the text is for one: "a title". */
export function check(code: string, texts: Texts, from: Texts = english) {
  const all = blank(code, from), known = Object.keys(all);
  const same = (key: string) => valuesOf(texts[key]!) === valuesOf(all[key]!) || (FORM.test(key) && valuesOf(`${texts[key]}{{count}}`) === valuesOf(`${all[key]}{{count}}`));
  return {
    missing: known.filter((key) => !texts[key]),
    unknown: Object.keys(texts).filter((key) => !Object.hasOwn(all, key)),
    wrong: known.filter((key) => texts[key] && !same(key)),
  };
}
/** The file for someone to translate: the English texts, each with what there is already. */
export const draft = (code: string, has: Texts, from: Texts = english): Texts => Object.fromEntries(Object.keys(blank(code, from)).map((key) => [key, has[key] ?? ""]));
/** What of a file can be used. Texts that lost a value or a link stay English. */
export function sorted(code: string, texts: Texts, from: Texts = english) {
  const written = Object.fromEntries(Object.entries(texts).filter(([, text]) => typeof text === "string" && text.trim())), { missing, unknown, wrong } = check(code, written, from);
  const all = Object.keys(blank(code, from)), good = Object.fromEntries(all.filter((key) => written[key] && !wrong.includes(key)).map((key) => [key, written[key]!]));
  return { good, missing: all.filter((key) => missing.includes(key) || wrong.includes(key)), unknown, wrong };
}
