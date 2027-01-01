import { across as laid, down as lower, type Hold, STEP } from "../across";
import { clearOf } from "../down";
import { t } from "../i18n";
import type { RefObject } from "preact";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";
import { api, pageUrl } from "../api";
import { marginsOf } from "../margins";
import { type Frame, frame, MAX_SCALE, type Size } from "../steps";
import { screenSize, sharpFor, wideOf, widthFor } from "./width";
import type { Box, Comic, Page } from "../types";

export type Ready = "loading" | "shown" | "failed";
/** Darker than this, one sees which panel it is without a line around it. */
const PLAIN = 40;
type Free = { x: number; y: number; scale: number };
/** `cut` is what is shown of it: all with null, and undefined until its margins are known. */
export type Sheet = { page: Page | undefined; number: number; cut?: Box | null };
type Props = {
  comic: Comic; /** The pages from left to right: one, or two side by side. */ sheets: Sheet[]; box: Box | null; /** The box is a part of a column, and no line of it is to be passed unseen behind the controls. */ lines?: boolean; full: boolean; /** Whether the controls show, which a whole page is not to be behind. */ bars: boolean;
  /** How dark it is around the box, in percent. */ around: number; /** Whether all that is to be seen has loaded, or cannot be. */ onReady: (ready: Ready) => void;
  /** The size of a page that came without one. */ onSize: (number: number, size: Size) => void;
  /** What is left of a page without its margins. */ onCut: (number: number, cut: Box | null) => void;
  /** In Page width: what stays from page to page, and whether the page opens at its end. */ wide?: { hold: Hold; end: boolean; onHold: (hold: Hold) => void }; handle?: RefObject<Staged | null>;
  onTap: (x: number) => void; onInput: () => void; onSkip: () => void; onBack: () => void; onClose: () => void;
};

/** Goes down the page by this part of a screen, or up. False if it is at its end already, or has none below. In a part of a column, to what the controls cover. */
export type Staged = { /** Goes down by this part of a screen. `covered`: the controls stay over the page. False at its end. */ by: (part: number, covered: boolean) => boolean; /** Back to the top of the page. */ start: () => void };

/** The picture of one page. Without a page, for the second of only one, it does nothing. */
export function usePicture(comic: Comic, sheet: Sheet | undefined, full: boolean, half: boolean, onSize: Props["onSize"], /** How wide it is shown, if that does not follow from the screen. */ across?: number) {
  const page = sheet?.page, number = sheet?.number ?? 0;
  const [size, setSize] = useState<Size | null>(page?.width && page.height ? { w: page.width, h: page.height } : null);
  const [width, setWidth] = useState(() => (across ? sharpFor(page, across) : widthFor(page, full, half)));
  const [source, setSource] = useState(() => pageUrl(comic, number, width));
  const [state, setState] = useState<"loading" | "shown" | "failed">(sheet ? "loading" : "shown");
  const [tries, setTries] = useState(0), picture = useRef<HTMLImageElement | null>(null);
  const load = () => {
    setState("loading");
    setTries((n) => n + 1);
    setSource(`${pageUrl(comic, number, width)}&try=${Date.now()}`);
  };
  const failed = async () => {
    if (tries) return setState("failed");
    try {
      await api("status");   // if the session has ended, this waits for the sign-in
      load();
    } catch {
      setState("failed");
    }
  };
  const loaded = (image: HTMLImageElement) => {
    picture.current = image;
    const found = { w: image.naturalWidth, h: image.naturalHeight };
    if (!size) { setSize(found); onSize(number, found); }
    setState("shown");
  };
  return { sheet, size, width, setWidth, source, setSource, state, load, failed, loaded, picture };
}

/** Looks for the margins of a picture once it is there, if they are wanted. Nothing is painted before. */
export function useCut({ sheet, state, picture }: ReturnType<typeof usePicture>, onCut: Props["onCut"]) {
  const wanted = !!sheet && sheet.cut === undefined && state === "shown";
  useLayoutEffect(() => { if (wanted && picture.current) onCut(sheet!.number, marginsOf(picture.current)); }, [wanted]);
}

