import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";
import { api, pageUrl } from "../api";
import { type Frame, frame, imageWidth, MAX_SCALE, type Size, stops } from "../steps";
import type { Box, Comic, Page } from "../types";

export const screenSize = (): Size => ({ w: innerWidth, h: innerHeight });

/** The image width that keeps this page's most enlarged panel sharp, but no more than the page has. */
export function widthFor(page: Page | undefined, full: boolean) {
  if (!page?.width || !page.height) return imageWidth(innerWidth, devicePixelRatio);
  const size = { w: page.width, h: page.height };
  const shown = (full || !stops(page).length ? [null] : stops(page)).map((b) => { const f = frame(size, b, screenSize()); return f.w * f.scale; });
  return imageWidth(Math.min(Math.max(...shown) * devicePixelRatio, page.width), 1);
}

type Free = { x: number; y: number; scale: number };
type Props = {
  comic: Comic; page: Page | undefined; number: number; box: Box | null; full: boolean;
  onTap: (x: number) => void; onInput: () => void; onSkip: () => void; onBack: () => void; onClose: () => void;
};

/** One page: glides to the box, and can be zoomed and moved by hand. Give it a new key for each page. */
export function Stage({ comic, page, number, box, full, onTap, onInput, onSkip, onBack, onClose }: Props) {
  const [screen, setScreen] = useState(screenSize);
  const [natural, setNatural] = useState<Size | null>(page?.width && page.height ? { w: page.width, h: page.height } : null);
  const [width, setWidth] = useState(() => widthFor(page, full));
  const [source, setSource] = useState(() => pageUrl(comic, number, width));
  const [state, setState] = useState<"loading" | "shown" | "failed">("loading");
  const [tries, setTries] = useState(0);
  const [free, setFree] = useState<Free | null>(null);
  const [glide, setGlide] = useState(false);
  const layer = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const resize = () => { setGlide(false); setFree(null); setScreen(screenSize()); };
    addEventListener("resize", resize);
    return () => removeEventListener("resize", resize);
  }, []);

  const target: Frame | null = natural && frame(natural, box, screen);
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
  }, [spot, full]);

  // Zoomed further than the image is sharp: fetch a better one, and swap it in once it is ready
  const wanted = view ? imageWidth(Math.min(view.w * view.scale * devicePixelRatio, page?.width || Infinity), 1) : 0;
  useEffect(() => {
    if (wanted <= width || state !== "shown") return;
    let current = true;
    const timer = setTimeout(() => {
      const image = new Image();
      image.src = pageUrl(comic, number, wanted);
      image.decode().then(() => { if (current) { setWidth(wanted); setSource(image.src); } }, () => {});
    }, 250);
    return () => { current = false; clearTimeout(timer); };
  }, [wanted, width, state]);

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

  const hole = box ?? { x: 0, y: 0, w: 1, h: 1 };
  return (
    <>
      <div ref={layer} class="layer" style={{ position: "absolute", inset: 0 }}>
        <div class={glide ? "stage glide" : "stage"} style={view ? {
          width: `${view.w}px`, height: `${view.h}px`, transform: `translate(${view.x}px, ${view.y}px) scale(${view.scale})`,
        } : { visibility: "hidden" }}>
          <img src={source} alt={`Page ${number + 1}`} draggable={false} decoding="sync" onError={failed} onLoad={(e) => {
            const image = e.currentTarget;
            setNatural((known) => known ?? { w: image.naturalWidth, h: image.naturalHeight });
            setState("shown");
          }} />
          <div class={box && !free ? "hole" : "hole off"} style={{
            left: `${hole.x * 100}%`, top: `${hole.y * 100}%`, width: `${hole.w * 100}%`, height: `${hole.h * 100}%`,
          }} />
        </div>
      </div>
      {state === "loading" && <p class="message quiet" role="status">Loading page {number + 1}</p>}
      {state === "failed" && (
        <div class="message" role="alert">
          <p>Page {number + 1} did not load</p>
          <div class="actions">
            <button class="button main" onClick={load}>Try again</button>
            <button class="button" onClick={onSkip}>Skip</button>
            <button class="button" onClick={onBack}>Back</button>
            <button class="button" onClick={onClose}>Close</button>
          </div>
        </div>
      )}
    </>
  );
}
