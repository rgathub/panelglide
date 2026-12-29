import { t } from "../i18n";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";
import { api, isLeaving, pageUrl } from "../api";
import { imageWidth } from "../steps";
import type { Box, OpenComic } from "../types";
import { draw, type Handle, HANDLES, inward, move, type Point, renumber, resize, widen } from "./edit";

const STEP = 0.005;
const ARROWS: Record<string, Point> = {
  ArrowLeft: { x: -STEP, y: 0 }, ArrowRight: { x: STEP, y: 0 }, ArrowUp: { x: 0, y: -STEP }, ArrowDown: { x: 0, y: STEP },
};
type Drag = { finger: number; from: Point; at: Point; box: number | null; handle: Handle | null; moving: boolean };

/** Changes the panels of one page. Nothing is saved until Save. */
export function Editor({ comic, number, onDone }: { comic: OpenComic; number: number; onDone: (changed: boolean) => Promise<void> }) {
  const page = comic.pages[number]!;
  const unsure = page.mode === "full" && !page.corrected && !!page.maybe?.length;     // whole by choice stays whole
  const [boxes, setBoxes] = useState<Box[]>(((unsure ? page.maybe : page.mode === "panels" && page.panels) || []).map(widen));
  const [past, setPast] = useState<Box[][]>([]);
  const [chosen, setChosen] = useState<number | null>(null);
  const [tapped, setTapped] = useState<number[] | null>(null);    // while renumbering
  const [adding, setAdding] = useState(false);     // the next drag draws, also where it would move a panel
  const [asking, setAsking] = useState(false), [busy, setBusy] = useState(false), [problem, setProblem] = useState("");
  const [fit, setFit] = useState({ w: 0, h: 0, x: 0, y: 0 });
  const [drag, setDrag] = useState<Drag | null>(null);
  const root = useRef<HTMLDivElement>(null), table = useRef<HTMLDivElement>(null), sheet = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    const measure = () => {
      const { clientWidth: w, clientHeight: h } = table.current!, scale = Math.min(w / page.width!, h / page.height!);
      const size = { w: page.width! * scale, h: page.height! * scale };
      setFit({ ...size, x: (w - size.w) / 2, y: (h - size.h) / 2 });
    };
    const watch = new ResizeObserver(measure);
    watch.observe(table.current!);
    measure();
    root.current?.focus();
    return () => watch.disconnect();
  }, []);

  const change = (next: Box[]) => { setPast([...past.slice(-99), boxes]); setBoxes(next); setAsking(false); };
  const undo = () => { const last = past.at(-1); if (last) { setBoxes(last); setPast(past.slice(0, -1)); setChosen(null); setTapped(null); setAdding(false); } };
  // Lets go of the focus too, or the next panel would look chosen
  const remove = () => { if (chosen !== null) { change(boxes.filter((_, i) => i !== chosen)); setChosen(null); root.current?.focus(); } };
  const tap = (i: number) => {
    if (!tapped || tapped.includes(i)) return;
    const next = [...tapped, i];
    if (next.length < boxes.length) return setTapped(next);
    change(renumber(boxes, next));
    setTapped(null);
  };
  const finish = async (save: () => Promise<unknown>) => {
    setBusy(true);
    try {
      await save();
      await onDone(true);
    } catch (e) {
      setProblem((e as Error).message);
      setBusy(false);
    }
  };
  const path = `comics/${comic.id}/pages/${number}/panels?version=${encodeURIComponent(comic.version)}`;
  const save = () => finish(() => api(path, { method: "PUT", body: { mode: boxes.length ? "panels" : "full", panels: boxes.map(({ x, y, w, h }) => ({ x, y, w, h })) } }));
  // Only "Lose them" gives changes up, so a double click on Cancel does not
  const cancel = () => (past.length ? setAsking(true) : onDone(false));

  // The browser's Back button closes the editor, not the reader
  const latest = useRef({ cancel, busy, changed: false });
  latest.current = { cancel, busy, changed: past.length > 0 };
  useEffect(() => {
    const open = () => history.pushState({ editor: true }, "");
    const back = () => {
      const { cancel, busy, changed } = latest.current;
      if (busy || changed) open();
      if (!busy) cancel();
    };
    const leaving = (e: BeforeUnloadEvent) => { if (latest.current.changed && !isLeaving()) e.preventDefault(); };
    open();
    addEventListener("popstate", back);
    addEventListener("beforeunload", leaving);
    return () => {
      removeEventListener("popstate", back);
      removeEventListener("beforeunload", leaving);
      if (history.state?.editor) history.back();
    };
  }, []);

  // What the drag so far gives
  const by = drag && { x: drag.at.x - drag.from.x, y: drag.at.y - drag.from.y };
  const drawn = drag?.moving && drag.box === null ? draw(drag.from, drag.at) : null;
  const dragged = (b: Box) => (drag!.handle ? resize(b, drag!.handle, by!) : move(b, by!));
  const shown = drag?.moving && drag.box !== null ? boxes.map((b, i) => (i === drag.box ? dragged(b) : b)) : boxes;

  const point = (e: PointerEvent): Point => {
    const r = sheet.current!.getBoundingClientRect();
    return { x: (e.clientX - r.left) / r.width, y: (e.clientY - r.top) / r.height };
  };
  const down = (e: PointerEvent) => {
    if (e.button || drag || busy) return;
    const el = e.target as HTMLElement, box = el.closest<HTMLElement>("[data-box]"), handle = el.closest<HTMLElement>("[data-handle]");
    const at = point(e), i = adding ? null : handle ? chosen : box ? Number(box.dataset.box) : null;
    if (tapped) return i === null ? undefined : tap(i);
    table.current!.setPointerCapture(e.pointerId);
    setChosen(i);
    setDrag({ finger: e.pointerId, from: at, at, box: i, handle: handle ? HANDLES[Number(handle.dataset.handle)]! : null, moving: false });
  };
  const moved = (e: PointerEvent) => {
    if (drag?.finger !== e.pointerId) return;
    const at = point(e);
    const moving = drag.moving || Math.hypot((at.x - drag.from.x) * fit.w, (at.y - drag.from.y) * fit.h) > 5;
    setDrag({ ...drag, at, moving });
  };
  const up = (e: PointerEvent) => {
    if (drag?.finger !== e.pointerId) return;
    setDrag(null);
    if (e.type === "pointercancel" || !drag.moving) return;
    if (drag.box !== null) change(shown);
    else if (drawn && boxes.length < 100) {
      change([...boxes, drawn]);
      setChosen(boxes.length);
      setAdding(false);
      root.current?.focus();      // not on a panel that the drag began on
    }
  };
  const key = (e: KeyboardEvent) => {
    e.stopPropagation();
    if (busy) return;
    const by = ARROWS[e.key];
    if (e.key === "Escape" && asking) return setAsking(false);
    if (e.key === "Escape") return tapped ? setTapped(null) : adding ? setAdding(false) : chosen !== null ? setChosen(null) : cancel();
    if (e.key === "z" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); return undo(); }
    if (chosen === null || tapped) return;
    if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); return remove(); }
    if (by) { e.preventDefault(); change(boxes.map((b, i) => (i !== chosen ? b : e.shiftKey ? resize(b, { x: 1, y: 1 }, by) : move(b, by)))); }
  };
  // Keys still work when the focused box is gone
  useEffect(() => { if (!root.current?.contains(document.activeElement)) root.current?.focus(); });

  const px = (b: Box) => ({ left: `${b.x * 100}%`, top: `${b.y * 100}%`, width: `${b.w * 100}%`, height: `${b.h * 100}%` });
  const label = (i: number) => (!tapped ? i + 1 : tapped.includes(i) ? tapped.indexOf(i) + 1 : "?");
  // Smaller boxes lie on top, so a panel inside another can be reached
  const layer = (b: Box) => 100 - Math.round(b.w * b.h * 100);
  const selected = chosen !== null && !tapped ? shown[chosen] : undefined;
  const hint = adding ? t("Drag on the page to draw the missed panel, also over other panels.")
    : tapped ? t("Tap the panels in reading order: number {{number}} of {{total}}", { number: String(tapped.length + 1), total: String(boxes.length) })
    : unsure && !past.length ? t("Shown whole: the finder is not sure of these panels. Correct them, add missed ones, then press Save.")
    : !boxes.length ? t("Shown whole. Drag on the page to draw a panel.") : t("Drag on the page to draw. Drag a panel to move it, or its handles to resize it.");
  return (
    <div class="editor" ref={root} tabIndex={-1} role="dialog" aria-modal="true" aria-label={t("Fix panels, page {{number}}", { number: String(number + 1) })} onKeyDown={key}>
      <div class="tools">
        <button class="button" disabled={busy} onClick={cancel}>{t("Cancel")}</button>
        <p role="status">{hint}</p>
        {asking && <span class="asking">{t("Lose your changes?")} <button class="button" disabled={busy} onClick={() => onDone(false)}>{t("Lose them")}</button> <button class="button" onClick={() => setAsking(false)}>{t("Keep editing")}</button></span>}
        {problem && <span class="problem" role="alert">{problem}</span>}
        <button class="button main" disabled={busy || !!tapped} onClick={save}>{t("Save")}</button>
      </div>
      <div class={`table${adding ? " drawing" : ""}`} ref={table} onPointerDown={down} onPointerMove={moved} onPointerUp={up} onPointerCancel={up}>
        <div class="sheet" ref={sheet} style={{ left: `${fit.x}px`, top: `${fit.y}px`, width: `${fit.w}px`, height: `${fit.h}px` }}>
          {fit.w > 0 && <img src={pageUrl(comic, number, imageWidth(fit.w, devicePixelRatio))} alt={t("Page {{number}}", { number: String(number + 1) })} draggable={false} />}
          {shown.map((b, i) => (
            <button key={i} type="button" data-box={i} class={`box${i === chosen && !tapped ? " chosen" : ""}${tapped && !tapped.includes(i) ? " waiting" : ""}`}
              aria-label={t("Panel {{number}}", { number: String(i + 1) })} aria-pressed={i === chosen} style={{ ...px(b), zIndex: layer(b) }}
              onFocus={() => { if (!tapped && !adding) setChosen(i); }} onClick={(e) => { if (!e.detail) tap(i); }}><b>{label(i)}</b></button>
          ))}
          {drawn && <span class="box chosen" style={px(drawn)} />}
          {selected && HANDLES.map((h, n) => (
            <i key={n} class="handle" data-handle={n} style={{
              left: `${(selected.x + (selected.w * (h.x + 1)) / 2) * 100}%`, top: `${(selected.y + (selected.h * (h.y + 1)) / 2) * 100}%`,
              "--left": `${-(h.x < 0 ? 14 : inward(selected.w * fit.w))}px`,
              "--right": `${-(h.x > 0 ? 14 : inward(selected.w * fit.w))}px`,
              "--top": `${-(h.y < 0 ? 14 : inward(selected.h * fit.h))}px`,
              "--bottom": `${-(h.y > 0 ? 14 : inward(selected.h * fit.h))}px`,
              cursor: h.x && h.y ? (h.x === h.y ? "nwse-resize" : "nesw-resize") : h.x ? "ew-resize" : "ns-resize",
            }} />
          ))}
        </div>
      </div>
      <div class="tools">
        <button class="button" aria-pressed={adding} disabled={boxes.length >= 100 || !!tapped || busy} onClick={() => { setAdding(!adding); setChosen(null); }}>{t("Add panel")}</button>
        <button class="button" disabled={chosen === null || !!tapped || busy} onClick={remove}>{t("Delete panel")}</button>
        <button class="button" aria-pressed={!!tapped} disabled={boxes.length < 2 || busy} onClick={() => { setTapped(tapped ? null : []); setChosen(null); setAdding(false); }}>{t("Renumber")}</button>
        <button class="button" disabled={!past.length || busy} onClick={undo}>{t("Undo")}</button>
        <button class="button" disabled={!boxes.length || busy} onClick={() => { change([]); setChosen(null); setTapped(null); setAdding(false); }}>{t("Show page whole")}</button>
        {page.corrected && <button class="button" disabled={busy} onClick={() => finish(() => api(path, { method: "DELETE" }))}>{t("Use the panels found")}</button>}
      </div>
    </div>
  );
}
