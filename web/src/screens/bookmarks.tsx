import { t } from "../i18n";
import { useEffect, useRef, useState } from "preact/hooks";
import { api, coverUrl, pageUrl, useLoad } from "../api";
import { type Named, percent, type Whereabouts } from "../book";
import { Notice, Unready } from "../cards";
import { mark, setLight } from "../kept";
import { useMe, within } from "../me";
import { to, useScroll } from "../route";
import { imageWidth, stops } from "../steps";
import type { Comic, Light, Mark, OpenComic, Stop } from "../types";

const HEIGHT = 84, WIDEST = 1.6;

/** The marked panel, or the page, as a small picture. */
function Piece({ comic, stop: { page, width, height, box } }: { comic: Comic; stop: Stop }) {
  if (comic.kind === "book") return <span class="piece"><img alt="" loading="lazy" src={coverUrl(comic, 200)} onError={(e) => { e.currentTarget.hidden = true; }} /></span>;
  if (!box || !width || !height) return <span class="piece"><img alt="" loading="lazy" src={pageUrl(comic, page, 400)} /></span>;
  const full = (box.w * width) / (box.h * height), shape = Math.min(WIDEST, full), w = (box.w * shape) / full, x = box.x + (box.w - w) / 2;
  return (
    <span class="piece" style={{ width: `${HEIGHT * shape}px` }}>
      <img alt="" loading="lazy" src={pageUrl(comic, page, imageWidth((HEIGHT * shape) / w, devicePixelRatio))} style={{
        position: "absolute", maxWidth: "none", width: `${100 / w}%`, height: `${100 / box.h}%`, left: `${(-100 * x) / w}%`, top: `${(-100 * box.y) / box.h}%`,
      }} />
    </span>
  );
}

export function NoteForm({ note, onSave, onCancel }: { note: string; onSave: (note: string) => unknown; onCancel: () => void }) {
  const field = useRef<HTMLInputElement>(null);
  return (
    <form class="note-form" onSubmit={(e) => { e.preventDefault(); onSave(field.current!.value.trim()); }}
      onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); onCancel(); } e.stopPropagation(); }}>
      <input ref={(el) => { if (el && field.current !== el) el.focus(); field.current = el; }} class="field" aria-label={t("Note")} placeholder={t("Note")} maxLength={500} defaultValue={note} />
      <button class="button">{t("Save note")}</button>
      <button type="button" class="button" onClick={onCancel}>{t("Cancel")}</button>
    </form>
  );
}

/** One bookmark. `named` shows whose it is. */
function Row({ comic, m, stop, at, named, onChange }: { comic: Comic; m: Mark; stop: Stop; /** In a book. */ at?: Named; named?: boolean; onChange: () => Promise<unknown> }) {
  const [writing, setWriting] = useState(false), [problem, setProblem] = useState(""), button = useRef<HTMLButtonElement>(null);
  const number = String(m.page + 1), spot = comic.kind === "book" && at ? [at.title, percent(at.share)].filter(Boolean).join(", ") : "";
  const page = comic.kind !== "book" ? t("page {{number}}", { number }) : at ? spot : t("part {{number}}", { number }), name = named ? `${comic.title}, ${page}` : page;
  const headed = comic.kind !== "book" ? t("Page {{number}}", { number }) : at ? spot.charAt(0).toUpperCase() + spot.slice(1) : t("Part {{number}}", { number });
  const set = async (note: string | null) => {
    try {
      await mark(comic.id, m.page, m.panel, note);
      setProblem("");
      setWriting(false);
    } catch (e) {
      return setProblem((e as Error).message);
    }
    await onChange();
    button.current?.focus();
  };
  return (
    <li>
      <a class="marked" href={to("read", comic.id, "at", String(m.page), String(m.panel))} aria-label={t("Open {{name}}", { name })}>
        <Piece comic={comic} stop={stop} />
        <span>{named && <b>{comic.title}</b>}<small>{headed}</small>{m.note && <span class="note-text">{m.note}</span>}</span>
      </a>
      {writing ? <NoteForm note={m.note} onSave={set} onCancel={() => { setWriting(false); setTimeout(() => button.current?.focus()); }} /> : (
        <div>
          <button class="button" ref={button} aria-label={m.note ? t("Change the note of {{name}}", { name }) : t("Add the note of {{name}}", { name })} onClick={() => setWriting(true)}>{m.note ? t("Change note") : t("Add note")}</button>
          <button class="button" aria-label={t("Remove the bookmark of {{name}}", { name })} onClick={() => set(null)}>{t("Remove")}</button>
        </div>
      )}
      {problem && <p class="problem" role="alert">{problem}</p>}
    </li>
  );
}

/** Saves the highlights and the notes as a text file: of one title, or of all in a library. */
const Export = ({ path }: { path: string }) => <a class="button" href={`/api/${path}`} download title={t("Save the highlights and notes as a text file")}>{t("Export")}</a>;

