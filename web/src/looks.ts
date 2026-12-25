/** The colors of the app. Slate and Wood are in style.css; the other looks, and those people make, are worked out here from a few colors. */
import { t } from "./i18n";

/** A look someone made. Colors are #rrggbb. */
export type Own = { name: string; background: string; text: string; accent: string; shelf: string };
type Colors = Omit<Own, "name"> & { frame?: string; field?: string; soft?: string; onAccent?: string };

export const LOOKS = {
  daylight: { background: "#eef1f4", frame: "#ffffff", field: "#ffffff", text: "#1c232b", soft: "#515c69", accent: "#0b6286", onAccent: "#ffffff", shelf: "#b4bfca" },
  midnight: { background: "#000000", frame: "#0a0a0a", field: "#141414", text: "#ecebe8", soft: "#a3a3a3", accent: "#f2b84b", onAccent: "#1d1400", shelf: "#2e2e2e" },
  newsprint: { background: "#e9e4d6", frame: "#dcd5c3", field: "#f6f2e7", text: "#231f1a", soft: "#5a5246", accent: "#a3271c", onAccent: "#ffffff", shelf: "#b3a68a" },
} satisfies Record<string, Colors>;
export const LOOK_NAMES = { slate: t("Slate"), wood: t("Wood"), daylight: t("Daylight"), midnight: t("Midnight"), newsprint: t("Newsprint") };

/** The least that text needs to be read well. */
export const LEAST = 4.5;

const parts = (color: string) => [1, 3, 5].map((i) => parseInt(color.slice(i, i + 2), 16));
/** `share` of `b` in `a`. */
export const mix = (a: string, b: string, share: number) => `#${parts(a).map((v, i) => Math.round(v + (parts(b)[i]! - v) * share).toString(16).padStart(2, "0")).join("")}`;

function light(color: string) {
  const [r, g, b] = parts(color).map((v) => (v / 255 <= 0.04045 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4)) as [number, number, number];
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
export function contrast(a: string, b: string) {
  const [low, high] = [light(a), light(b)].sort((x, y) => x - y) as [number, number];
  return (high + 0.05) / (low + 0.05);
}

const isLight = (c: Pick<Colors, "background" | "text">) => light(c.background) > light(c.text);
/** What text is on. */
const grounds = (s: Record<string, string>) => [s["--bg"]!, s["--frame"]!, s["--field"]!, s["--ledge"]!];

/** Every color of the app, as the names in style.css. */
export function shades(c: Colors) {
  const day = isLight(c), { background: bg, text, accent, shelf } = c;
  const found = {
    "--bg": bg, "--frame": c.frame ?? (day ? mix(bg, text, 0.06) : mix(bg, "#000000", 0.3)), "--field": c.field ?? (day ? mix(bg, "#ffffff", 0.6) : mix(bg, "#000000", 0.45)),
    "--ledge": mix(bg, text, day ? 0.1 : 0.16), "--text": text, "--soft": c.soft ?? "", "--accent": accent,
    "--on-accent": c.onAccent ?? (contrast(accent, "#ffffff") > contrast(accent, "#101418") ? "#ffffff" : "#101418"),
    "--finished": day ? "#3f7a2a" : "#83bd6b", "--bad": day ? "#a02c14" : "#f0a08c", "--star": day ? "#8a5d00" : "#f2c14e", "--story": mix(text, bg, 0.1),
    "--shelf": shelf, "--shelf-top": mix(shelf, "#ffffff", 0.14), "--shelf-low": mix(shelf, "#000000", 0.24), "--shelf-line": mix(shelf, "#ffffff", 0.2),
    "--nav": mix(bg, c.frame ?? text, c.frame ? 0.5 : 0.03), "--hair": mix(bg, text, day ? 0.13 : 0.16),
    "--l0": mix(bg, text, 0.09), "--l1": mix(bg, accent, 0.3), "--l2": mix(bg, accent, 0.52), "--l3": mix(bg, accent, 0.76), "--l4": accent,
    "color-scheme": day ? "light" : "dark",
  };
  /** As it is, or as much nearer to the text as it takes to be seen. */
  const seen = (ink: string, least: number, on: string[]) => {
    for (let share = 0; share < 1; share += 0.05) if (on.every((g) => contrast(mix(ink, text, share), g) >= least)) return mix(ink, text, share);
    return text;
  };
  found["--bad"] = seen(found["--bad"], LEAST, grounds(found));
  found["--finished"] = seen(found["--finished"], 3, [bg]);
  found["--star"] = seen(found["--star"], 3, grounds(found));
  // As pale as can still be read
  for (let share = 0.35; !found["--soft"]; share -= 0.05) {
    const soft = mix(text, bg, Math.max(share, 0));
    if (share <= 0 || grounds(found).every((on) => contrast(soft, on) >= LEAST)) found["--soft"] = soft;
  }
  return found;
}

/** Which of the colors would be hard to read. */
export function unreadable(own: Own): ("text" | "accent")[] {
  const s = shades(own), hard = (ink: string) => grounds(s).some((on) => contrast(ink, on) < LEAST);
  return [...(hard(own.text) ? ["text" as const] : []), ...(hard(own.accent) ? ["accent" as const] : [])];
}

/** The same look with the nearest text and accent that can be read. On a middling background none can, so that one moves too. */
export function mended(own: Own): Own {
  const nearest = (look: Own, what: "text" | "accent") => {
    for (let share = 0; share <= 1.001; share += 0.02) {
      for (const end of ["#ffffff", "#000000"]) {
        const next = { ...look, [what]: mix(look[what], end, Math.min(share, 1)) };
        if (!unreadable(next).includes(what)) return next;
      }
    }
    return look;
  };
  const end = isLight(own) ? "#ffffff" : "#000000";
  let good = own;
  for (let share = 0; share <= 1.001; share += 0.05) {
    good = nearest(nearest({ ...own, background: mix(own.background, end, Math.min(share, 1)) }, "text"), "accent");
    if (!unreadable(good).length) break;
  }
  return good;
}

const MARK = "PanelGlide look: ";
export const asText = ({ name, background, text, accent, shelf }: Own) => `${MARK}${name} ${background} ${text} ${accent} ${shelf}`;
export function fromText(text: string): Own | null {
  const found = /^PanelGlide look:\s*(\S.*?)\s+(#[0-9a-f]{6}) (#[0-9a-f]{6}) (#[0-9a-f]{6}) (#[0-9a-f]{6})$/i.exec(text.trim());
  if (!found) return null;
  const [name, ...colors] = found.slice(1) as [string, ...string[]];
  const [background, ink, accent, shelf] = colors.map((c) => c.toLowerCase()) as [string, string, string, string];
  return { name: name.slice(0, 60), background, text: ink, accent, shelf };
}
