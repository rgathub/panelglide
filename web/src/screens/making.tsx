/** Making a cover in Edit details: a page or a panel, a style, and text. The browser draws it. */
import { t } from "../i18n";
import { useEffect, useMemo, useRef, useState } from "preact/hooks";
import { useLoad } from "../api";
import { type Art, drawCover, type Design, frameOf, LARGEST, MIDDLE, moved, palette, settled, smallest, STYLES, type View, WIDTH } from "../making";
import type { Box, OpenComic } from "../types";

const WHOLE: Box = { x: 0, y: 0, w: 1, h: 1 };
export type Words = { title: string; number: string; author: string };

/** The colours of this part of the picture. */
function coloursOf({ image, part }: Art) {
  const small = document.createElement("canvas"), c = small.getContext("2d", { willReadFrequently: true })!;
  small.width = 64; small.height = 96;
  c.drawImage(image, part.x, part.y, part.w, part.h, 0, 0, 64, 96);
  return palette(c.getImageData(0, 0, 64, 96).data);
}

type Props = { id: string; start: number; /** As they are in the form now. */ words: Words; open: boolean; /** Something was changed since it was last used. */ onTouched: () => void; onUse: (file: File) => void; onClose: () => void };
export function MakeCover({ id, start, words, open, onTouched, onUse, onClose }: Props) {
  const { data, error, reload } = useLoad<OpenComic>(`comics/${id}`);
  const comic = useMemo(() => (data?.kind === "book" ? { ...data, pages: [] } : data), [data]);      // chapters are no pictures
  const [page, setPage] = useState(start), [panel, setPanel] = useState<number | null>(null), [others, setOthers] = useState(false);
  const [design, setDesign] = useState<Pick<Design, "style" | "view">>({ style: "band", view: MIDDLE }), [typed, setTyped] = useState<Partial<Words>>({}), [colour, setColour] = useState(0);
  const [loaded, setLoaded] = useState<{ image: HTMLImageElement; page: number } | null>(null), [problem, setProblem] = useState(""), [fonts, setFonts] = useState(0), [tries, setTries] = useState(0), [busy, setBusy] = useState(false);
  const canvas = useRef<HTMLCanvasElement>(null), drag = useRef<{ id: number; x: number; y: number } | null>(null);
  const plain = !!comic && !comic.pages.length;       // there is no picture to put in it
  useEffect(() => { if (plain) setDesign((d) => ({ ...d, style: "title" })); }, [plain]);
  const change = (next: Partial<typeof design>) => { setDesign((d) => ({ ...d, ...next })); onTouched(); };
  const address = (n: number, width: number) => `/api/comics/${id}/pages/${n}?width=${width}&v=${comic?.version}`;

  const { title, number, author } = { ...words, ...typed };
  // Each alphabet is a file of its own, and a canvas does not wait for it
  const letters = () => document.fonts.load("600 40px Barlow", `#…${title}${number}${author}`).catch(() => {});
  useEffect(() => { letters().then(() => setFonts((n) => n + 1)); }, [title, number, author]);
  useEffect(() => {
    if (!comic?.pages.length) return;
    const image = new Image();
    image.onload = () => { setLoaded({ image, page }); setProblem(""); };
    image.onerror = () => setProblem(t("This page cannot be shown. Choose another"));
    image.src = address(page, 2400);
    return () => { image.onload = image.onerror = null; };
  }, [comic?.version, page, tries]);

  const panels = comic?.pages[page]?.panels ?? [], spot = panel === null ? WHOLE : panels[panel] ?? WHOLE;
  const art = useMemo<Art | null>(() => {
    if (!loaded || loaded.page !== page) return null;
    const { naturalWidth: w, naturalHeight: h } = loaded.image;
    return { image: loaded.image, part: { x: spot.x * w, y: spot.y * h, w: Math.max(1, spot.w * w), h: Math.max(1, spot.h * h) } };
  }, [loaded, page, spot]);
  const colours = useMemo(() => (art ? coloursOf(art) : palette(new Uint8ClampedArray())), [art]);
  const frame = frameOf(design.style), least = art && frame ? smallest(art.part, frame) : 1, view: View = { ...design.view, zoom: Math.max(least, design.view.zoom) }, movable = !!(art && frame);
  const waiting = !!comic?.pages.length && !art && !problem;
  const draw = () => drawCover(canvas.current!, art, { style: design.style, title, number, author, ground: colours[colour]!, view });
  useEffect(() => { if (canvas.current && !waiting) draw(); }, [art, design, title, number, author, colours, colour, fonts, waiting]);

  const choose = (next: { page?: number; panel: number | null }) => {
    if (next.page !== undefined) setPage(next.page);
    setPanel(next.panel);
    setColour(0);
    change({ view: MIDDLE });
  };
  const move = (right: number, down: number) => { if (art && frame) change({ view: moved(art.part, frame, view, right, down) }); };
  const resize = (zoom: number) => { if (art && frame) change({ view: { ...settled(art.part, frame, view), zoom } }); };
  const use = async () => {
    setBusy(true);
    await Promise.race([letters(), new Promise((done) => setTimeout(done, 2000))]);
    try {
      draw();
      // Not toBlob: a busy browser puts that off for seconds
      const [, data] = canvas.current!.toDataURL("image/jpeg", 0.92).split("base64,");
      onUse(new File([Uint8Array.from(atob(data!), (c) => c.charCodeAt(0))], "made.jpg", { type: "image/jpeg" }));
    } catch {
      setProblem(t("The cover could not be made"));
    }
    setBusy(false);
  };
  const release = (e: PointerEvent) => { if (drag.current?.id === e.pointerId) drag.current = null; };
  const word = (field: keyof Words, label: string, onCover: string, most: number) => (
    <label class="word"><span>{label}</span>
      <input class="field" type="text" aria-label={onCover} value={{ title, number, author }[field]} maxLength={most} autocomplete="off" onInput={(e) => { setTyped({ ...typed, [field]: e.currentTarget.value }); onTouched(); }} />
    </label>
  );
  if (error) return <div class="detail making" role="group" aria-label={t("Make a cover")} hidden={!open}><p class="problem" role="alert">{error}</p><div class="actions"><button type="button" class="button" onClick={reload}>{t("Try again")}</button><button type="button" class="button" onClick={onClose}>{t("Not now")}</button></div></div>;
  return (
    // Enter in a box must not save the form around this one
    <div class="detail making" role="group" aria-label={t("Make a cover")} hidden={!open} onKeyDown={(e) => { if (e.key === "Enter" && e.target instanceof HTMLInputElement) e.preventDefault(); }}>
      <h2>{t("Make a cover")}</h2>
      <div class="maker">
        <div class="made">
          <canvas ref={canvas} width={WIDTH} height={1800} role="img" tabIndex={movable ? 0 : -1} class={movable ? "movable" : undefined}
            aria-label={movable ? t("The new cover. The arrow keys move the picture") : t("The new cover")}
            onKeyDown={(e) => {
              const step = { ArrowLeft: [30, 0], ArrowRight: [-30, 0], ArrowUp: [0, 30], ArrowDown: [0, -30] }[e.key];
              if (!step || !movable) return;
              e.preventDefault();
              move(step[0]!, step[1]!);
            }}
            onPointerDown={(e) => { if (!movable || e.button || drag.current) return; e.currentTarget.setPointerCapture(e.pointerId); drag.current = { id: e.pointerId, x: e.clientX, y: e.clientY }; }}
            onPointerMove={(e) => {
              if (drag.current?.id !== e.pointerId) return;
              const scale = WIDTH / e.currentTarget.clientWidth;
              move((e.clientX - drag.current.x) * scale, (e.clientY - drag.current.y) * scale);
              drag.current = { id: e.pointerId, x: e.clientX, y: e.clientY };
            }}
            onPointerUp={release} onPointerCancel={release} />
          {frame && <>
            <label class="word"><span>{t("Size")}</span>
              <input type="range" aria-label={t("Size of the picture")} min={least} max={LARGEST} step={0.01} value={view.zoom} disabled={!movable} onInput={(e) => resize(Number(e.currentTarget.value))} />
            </label>
            <small>{t("Drag the picture to move it.")}</small>
          </>}
        </div>
        <div class="choices">
          <fieldset class="styles"><legend>{t("Style")}</legend>
            {STYLES.filter(([style]) => !plain || style === "title").map(([style, name]) => <label key={style}><input type="radio" name={`style-${id}`} checked={design.style === style} onChange={() => change({ style })} />{name}</label>)}
          </fieldset>
          {!!comic?.pages.length && design.style !== "title" && (
            <fieldset class="picking"><legend>{t("Picture from page {{page}}", { page: String(page + 1) })}</legend>
              {!!panels.length && <small>{t("Choose a panel, or use the whole page.")}</small>}
              <div class="panels">
                <img src={address(page, 800)} alt={t("Page {{page}}", { page: String(page + 1) })} />
                {panels.map((b, i) => <button type="button" key={i} aria-label={t("Panel {{number}}", { number: i + 1 })} aria-pressed={panel === i} onClick={() => choose({ panel: i })}
                  style={{ left: `${b.x * 100}%`, top: `${b.y * 100}%`, width: `${b.w * 100}%`, height: `${b.h * 100}%` }} />)}
              </div>
              <div class="actions">
                <button type="button" class="button" aria-pressed={panel === null} onClick={() => choose({ panel: null })}>{t("Whole page")}</button>
                {comic.pages.length > 1 && <button type="button" class="button" aria-expanded={others} onClick={() => setOthers(!others)}>{t("Another page")}</button>}
              </div>
            </fieldset>
          )}
          {design.style !== "picture" && <>
            {word("title", t("Title"), t("Title on the cover"), 500)}
            <div class="two">{word("number", t("Number"), t("Number on the cover"), 20)}{word("author", t("Author"), t("Author on the cover"), 500)}</div>
            <fieldset class="colours"><legend>{t("Colour")}</legend>
              {colours.map((hex, i) => <label key={hex} style={{ background: hex }}><input type="radio" name={`colour-${id}`} aria-label={t("Colour {{number}}", { number: i + 1 })} checked={colour === i} onChange={() => { setColour(i); onTouched(); }} /></label>)}
            </fieldset>
          </>}
        </div>
      </div>
      {others && design.style !== "title" && (
        <div class="pages">
          {comic!.pages.map((_, i) => (
            <label key={i} class={i === page ? "page on" : "page"}>
              <input type="radio" name={`art-${id}`} checked={i === page} onChange={() => choose({ page: i, panel: null })} />
              <img src={address(i, 400)} alt="" loading="lazy" /><span>{t("Page {{page}}", { page: String(i + 1) })}</span>
            </label>
          ))}
        </div>
      )}
      {problem && <p class="problem" role="alert">{problem}</p>}
      {problem && !art && <button type="button" class="button" onClick={() => { setProblem(""); setTries(tries + 1); }}>{t("Try again")}</button>}
      <div class="actions">
        <button type="button" class="button main" disabled={busy || !comic || waiting || (!art && design.style !== "title")} onClick={use}>{t("Use this cover")}</button>
        <button type="button" class="button" onClick={onClose}>{t("Not now")}</button>
      </div>
    </div>
  );
}