/** The picture of a page, or what is left of it. */
export function Picture({ of, sync, style }: { of: ReturnType<typeof usePicture>; sync?: boolean; style?: { width: string } }) {
  const cut = of.sheet?.cut;
  return (
    <span class="cut" style={style}>
      <img src={of.source} alt={t("Page {{number}}", { number: String(of.sheet!.number + 1) })} draggable={false} decoding={sync ? "sync" : undefined} onError={of.failed} onLoad={(e) => of.loaded(e.currentTarget)}
        style={cut === undefined ? { visibility: "hidden" } : cut ? { position: "absolute", left: `${(-100 * cut.x) / cut.w}%`, top: `${(-100 * cut.y) / cut.h}%`, width: `${100 / cut.w}%`, height: `${100 / cut.h}%` } : undefined} />
    </span>
  );
}

/** Enlarged further than the picture is sharp: fetches a better one, and swaps it in once it is ready. `shown` is its width on the screen. */
export function useSharp(comic: Comic, { sheet, width, setWidth, setSource, state }: ReturnType<typeof usePicture>, shown: number) {
  const wanted = sheet && shown ? sharpFor(sheet.page, shown) : 0;
  useEffect(() => {
    if (wanted <= width || state !== "shown") return;
    let current = true;
    const timer = setTimeout(() => {
      const image = new Image();
      image.src = pageUrl(comic, sheet!.number, wanted);
      image.decode().then(() => { if (current) { setWidth(wanted); setSource(image.src); } }, () => {});
    }, 250);
    return () => { current = false; clearTimeout(timer); };
  }, [wanted, width, state]);
}

