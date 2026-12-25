import { expect, test } from "vitest";
// @ts-expect-error a tool in plain JavaScript
import { collect, COUNTED, textsIn } from "../tools/collect.mjs";
import { check, type Texts } from "./i18n";
import english from "./tongues/en.json";

const files = import.meta.glob<{ default: Texts }>(["./tongues/*.json", "!./tongues/en.json", "!./tongues/server.json"], { eager: true });

test("the list of texts is up to date: npm run texts", () => {
  const { made, singular } = collect(english);
  expect(english).toEqual(made);
  expect(singular).toEqual([]);
});
test("texts are found in calls and in sentences with a link", () => {
  expect(textsIn("a.tsx", 'const a = t("One"), b = <Say text="Two <a>x</a>" a={(s) => s} />, c = x ? t("Three") : "four";')).toEqual(["One", "Two <a>x</a>", "Three"]);
  expect(textsIn("a.ts", 't("Find their panels", { count })')).toEqual([`Find their panels${COUNTED}`]);
  expect(() => textsIn("a.ts", "t(name)")).toThrow("written out");
});
for (const [path, { default: texts }] of Object.entries(files)) {
  test(`${path} fits the app`, () => {
    const { unknown, wrong } = check(path.slice("./tongues/".length, -".json".length), texts);
    expect({ unknown, wrong }).toEqual({ unknown: [], wrong: [] });
  });
}
test("texts are plain, without entities of HTML", () => {
  for (const [path, texts] of [["en", english as Texts] as const, ...Object.entries(files).map(([p, f]) => [p, f.default] as const)]) expect(Object.values(texts).filter((s) => /&#?\w+;/.test(s)), path).toEqual([]);
});
