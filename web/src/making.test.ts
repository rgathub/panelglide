import { expect, test } from "vitest";
import { fitted, frameOf, fromRight, HEIGHT, inkOn, moved, palette, placed, settled, smallest, STYLES, WIDTH } from "./making";

const FRAME = { w: 1200, h: 1800 }, MIDDLE = { x: 0.5, y: 0.5, zoom: 1 };
const pixels = (...some: [number, number, number, number][]) => new Uint8ClampedArray(some.flatMap(([n, r, g, b]) => Array.from({ length: n }, () => [r, g, b, 255]).flat()));

test("a picture fills its frame, whatever its shape", () => {
  expect(placed({ w: 600, h: 600 }, FRAME, MIDDLE)).toEqual({ x: -300, y: 0, w: 1800, h: 1800 });
  expect(placed({ w: 100, h: 300 }, FRAME, MIDDLE)).toEqual({ x: 0, y: -900, w: 1200, h: 3600 });
});

test("it cannot be moved so far that its edge shows", () => {
  const wide = { w: 600, h: 600 };
  expect(placed(wide, FRAME, { x: 0, y: 0, zoom: 1 }).x).toBe(0);
  expect(placed(wide, FRAME, { x: 1, y: 1, zoom: 1 })).toMatchObject({ x: -600, y: 0 });
});

test("at the smallest size all of it shows, in the middle", () => {
  const wide = { w: 600, h: 300 }, zoom = smallest(wide, FRAME);
  expect(placed(wide, FRAME, { x: 0, y: 1, zoom })).toEqual({ x: 0, y: 600, w: 1200, h: 600 });
  expect(smallest({ w: 2, h: 3 }, FRAME)).toBeCloseTo(1);
});

test("dragging moves the picture with the pointer, and back at once after an edge", () => {
  const wide = { w: 600, h: 600 }, one = moved(wide, FRAME, MIDDLE, 90, 0);
  expect(placed(wide, FRAME, one).x).toBeCloseTo(-210);
  const far = moved(wide, FRAME, MIDDLE, 5000, 0);
  expect(placed(wide, FRAME, far).x).toBeCloseTo(0);
  expect(placed(wide, FRAME, moved(wide, FRAME, far, -100, 0)).x).toBeCloseTo(-100);
  expect(settled(wide, FRAME, { x: -3, y: 9, zoom: 1 })).toEqual({ x: 1 / 3, y: 0.5, zoom: 1 });
});

test("four different colours, the strong ones of the picture first", () => {
  const found = palette(pixels([500, 250, 250, 250], [300, 200, 30, 30], [100, 30, 60, 200], [90, 34, 62, 198]));
  expect(found).toHaveLength(4);
  expect(new Set(found).size).toBe(4);
  expect(found[0]).toBe("#c81e1e");
  expect(found.slice(0, 3).some((c) => /^#(1e|1f|20)3[cd]c[78]$/.test(c))).toBe(true);
});

test("a black and white picture, or none, has four colours too", () => {
  for (const data of [pixels([50, 255, 255, 255], [50, 0, 0, 0]), pixels()]) expect(new Set(palette(data)).size).toBe(4);
});

test("text can be read on any colour", () => {
  const light = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
    .reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i]!, 0);
  for (let i = 0; i < 4096; i += 7) {
    const ground = `#${[i >> 8, (i >> 4) & 15, i & 15].map((v) => (v * 17).toString(16).padStart(2, "0")).join("")}`;
    const [a, b] = [light(ground), light(inkOn(ground))].sort((x, y) => y - x) as [number, number];
    expect((a + 0.05) / (b + 0.05)).toBeGreaterThanOrEqual(4.5);
  }
});

const measure = (text: string, size: number) => [...text].length * size * 0.5;

test("a title is as large as it can be", () => {
  expect(fitted("Lost Girls", { w: 1000, h: 400 }, [200, 100, 50], measure)).toEqual({ size: 200, lines: ["Lost Girls"] });
  expect(fitted("The Long Night of the Watch", { w: 1000, h: 400 }, [200, 100, 50], measure)).toEqual({ size: 100, lines: ["The Long Night of", "the Watch"] });
});

