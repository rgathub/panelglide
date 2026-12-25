/** What the server says is English, also for other apps. This finds its texts among those that are known, and says them in the language of the app.
 * The list is made by tools/texts.py. */
import { t, tongue } from "./i18n";
import KNOWN from "./tongues/server.json";

const escaped = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const made = new Map<readonly string[], [string, RegExp, string[]][]>();
function patterns(known: readonly string[]) {
  let all = made.get(known);
  if (!all) {
    // The ones with the most words first, as they say the most
    all = known.filter((k) => k.includes("{{")).sort((a, b) => b.replace(/\{\{\w+\}\}/g, "").length - a.replace(/\{\{\w+\}\}/g, "").length)
      .map((k) => [k, new RegExp(`^${k.split(/\{\{\w+\}\}/).map(escaped).join("(.+?)")}$`, "s"), [...k.matchAll(/\{\{(\w+)\}\}/g)].map((m) => m[1]!)]);
    made.set(known, all);
  }
  return all;
}

/** Values that are a reason the server gave, and not a name. */
const REASON = /^(e|value\d*)$/;
export function heard(text: string, known: readonly string[] = KNOWN): string {
  if (tongue() === "en" || known.includes(text)) return t(text);
  for (const [key, pattern, names] of patterns(known)) {
    const found = pattern.exec(text);
    if (found) return t(key, Object.fromEntries(names.map((n, i) => [n, REASON.test(n) ? heard(found[i + 1]!, known) : found[i + 1]!])));
  }
  return text;
}
