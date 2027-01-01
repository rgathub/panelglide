/** Small things the reader of comics and the one of books share: brightness, starting over, reading without saving, and the list of keys. */
import { t } from "../i18n";
import type { ComponentChildren, RefObject } from "preact";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";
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

const emptied = () => { if (document.fullscreenElement) void document.exitFullscreen().catch(() => {}); };

/** Whether the app fills the screen, and a switch for it. */
export function useFull() {
  const [full, setFull] = useState(!!document.fullscreenElement);
  useEffect(() => {
    const look = () => setFull(!!document.fullscreenElement);
    look();
    document.addEventListener("fullscreenchange", look);
    return () => document.removeEventListener("fullscreenchange", look);
  }, []);
  // All of the app, not only the reader, or the next title would end it. A browser can refuse, and then nothing happens
  return [full, () => { if (document.fullscreenElement) emptied(); else if (document.fullscreenEnabled) void document.documentElement.requestFullscreen().catch(() => {}); }] as const;
}

/** Going on to the next title keeps the full screen, and leaving the reader ends it, also when that title did not open. */
export const useFullUntilLeft = () => useEffect(() => () => { if (!location.hash.startsWith("#/read/")) emptied(); }, []);

/** Not where the browser cannot do it, as on an iPhone. */
export const Fill = ({ full, onFill }: { full: boolean; onFill: () => void }) => !document.fullscreenEnabled ? null : (
  <button class="button icon to-fill" aria-label={t("Full screen")} title={t("Full screen")} aria-pressed={full} onClick={onFill}>
    <svg viewBox="0 0 24 24" aria-hidden="true"><path d={full ? "M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5" : "M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"} /></svg>
  </button>
);

/** A slider with its name, in the ⋮ menu. */
export const Slide = ({ name, says, onChange, ...range }: { name: string; says: string; min: number; max: number; step: number; value: number; onChange: (value: number) => void }) => (
  <label class="bright">{name}<input type="range" {...range} aria-valuetext={says} onInput={(e) => onChange(Number(e.currentTarget.value))} /></label>
);

/** Over the pages, and under the controls. */
export const Dimmer = ({ dim }: { dim: number }) => <div class="dimmer" aria-hidden="true" style={{ opacity: dim / 100 }} />;

/** What both have in their ⋮ menu. */
export function Comforts({ full, onFill, dim, onDim, silent, onSilent, onKeys }: { full: boolean; onFill: () => void; dim: number; onDim: (dim: number) => void; silent: boolean; onSilent: (on: boolean) => void; onKeys: () => void }) {
  return (
    <>
      <label class="always"><input type="checkbox" checked={silent} onChange={(e) => onSilent(e.currentTarget.checked)} />{t("Do not save this time")}</label>
      <Slide name={t("Brightness")} says={`${100 - dim}%`} min={100 - DARKEST} max={100} step={5} value={100 - dim} onChange={(light) => onDim(100 - light)} />
      {document.fullscreenEnabled && <button class="button fill-here" aria-pressed={full} onClick={onFill}>{t("Full screen")}</button>}
      <button class="button mouse" onClick={onKeys}>{t("Keys")}</button>
    </>
  );
}

/** Something to answer before one reads on. What is under it has to be inert. */
function Over({ name, main, children }: { name: string; main: RefObject<HTMLButtonElement | null>; children: ComponentChildren }) {
  useLayoutEffect(() => main.current?.focus(), []);      // before it shows, so that a key pressed at once goes to it
  return <div class="over"><section role="dialog" aria-modal="true" aria-label={name}><h2>{name}</h2>{children}</section></div>;
}

export function StartOver({ comic, onContinue, onAgain }: { comic: OpenComic; onContinue: () => void; onAgain: () => void }) {
  const main = useRef<HTMLButtonElement>(null), { place, updated } = comic;
  const when = ago(updated!);
  const stopped = comic.kind !== "book" ? t("You stopped on page {{page}} of {{total}}, {{when}}.", { page: String(Math.min(place!.page + 1, comic.pages.length)), total: String(comic.pages.length), when })
    : place!.share != null ? t("You stopped at {{percent}}%, {{when}}.", { percent: String(Math.round(place!.share * 100)), when }) : t("You stopped {{when}}.", { when });
  return (
    <Over name={t("Start over?")} main={main}>
      <p>{stopped}</p>
      <div class="actions"><button class="button main" ref={main} onClick={onContinue}>{t("Continue")}</button><button class="button" onClick={onAgain}>{t("Start over")}</button></div>
    </Over>
  );
}

export function Keys({ book, rtl, onClose }: { book: boolean; /** The next page is on the left. */ rtl: boolean; onClose: () => void }) {
  const main = useRef<HTMLButtonElement>(null), [on, off] = rtl ? ["←", "→"] : ["→", "←"];
  const keys: [string[], string][] = [
    [[on, t("Space"), t("Page Down")], t("Next")], [[off, t("Shift + Space"), t("Page Up")], t("Back")], [["↑", "↓"], t("Scroll, where pages scroll")],
    [["Home", "End"], book ? t("First or last chapter") : t("First or last page")], [["B"], t("Add or remove a bookmark")],
    ...(book ? [[["/"], t("Search in the book")] as [string[], string]] : [[["P"], t("Start or pause auto-read")] as [string[], string]]), [["M"], t("Show or hide the controls")], ...(document.fullscreenEnabled ? [[["F"], t("Full screen on or off")] as [string[], string]] : []), [["?"], t("Show these keys")], [["Esc"], t("Close")],
  ];
  return (
    <Over name={t("Keys")} main={main}>
      <dl class="keys">{keys.map(([names, does]) => <div key={does}><dt>{names.map((n) => <kbd key={n}>{n}</kbd>)}</dt><dd>{does}</dd></div>)}</dl>
      <div class="actions"><button class="button main" ref={main} onClick={onClose}>{t("Close keys")}</button></div>
    </Over>
  );
}