/** One page, or two side by side: glides to the box, and can be zoomed and moved by hand. Give it a new key for other pages. */
export function Stage({ comic, sheets, box, lines, full, bars, around, wide, handle, onReady, onSize, onCut, onTap, onInput, onSkip, onBack, onClose }: Props) {
  const [screen, setScreen] = useState(screenSize);
  const pair = sheets.length > 1;
  const one = usePicture(comic, sheets[0], full, pair, onSize, wide && wideOf(wide.hold.scale)), other = usePicture(comic, sheets[1], full, pair, onSize);
  const pictures = pair ? [one, other] : [one];
  useCut(one, onCut);
  useCut(other, onCut);
  const ready = pictures.find((p) => p.state === "failed")?.state ?? pictures.find((p) => p.state === "loading")?.state ?? "shown";
  useEffect(() => onReady(ready), [ready]);
  const left = ({ size, sheet }: typeof one) => size && { w: size.w * (sheet?.cut?.w ?? 1), h: size.h * (sheet?.cut?.h ?? 1) };
  // Two pages are as high as each other. Until both are known, one is taken to be like the other
  const known = left(one) ?? left(other), shapes = known ? pictures.map((p) => { const size = left(p) ?? known; return size.w / size.h; }) : [];
  const broad = shapes.reduce((sum, s) => sum + s, 0);
  const natural: Size | null = !known ? null : pair ? { w: broad * known.h, h: known.h } : known;
  const [free, setFree] = useState<Free | null>(null);
  const [from, setFrom] = useState<number | null>(null);
  /** How far a part of a column was moved, to show what the controls cover. */
  const [shift, setShift] = useState(0);
  const [glide, setGlide] = useState(false);
  const layer = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const resize = () => {
      const v = now.current;
      if (holding.current && v) setFrom((hidden.current().top - v.y) / (v.h * v.scale));      // the same lines stay on the screen
      setGlide(false);
      setFree(null);
      setScreen(screenSize());
    };
    addEventListener("resize", resize);
    return () => removeEventListener("resize", resize);
  }, []);

  // A panel is in the middle, and seldom reaches them. A page zoomed by hand stays where it is
  const [between, setBetween] = useState({ top: 0, bottom: 0 }), placed = useRef<boolean | null>(null), byHand = !!free;
  /** How much of the screen is behind the controls. */
  const behind = () => {
    const high = (which: string) => (bars ? layer.current!.closest(".reader")?.querySelector<HTMLElement>(`.controls.${which}`)?.offsetHeight ?? 0 : 0);
    return { top: high("upper"), bottom: high("lower") };
  };
  useLayoutEffect(() => {
    if (byHand) return;
    if (placed.current !== null && placed.current !== bars) setGlide(true);      // not for a new size of the window
    placed.current = bars;
    setBetween(behind());
  }, [bars, screen, byHand]);
  const clear = { w: screen.w, h: Math.max(1, screen.h - between.top - between.bottom) };
  const fitted = natural && (wide ? laid(natural, clear, wide.hold, wide.end, from) : frame(natural, box, box ? screen : clear));
  /** Where the box is on the screen, from top to bottom. */
  const spans = (f: Frame) => ({ top: f.y + box!.y * f.h * f.scale, high: box!.h * f.h * f.scale });
  const moved = fitted && box && lines && bars ? clearOf(spans(fitted).top, spans(fitted).high, screen.h, between) + shift : 0;
  const target: Frame | null = fitted && (box ? { ...fitted, y: fitted.y + moved } : { ...fitted, y: fitted.y + between.top });
  const view = target && { ...target, ...free };
  const now = useRef(view);
  now.current = view;

  // A new panel ends any zoom by hand, and glides there unless the page has only just opened
  const spot = box ? [box.x, box.y, box.w, box.h].join() : "";
  const opened = useRef(false);
  useLayoutEffect(() => {
    if (opened.current) setGlide(true);
    opened.current = true;
    setFree(null);
    setFrom(null);
  }, [spot, full, !!wide]);
  useLayoutEffect(() => setShift(0), [spot, bars, screen]);

  const holding = useRef(wide), hidden = useRef(behind);
  holding.current = wide;
  hidden.current = behind;
  useLayoutEffect(() => {
    if (!handle) return;
    handle.current = {
      by: (part, covered) => {
        const v = now.current;
        // A page that is not there yet has steps nobody knows of, and must not be passed unseen
        if (wide && !v) return part > 0 && ready === "loading";
        if (box && lines && bars && v) {
          const from = free && target ? target : v;       // a zoom by hand ends with the step
          const over = behind(), { top, high } = spans(from), room = innerHeight - over.top - over.bottom;
          const unseen = part > 0 ? top + high - (innerHeight - over.bottom) : over.top - top;
          if (unseen <= 1) return false;
          if (!covered) return true;       // the controls go, and it is all there
          const more = -Math.sign(part) * Math.min(unseen, STEP * room);
          now.current = { ...from, y: from.y + more };
          setGlide(true);
          setFree(null);
          setShift(shift + more);
          return true;
        }
        if (!wide || !v) return false;
        const over = behind(), y = lower(v, screenSize(), part, over, covered ? over : { top: 0, bottom: 0 });
        if (y === null) return false;
        now.current = { ...v, y };
        setGlide(true);
        setFree({ x: v.x, y, scale: v.scale });
        return true;
      },
      start: () => { setGlide(true); setFree(null); setFrom(null); },
    };
  });

  const across = (i: number) => (view && shapes[i] ? (view.w * view.scale * shapes[i]) / broad / (sheets[i]?.cut?.w ?? 1) : 0);
  useSharp(comic, one, across(0));
  useSharp(comic, other, across(1));

  // Before the page is painted, so that a quick second tap is not lost
  useLayoutEffect(() => {
    const el = layer.current!;
    const fingers = new Map<number, { x: number; y: number }>();
    let start: { x: number; y: number } | null = null, dragged = false;

    const zoom = (factor: number, at: { x: number; y: number }, move = { x: 0, y: 0 }) => {
      const v = now.current;
      if (!v) return;
      const scale = Math.min(MAX_SCALE, Math.max(1, v.scale * factor)), by = scale / v.scale;
      // The middle of the screen always stays on the page
      const hold = (value: number, size: number, length: number) => Math.min(length / 2, Math.max(length / 2 - size * scale, value));
      const x = hold(at.x + move.x - (at.x - v.x) * by, v.w, innerWidth);
      const y = hold(at.y + move.y - (at.y - v.y) * by, v.h, innerHeight);
      now.current = { ...v, x, y, scale };
      setGlide(false);
      setFree({ x, y, scale });
      holding.current?.onHold({ scale, x: (innerWidth / 2 - x) / (v.w * scale) });
    };
    /** Down the page, and no further than its end. */
    const scroll = (pixels: number) => {
      const v = now.current;
      if (!v) return;
      const { top, bottom } = hidden.current(), lowest = innerHeight - bottom - v.h * v.scale;
      if (lowest >= top) return;
      const y = Math.max(Math.min(v.y, lowest), Math.min(Math.max(v.y, top), v.y - pixels));
      now.current = { ...v, y };
      setGlide(false);
      setFree({ x: v.x, y, scale: v.scale });
    };
    const centre = () => {
      const all = [...fingers.values()];
      const x = all.reduce((s, f) => s + f.x, 0) / all.length, y = all.reduce((s, f) => s + f.y, 0) / all.length;
      return { x, y, spread: all.length > 1 ? Math.hypot(all[0]!.x - all[1]!.x, all[0]!.y - all[1]!.y) : 0 };
    };
    const down = (e: PointerEvent) => {
      if (e.button) return;
      onInput();
      el.setPointerCapture(e.pointerId);
      fingers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (fingers.size === 1) { start = { x: e.clientX, y: e.clientY }; dragged = false; } else dragged = true;
    };
    const move = (e: PointerEvent) => {
      if (!fingers.has(e.pointerId)) return;
      if (!dragged && start && Math.hypot(e.clientX - start.x, e.clientY - start.y) <= 8) return;
      dragged = true;
      const before = centre();
      fingers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      const after = centre();
      zoom(before.spread && after.spread ? after.spread / before.spread : 1, before, { x: after.x - before.x, y: after.y - before.y });
    };
    const up = (e: PointerEvent) => {
      if (!fingers.delete(e.pointerId)) return;
      if (e.type === "pointerup" && !dragged && !fingers.size) onTap(e.clientX / innerWidth);
    };
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      onInput();
      const pixels = e.deltaY * (e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? innerHeight : 1);
      // As elsewhere, it goes down a page that is longer than the screen. With Ctrl, which a pinch on a touchpad has too, it zooms
      if (holding.current && !e.ctrlKey) return scroll(pixels);
      zoom(Math.exp(-Math.max(-200, Math.min(200, pixels)) / 400), { x: e.clientX, y: e.clientY });
    };
    el.addEventListener("pointerdown", down);
    el.addEventListener("pointermove", move);
    el.addEventListener("pointerup", up);
    el.addEventListener("pointercancel", up);
    el.addEventListener("wheel", wheel, { passive: false });
    return () => {
      el.removeEventListener("pointerdown", down);
      el.removeEventListener("pointermove", move);
      el.removeEventListener("pointerup", up);
      el.removeEventListener("pointercancel", up);
      el.removeEventListener("wheel", wheel);
    };
  }, [onTap, onInput]);

  const failed = pictures.find((p) => p.state === "failed"), loading = pictures.find((p) => p.state === "loading");
  const hole = box ?? { x: 0, y: 0, w: 1, h: 1 };
  return (
    <>
      <div ref={layer} class="layer" style={{ position: "absolute", inset: 0 }}>
        <div class={glide ? "stage glide" : "stage"} style={view ? {
          width: `${view.w}px`, height: `${view.h}px`, transform: `translate(${view.x}px, ${view.y}px) scale(${view.scale})`,
        } : { visibility: "hidden" }}>
          {pictures.map((p, i) => (
            <Picture key={i} of={p} sync style={pair && broad ? { width: `${(100 * shapes[i]!) / broad}%` } : undefined} />
          ))}
          <div class={!box || free ? "hole off" : around < PLAIN ? "hole lined" : "hole"} style={{
            "--around": `${around}%`, "--line": `${2 / (view?.scale ?? 1)}px`,
            left: `${hole.x * 100}%`, top: `${hole.y * 100}%`, width: `${hole.w * 100}%`, height: `${hole.h * 100}%`,
          }} />
        </div>
      </div>
      {!failed && loading && <p class="message quiet" role="status">{t("Loading page {{number}}", { number: String(loading.sheet!.number + 1) })}</p>}
      {failed && (
        <div class="message" role="alert">
          <p>{t("Page {{number}} did not load", { number: String(failed.sheet!.number + 1) })}</p>
          <div class="actions">
            <button class="button main" onClick={failed.load}>{t("Try again")}</button>
            <button class="button" onClick={onSkip}>{t("Skip")}</button>
            <button class="button" onClick={onBack}>{t("Back")}</button>
            <button class="button" onClick={onClose}>{t("Close")}</button>
          </div>
        </div>
      )}
    </>
  );
}
