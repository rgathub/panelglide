/** The highlights in the text of a book. They are drawn over it by the browser, so the text itself stays as it is. */
import { t } from "../i18n";
import { useState } from "preact/hooks";
import { NoteForm } from "../screens/bookmarks";
import { placeOf, rangeOf } from "../text";
import { COLORS, type Light } from "../types";

export const CAN_LIGHT = "highlights" in CSS && typeof Highlight === "function";
export const LONGEST = 5000;
export type Lit = { id: string; range: Range };
type Color = Light["color"];

/** Draws those of this chapter, and what was searched for. Returns where each is. */
export function draw(root: HTMLElement | null, lights: Light[], found: { start: number; end: number } | null): Lit[] {
  if (!CAN_LIGHT) return [];
  const text = lights.length ? root?.textContent ?? "" : "", ranges = new Map<string, Range[]>(), lit: Lit[] = [];
  for (const h of root ? lights : []) {
    const place = placeOf(text, h), range = place && rangeOf(root!, place.start, place.end);
    if (!range) continue;
    lit.push({ id: h.id, range });
    ranges.set(h.color, [...(ranges.get(h.color) ?? []), range]);
  }
  for (const color of COLORS) CSS.highlights.set(`lit-${color}`, new Highlight(...(ranges.get(color) ?? [])));
  const here = root && found && rangeOf(root, found.start, found.end), shown = new Highlight(...(here ? [here] : []));
  shown.priority = 1;
  CSS.highlights.set("lit-found", shown);
  return lit;
}

/** The highlight at this point of the screen. */
export const litAt = (lit: Lit[], x: number, y: number) =>
  lit.findLast(({ range }) => [...range.getClientRects()].some((r) => x >= r.left && x <= r.right && y >= r.top - 2 && y <= r.bottom + 2))?.id;

/** What each is called, and what picking it does. */
const NAMES: Record<Color, [name: string, pick: string]> = {
  yellow: [t("Yellow"), t("Highlight in yellow")], green: [t("Green"), t("Highlight in green")], blue: [t("Blue"), t("Highlight in blue")], pink: [t("Pink"), t("Highlight in pink")],
};

export function Colors({ now, onPick }: { now?: Color; onPick: (color: Color) => void }) {
  return (
    <span class="colors" role="group" aria-label={t("Color")}>
      {COLORS.map((c) => <button key={c} class={`color ${c}`} aria-label={NAMES[c][now ? 0 : 1]} aria-pressed={now ? now === c : undefined} onClick={() => onPick(c)} />)}
    </span>
  );
}

/** One highlight: its color and note. */
export function LightBox({ light, high, onChange, onClose }: { light: Light; /** At the top of the screen. */ high: boolean; onChange: (light: Light | null) => void; onClose: () => void }) {
  const [writing, setWriting] = useState(false);
  return (
    <div class={high ? "note lit-note" : "note lit-note low"} role="dialog" aria-label={t("Highlight")}>
      {writing ? <NoteForm note={light.note} onSave={(note) => { setWriting(false); onChange({ ...light, note }); }} onCancel={() => setWriting(false)} /> : (
        <>
          {light.note && <p>{light.note}</p>}
          <Colors now={light.color} onPick={(color) => onChange({ ...light, color })} />
          <button class="button" onClick={() => setWriting(true)}>{light.note ? t("Change note") : t("Add note")}</button>
          <button class="button" onClick={() => onChange(null)}>{t("Remove")}</button>
          <button class="button" onClick={onClose}>{t("Done")}</button>
        </>
      )}
    </div>
  );
}