/** One highlight. `named` shows which book it is in. */
function LightRow({ book, light: h, named, onChange }: { book: Comic; light: Light; named?: boolean; onChange: () => Promise<unknown> }) {
  const [writing, setWriting] = useState(false), [problem, setProblem] = useState(""), button = useRef<HTMLButtonElement>(null);
  const text = h.text.replace(/\s+/g, " "), start = text.length > 40 ? `${text.slice(0, 40)}…` : text, name = `“${start}”`;
  const set = async (light: Light | null) => {
    try {
      await setLight(book.id, h.id, light);
      setProblem("");
      setWriting(false);
    } catch (e) {
      return setProblem((e as Error).message);
    }
    await onChange();
    button.current?.focus();
  };
  return (
    <li>
      <a class="marked" href={to("read", book.id, "at", String(h.chapter), String(h.panel))} aria-label={named ? t("Open {{name}} in {{title}}", { name, title: book.title }) : t("Open {{name}}", { name })}>
        <span class={`lit ${h.color}`}>{named && <b>{book.title}</b>}<q>{text}</q>{h.note && <span class="note-text">{h.note}</span>}</span>
      </a>
      {writing ? <NoteForm note={h.note} onSave={(note) => set({ ...h, note })} onCancel={() => { setWriting(false); setTimeout(() => button.current?.focus()); }} /> : (
        <div>
          <button class="button" ref={button} aria-label={h.note ? t("Change the note of {{name}}", { name }) : t("Add the note of {{name}}", { name })} onClick={() => setWriting(true)}>{h.note ? t("Change note") : t("Add note")}</button>
          <button class="button" aria-label={t("Remove the highlight {{name}}", { name })} onClick={() => set(null)}>{t("Remove")}</button>
        </div>
      )}
      {problem && <p class="problem" role="alert">{problem}</p>}
    </li>
  );
}

export function BookLights({ book, onChange }: { book: OpenComic; onChange: () => Promise<unknown> }) {
  if (!book.highlights.length) return null;
  return (
    <section class="marks" aria-label={t("Highlights")}>
      <div class="titled"><h2>{t("Highlights")}</h2><Export path={`comics/${encodeURIComponent(book.id)}/notes`} /></div>
      <ul class="rows">{book.highlights.map((h) => <LightRow key={h.id} book={book} light={h} onChange={onChange} />)}</ul>
    </section>
  );
}

export function ComicMarks({ comic: c, names, onChange }: { comic: OpenComic; names?: Whereabouts["marks"]; onChange: () => Promise<unknown> }) {
  if (!c.bookmarks.length || !c.pages.length) return null;
  return (
    <section class="marks" aria-label={t("Bookmarks")}>
      <div class="titled"><h2>{t("Bookmarks")}</h2>{!c.highlights.length && c.bookmarks.some((m) => m.note) && <Export path={`comics/${encodeURIComponent(c.id)}/notes`} />}</div>
      <ul class="rows">{c.bookmarks.map((m) => {
        const page = Math.min(m.page, c.pages.length - 1), p = c.pages[page]!, box = page === m.page ? stops(p)[m.panel] : undefined;
        return <Row key={`${m.page}/${m.panel}`} comic={c} m={m} at={names?.[`${m.page}/${m.panel}`]} stop={{ page, width: p.width ?? null, height: p.height ?? null, box: box ?? null }} onChange={onChange} />;
      })}</ul>
    </section>
  );
}

export function Bookmarks() {
  const { library } = useMe(), { data, error, reload } = useLoad<(Mark & { comic: Comic; stop: Stop })[]>(within("bookmarks", library));
  const lights = useLoad<(Light & { comic: Comic })[]>(within("highlights", useMe().library));
  const [names, setNames] = useState<Record<string, Whereabouts["marks"]>>({}), books = [...new Set(data?.filter((m) => m.comic.kind === "book" && !m.comic.missing).map((m) => m.comic.id))];
  // One book after the other, as each is opened for it
  useEffect(() => {
    let over = false;
    void (async () => {
      for (const id of books) {
        if (over) return;
        const found = await api<Whereabouts>(`comics/${id}/progress`).catch(() => null);
        if (found && !over) setNames((all) => ({ ...all, [id]: found.marks }));
      }
    })();
    return () => { over = true; };
  }, [books.join()]);
  useScroll(!!data && !!lights.data);
  if (!data || !lights.data) return <Unready title={t("The bookmarks did not load")} error={error || lights.error} />;
  if (!data.length && !lights.data.length) return <><div class="bar"><h1>{t("Bookmarks")}</h1></div><Notice title={t("No bookmarks yet")}><p>{t("While you read, press Bookmark, or the B key, to mark a panel, or a place in a book, you want to find again. Select text in a book to highlight it.")}</p></Notice></>;
  return (
    <>
      <div class="bar"><h1>{t("{{count}} bookmarks", { count: data.length })}</h1>{(!!lights.data.length || data.some((m) => m.note)) && <Export path={within("notes", library)} />}</div>
      {!!data.length && <section class="marks all"><ul class="rows">{data.map((m) => <Row key={`${m.comic.id}/${m.page}/${m.panel}`} named comic={m.comic} m={m} at={names[m.comic.id]?.[`${m.page}/${m.panel}`]} stop={m.stop} onChange={reload} />)}</ul></section>}
      {!!lights.data.length && (
        <section class="marks all" aria-label={t("Highlights")}>
          <h2>{t("{{count}} highlights", { count: lights.data.length })}</h2>
          <ul class="rows">{lights.data.map((h) => <LightRow key={h.id} named book={h.comic} light={h} onChange={lights.reload} />)}</ul>
        </section>
      )}
    </>
  );
}
