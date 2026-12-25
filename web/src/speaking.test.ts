import { beforeEach, expect, test, vi } from "vitest";

type Meta = { name?: string; content?: string };
let metas: Meta[];
let S: typeof import("./speaking"), I: typeof import("./i18n"), kept: Record<string, string>;
const added = vi.fn(async (code: string) => ({ Home: `Home in ${code}` }));
beforeEach(async () => {
  kept = {};
  vi.resetModules();
  added.mockClear();
  vi.stubGlobal("localStorage", { getItem: (k: string) => kept[k] ?? null, setItem: (k: string, v: string) => { kept[k] = v; }, removeItem: (k: string) => { delete kept[k]; } });
  metas = [];
  vi.stubGlobal("document", { documentElement: { lang: "en" }, createElement: () => ({ remove: () => { metas.pop(); } }), querySelector: () => metas[0] ?? null, head: { append: (m: Meta) => { metas.push(m); } } });
  vi.stubGlobal("navigator", { languages: ["nl-BE", "en"] });
  I = await import("./i18n");
  S = await import("./speaking");
});

test("the browser's language is used until one is chosen", async () => {
  await S.use("", { nl: "1" }, added);
  expect([I.tongue(), document.documentElement.lang, document.documentElement.translate, I.t("Home")]).toEqual(["nl", "nl", false, "Home in nl"]);
  expect(metas).toMatchObject([{ name: "google", content: "notranslate" }]);
  await S.use("en", { nl: "1" }, added);
  expect([I.tongue(), document.documentElement.lang, document.documentElement.translate, I.t("Home")]).toEqual(["en", "en", true, "Home"]);
  expect(metas).toEqual([]);
});
test("the next start has the language before the server answers", async () => {
  await S.use("nl", { nl: "1" }, added);
  I.speak("en", {});
  await S.again();
  expect(I.t("Home")).toBe("Home in nl");
});
test("a language that was removed is English again", async () => {
  await S.use("nl", { nl: "1" }, added);
  await S.use("nl", {}, added);
  expect(I.tongue()).toBe("en");
});
test("the language stays when its texts cannot be loaded", async () => {
  await S.use("nl", { nl: "1" }, added);
  added.mockRejectedValueOnce(new Error("away"));
  expect(await S.use("nl", { nl: "2" }, added)).toBe(false);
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
  const first = S.use("nl", { nl: "1", pl: "1" }, added);
  await S.use("pl", { nl: "1", pl: "1" }, added);
  late({ Home: "Late" });
  await first;
  expect(I.t("Home")).toBe("Home in pl");
});
test("texts are loaded again only when they changed", async () => {
  expect(await S.use("nl", { nl: "1" }, added)).toBe(true);
  expect(await S.use("nl", { nl: "1" }, added)).toBe(false);
  expect(added).toHaveBeenCalledTimes(1);
  expect(await S.use("nl", { nl: "2" }, added)).toBe(true);
  expect(added).toHaveBeenCalledTimes(2);
});
test("it does not ask for a reload when the browser keeps nothing", async () => {
  vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => { throw new Error("full"); } });
  expect(await S.use("nl", { nl: "1" }, added)).toBe(false);
  expect(await S.use("nl", { nl: "1" }, added)).toBe(false);
  expect(added).toHaveBeenCalledTimes(1);      // nor does it get the texts again each time
});
