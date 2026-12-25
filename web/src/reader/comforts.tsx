/** Small things the reader of comics and the one of books share: brightness, starting over, reading without saving, and the list of keys. */
import { t } from "../i18n";
import type { ComponentChildren, RefObject } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";
import { DARKEST, remember, settings } from "../settings";
import { ago } from "../time";
import type { OpenComic } from "../types";

/** Back or Next: a word, or an arrow on a phone. */
export const Turn = ({ name, left }: { name: string; left: boolean }) => (
  <><svg viewBox="0 0 24 24" aria-hidden="true"><path d={left ? "m15 5-7 7 7 7" : "m9 5 7 7-7 7"} /></svg><span>{name}</span></>
);

/** How dark the pages are on this device. */
export function useDim() {
  const [dim, setDim] = useState(settings.dim);
  return [dim, (next: number) => { remember({ dim: next }); setDim(next); }] as const;
}

/** Over the pages, and under the controls. */
export const Dimmer = ({ dim }: { dim: number }) => <div class="dimmer" aria-hidden="true" style={{ opacity: dim / 100 }} />;

/** What both have in their ⋮ menu. */
export function Comforts({ dim, onDim, silent, onSilent, onKeys }: { dim: number; onDim: (dim: number) => void; silent: boolean; onSilent: (on: boolean) => void; onKeys: () => void }) {
  return (
    <>
      <label class="always"><input type="checkbox" checked={silent} onChange={(e) => onSilent(e.currentTarget.checked)} />{t("Do not save this time")}</label>
      <label class="bright">{t("Brightness")}<input type="range" min={100 - DARKEST} max={100} step={5} value={100 - dim} aria-valuetext={`${100 - dim}%`} onInput={(e) => onDim(100 - Number(e.currentTarget.value))} /></label>
      <button class="button mouse" onClick={onKeys}>{t("Keys")}</button>
    </>
  );
}

/** Something to answer before one reads on. What is under it has to be inert. */
function Over({ name, main, children }: { name: string; main: RefObject<HTMLButtonElement | null>; children: ComponentChildren }) {
  useEffect(() => main.current?.focus(), []);
  return <div class="over"><section role="dialog" aria-modal="true" aria-label={name}><h2>{name}</h2>{children}</section></div>;
}

export function StartOver({ comic, onContinue, onAgain }: { comic: OpenComic; onContinue: () => void; onAgain: () => void }) {
  const main = useRef<HTMLButtonElement>(null), { place, updated } = comic;
  const where = comic.kind !== "book" ? ` on page ${Math.min(place!.page + 1, comic.pages.length)} of ${comic.pages.length}` : place!.share != null ? ` at ${Math.round(place!.share * 100)}%` : "";
  return (
    <Over name="Start over?" main={main}>
      <p>You stopped{where}{where && ","} {ago(updated!)}.</p>
      <div class="actions"><button class="button main" ref={main} onClick={onContinue}>{t("Continue")}</button><button class="button" onClick={onAgain}>{t("Start over")}</button></div>
    </Over>
  );
}

export function Keys({ book, rtl, onClose }: { book: boolean; /** The next page is on the left. */ rtl: boolean; onClose: () => void }) {
  const main = useRef<HTMLButtonElement>(null), [on, off] = rtl ? ["←", "→"] : ["→", "←"];
  const keys: [string[], string][] = [
    [[on, "Space", "Page Down"], "Next"], [[off, "Shift + Space", "Page Up"], "Back"], [["↑", "↓"], "Scroll, where pages scroll"],
    [["Home", "End"], book ? "First or last chapter" : "First or last page"], [["B"], "Add or remove a bookmark"],
    ...(book ? [[["/"], "Search in the book"] as [string[], string]] : []), [["M"], "Show or hide the controls"], [["?"], "Show these keys"], [["Esc"], "Close"],
  ];
  return (
    <Over name="Keys" main={main}>
      <dl class="keys">{keys.map(([names, does]) => <div key={does}><dt>{names.map((n) => <kbd key={n}>{n}</kbd>)}</dt><dd>{does}</dd></div>)}</dl>
      <div class="actions"><button class="button main" ref={main} onClick={onClose}>{t("Close keys")}</button></div>
    </Over>
  );
}
