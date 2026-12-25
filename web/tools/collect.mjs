/** Finds every text of the app that is to be translated. */
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { parseSync } from "vite";

const src = join(import.meta.dirname, "..", "src");
export const COUNTED = "\0count";
/** The texts in one file. One that follows a number without showing it has COUNTED after it. Fails for one that is not written out there, as nobody could translate it. */
export function textsIn(name, code) {
  const found = new Set(), { program, errors } = parseSync(name, code, { lang: name.endsWith("x") ? "tsx" : "ts" });
  if (errors.length) throw new Error(`${name}: ${errors[0].message}`);
  const add = (node, values) => {
    if (node?.type !== "Literal" || typeof node.value !== "string") throw new Error(`${name}:${code.slice(0, node?.start).split("\n").length}: the text for a translation must be written out`);
    // Only one written out as an object can say that the text follows a number
    const counted = values?.type === "ObjectExpression" && values.properties.some((p) => p.key?.name === "count") && !node.value.includes("{{count}}");
    found.add(node.value + (counted ? COUNTED : ""));
  };
  const walk = (node) => {
    if (Array.isArray(node)) return node.forEach(walk);
    if (!node || typeof node !== "object") return;
    if (node.type === "CallExpression" && node.callee.name === "t") add(node.arguments[0], node.arguments[1]);
    if (node.type === "JSXOpeningElement" && node.name.name === "Say") {
      const of = (name) => { const value = node.attributes.find((a) => a.name?.name === name)?.value; return value?.type === "JSXExpressionContainer" ? value.expression : value; };
      add(of("text"), of("values"));
    }
    Object.values(node).forEach(walk);
  };
  walk(program);
  return [...found];
}

/** All texts in English, for tongues/en.json. The ones with a number keep the singular that is there. */
export function collect(now) {
  const files = readdirSync(src, { recursive: true }).map((f) => f.replaceAll("\\", "/")).filter((f) => /\.tsx?$/.test(f) && !/\.test\.|^(i18n|heard|say)\.tsx?$/.test(f)).sort();
  const all = new Set(files.flatMap((f) => textsIn(f, readFileSync(join(src, f), "utf8"))));
  for (const text of JSON.parse(readFileSync(join(src, "tongues", "server.json"), "utf8"))) all.add(text);
  const made = {}, singular = [];
  for (const text of [...all].sort((a, b) => (a.toLowerCase() < b.toLowerCase() ? -1 : a.toLowerCase() > b.toLowerCase() ? 1 : a < b ? -1 : 1))) {
    const key = text.replace(COUNTED, "");
    if (key === text && !text.includes("{{count}}")) { made[text] = text; continue; }
    if (!now[`${key}_one`]) singular.push(key);
    made[`${key}_one`] = now[`${key}_one`] ?? "";
    made[`${key}_other`] = key;
  }
  return { made, /** These have none yet. */ singular };
}
