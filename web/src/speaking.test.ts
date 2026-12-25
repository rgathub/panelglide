import { beforeEach, expect, test, vi } from "vitest";

let S: typeof import("./speaking"), I: typeof import("./i18n"), kept: Record<string, string>;
const added = vi.fn(async (code: string) => ({ Home: `Home in ${code}` }));
beforeEach(async () => {
  kept = {};
  vi.resetModules();
  added.mockClear();
  vi.stubGlobal("localStorage", { getItem: (k: string) => kept[k] ?? null, setItem: (k: string, v: string) => { kept[k] = v; }, removeItem: (k: string) => { delete kept[k]; } });
  vi.stubGlobal("document", { documentElement: { lang: "en" } });
  vi.stubGlobal("navigator", { languages: ["nl-BE", "en"] });
  I = await import("./i18n");
  S = await import("./speaking");
});

test("the browser's language is used until one is chosen", async () => {
  await S.use("", ["nl"], added);
  expect([I.tongue(), document.documentElement.lang, I.t("Home")]).toEqual(["nl", "nl", "Home in nl"]);
  await S.use("en", ["nl"], added);
  expect([I.tongue(), document.documentElement.lang, I.t("Home")]).toEqual(["en", "en", "Home"]);
});
test("the next start has the language before the server answers", async () => {
  await S.use("nl", ["nl"], added);
  I.speak("en", {});
  await S.again();
  expect(I.t("Home")).toBe("Home in nl");
});
test("a language that was removed is English again", async () => {
  await S.use("nl", ["nl"], added);
  await S.use("nl", [], added);
  expect(I.tongue()).toBe("en");
});
test("the language stays when its texts cannot be loaded", async () => {
  await S.use("nl", ["nl"], added);
  added.mockRejectedValueOnce(new Error("away"));
  await S.use("nl", ["nl"], added);
  expect(I.t("Home")).toBe("Home in nl");
});
test("what was kept and is broken does not stop the app", async () => {
  kept["panelglide-language"] = "{oh";
  await S.again();
  expect(I.tongue()).toBe("en");
});
test("the last choice wins, whichever loads first", async () => {
  let late!: (texts: { Home: string }) => void;
  added.mockImplementationOnce(() => new Promise((done) => { late = done; }));
  const first = S.use("nl", ["nl", "pl"], added);
  await S.use("pl", ["nl", "pl"], added);
  late({ Home: "Late" });
  await first;
  expect(I.t("Home")).toBe("Home in pl");
});
