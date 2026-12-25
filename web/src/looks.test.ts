import { describe, expect, it } from "vitest";
import { asText, contrast, fromText, LEAST, LOOKS, mended, type Own, shades, unreadable } from "./looks";

const own = (change: Partial<Own> = {}): Own => ({ name: "Mine", background: "#262b34", text: "#eeebe3", accent: "#8fd0ea", shelf: "#3d4654", ...change });

describe("contrast", () => {
  it("is from 1 to 21, either way round", () => {
    expect(contrast("#000000", "#ffffff")).toBeCloseTo(21);
    expect(contrast("#ffffff", "#000000")).toBeCloseTo(21);
    expect(contrast("#777777", "#777777")).toBe(1);
  });
});

describe("the looks that come with the app", () => {
  for (const [id, look] of Object.entries(LOOKS)) {
    it(`${id} can be read everywhere`, () => {
      const s = shades(look);
      for (const on of ["--bg", "--frame", "--field"] as const) {
        for (const ink of ["--text", "--soft", "--accent"] as const) expect(contrast(s[ink], s[on]), `${ink} on ${on}`).toBeGreaterThanOrEqual(5);
        for (const ink of ["--bad", "--star", "--finished"] as const) expect(contrast(s[ink], s[on]), `${ink} on ${on}`).toBeGreaterThanOrEqual(ink === "--bad" ? LEAST : 3);
      }
      expect(contrast(s["--accent"], s["--ledge"])).toBeGreaterThanOrEqual(LEAST);
      expect(contrast(s["--on-accent"], s["--accent"])).toBeGreaterThanOrEqual(5);
    });
  }
  it("know whether they are light", () => {
    expect(Object.entries(LOOKS).filter(([, l]) => shades(l)["color-scheme"] === "light").map(([id]) => id)).toEqual(["daylight", "newsprint"]);
  });
});

describe("a look of one's own", () => {
  it("is fine when all can be read", () => expect(unreadable(own())).toEqual([]));
  it("tells what cannot be read", () => {
    expect(unreadable(own({ text: "#4a4f58" }))).toContain("text");
    expect(unreadable(own({ accent: "#30353e" }))).toEqual(["accent"]);
  });
  it("offers the nearest colors that work", () => {
    for (const bad of [own({ text: "#4a4f58" }), own({ accent: "#30353e" }), own({ background: "#f4f0e0", text: "#c0b8a0", accent: "#f0d060" })]) {
      const good = mended(bad);
      expect(unreadable(good), JSON.stringify(good)).toEqual([]);
      expect(good.background).toBe(bad.background);
    }
    expect(mended(own())).toEqual(own());
  });
  it("moves a middling background too, as nothing can be read on it", () => {
    const good = mended(own({ background: "#808080", text: "#909090", accent: "#707070" }));
    expect(unreadable(good)).toEqual([]);
    expect(good.background).not.toBe("#808080");
  });
});

describe("a look as text", () => {
  it("comes back as it was", () => expect(fromText(asText(own({ name: "Näme, with; signs: #1" })))).toEqual(own({ name: "Näme, with; signs: #1" })));
  it("takes spaces and capitals", () => expect(fromText(`  ${asText(own()).toUpperCase().replace("MINE", "Mine")} \n`)).toEqual(own()));
  it("refuses anything else", () => {
    for (const text of ["", "Mine", "PanelGlide look: Mine #262b34 #eeebe3 #8fd0ea", "PanelGlide look: Mine #262b34 #eeebe3 #8fd0ea url(x)", "PanelGlide look: #262b34 #eeebe3 #8fd0ea #3d4654"]) expect(fromText(text), text).toBeNull();
  });
});

it("problems and the finished mark can be seen on any look that can be saved", () => {
  for (const [background, text] of [["#a0c0ff", "#000000"], ["#7a1010", "#ffffff"], ["#e8b0a0", "#000000"], ["#103020", "#ffffff"]] as const) {
    const s = shades(mended({ name: "x", background, text, accent: text, shelf: background }));
    for (const on of ["--bg", "--frame", "--field"] as const) expect(contrast(s["--bad"]!, s[on]!)).toBeGreaterThanOrEqual(LEAST);
    expect(contrast(s["--finished"]!, s["--bg"]!)).toBeGreaterThanOrEqual(3);
  }
});
