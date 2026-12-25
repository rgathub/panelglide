/** Sentences with a link or a bold word in them. They stay whole, as other languages have another order of words. */
import type { ComponentChildren } from "preact";
import { fill, plainly, type Values } from "./i18n";

type Part = string | { mark: string; text: string };
export function parts(text: string, values: Values = {}): Part[] {
  const found: Part[] = [], said = plainly(text, values), put = (s: string) => { if (s) found.push(fill(s, values)); };
  let at = 0;
  for (const m of said.matchAll(/<(\w+)>(.*?)<\/\1>/gs)) {
    put(said.slice(at, m.index));
    found.push({ mark: m[1]!, text: fill(m[2]!, values) });
    at = m.index + m[0].length;
  }
  put(said.slice(at));
  return found;
}

/** `<Say text="Open <a>Settings</a>" a={(inside) => <a href="…">{inside}</a>} />` */
type Mark = (inside: string) => ComponentChildren;
export function Say({ text, values, ...marks }: { text: string; values?: Values } & { [mark in Lowercase<string>]?: Mark | string | Values }) {
  return <>{parts(text, values as Values).map((p) => (typeof p === "string" ? p : (marks as Record<string, Mark | undefined>)[p.mark]?.(p.text) ?? p.text))}</>;
}