test("a title too long for any size is cut, never out of its place", () => {
  for (const text of ["word ".repeat(200), "W".repeat(500), "漫".repeat(300), "👩‍🚀".repeat(200)]) {
    const { size, lines } = fitted(text, { w: 1000, h: 120 }, [100, 50], measure);
    expect(size).toBe(50);
    expect(lines).toHaveLength(2);
    expect(lines.every((l) => measure(l, size) <= 1000)).toBe(true);
    expect(lines.at(-1)).toMatch(/…$/);
  }
  expect(fitted("  ", { w: 1000, h: 120 }, [50], measure).lines).toEqual([]);
});

test("a title without spaces goes on at the next line between two words, and stays large", () => {
  const { size, lines } = fitted("鋼の錬金術師と賢者の石を求めて", { w: 1000, h: 440 }, [200, 100, 50], (t, s) => [...t].length * s);
  expect(size).toBe(100);
  expect(lines.join("")).toBe("鋼の錬金術師と賢者の石を求めて");
  expect(lines.length).toBeGreaterThan(1);
  expect(lines.some((l) => l.endsWith("錬") || l.endsWith("賢"))).toBe(false);
  for (const text of ["進撃の「巨人」、始まり。終わり！", "ドラえもん（新装版）"]) {
    for (let w = 500; w <= 900; w += 100) {
      const found = fitted(text, { w, h: 5000 }, [100], (t, s) => [...t].length * s).lines;
      expect(found.join("")).toBe(text);
      expect(found.every((l) => !/^[」、。！）]/.test(l) && !/[「（]$/.test(l))).toBe(true);
    }
  }
});

test("a line does not begin with a small kana", () => {
  for (let w = 300; w <= 900; w += 100) {
    const { lines } = fitted("きゃっとファイトシャッフル", { w, h: 5000 }, [100], (t, s) => [...t].length * s);
    expect(lines.join("")).toBe("きゃっとファイトシャッフル");
    if (w >= 500) expect(lines.every((l) => !/^[ゃっァッャー]/.test(l))).toBe(true);
  }
});

test("a browser that cannot tell words apart still draws every title", () => {
  const { Segmenter } = Intl;
  try {
    delete (Intl as { Segmenter?: unknown }).Segmenter;
    for (const text of ["進撃の巨人、始まり", "การผจญภัย", "W".repeat(30)]) expect(fitted(text, { w: 500, h: 5000 }, [100], (t, s) => [...t].length * s).lines.join("")).toBe(text);
  } finally {
    (Intl as { Segmenter?: unknown }).Segmenter = Segmenter;
  }
});

test("only scripts without spaces are broken inside a word", () => {
  const { size, lines } = fitted("Spider-Man", { w: 300, h: 5000 }, [100, 50], measure);
  expect([size, lines]).toEqual([50, ["Spider-Man"]]);
  expect(fitted("NARUTO 疾風伝", { w: 350, h: 5000 }, [100], measure).lines).toEqual(["NARUTO", "疾風伝"]);
});

test("a cut never splits a letter from its marks", () => {
  const whole = new Set(["👩‍🚀"]);
  const { lines } = fitted("👩‍🚀".repeat(9), { w: 400, h: 5000 }, [100], (t, s) => [...t].length * s);
  const seen = [...new Intl.Segmenter("en", { granularity: "grapheme" }).segment(lines.join("|"))].map((g) => g.segment).filter((g) => g !== "|");
  expect(seen.every((g) => whole.has(g))).toBe(true);
});

test("Arabic and Hebrew start at the right", () => {
  for (const text of ["مغامرات سندباد", "שלום", "2 مغامرات", "١٢ مغامرات", "«سندباد» Tintin"]) expect(fromRight(text)).toBe(true);
  for (const text of ["Tintin سندباد", "鋼の錬金術師", "नागराज", "12", "١٩٨٤ Tintin", ""]) expect(fromRight(text)).toBe(false);
});

test("every style keeps its picture on the cover", () => {
  for (const [style] of STYLES) {
    const f = frameOf(style);
    if (style === "title") expect(f).toBeNull();
    else expect(f!.x >= 0 && f!.y >= 0 && f!.x + f!.w <= WIDTH && f!.y + f!.h <= HEIGHT).toBe(true);
  }
});
