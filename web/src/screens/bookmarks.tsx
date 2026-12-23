import { useRef, useState } from "preact/hooks";
import { coverUrl, pageUrl, useLoad } from "../api";
import { Notice } from "../cards";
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
      <input ref={(el) => { if (el && field.current !== el) el.focus(); field.current = el; }} class="field" aria-label="Note" placeholder="Note" maxLength={500} defaultValue={note} />
      <button class="button">Save note</button>
      <button type="button" class="button" onClick={onCancel}>Cancel</button>
    </form>
  );
}

/** One bookmark. `named` shows whose it is. */
function Row({ comic, m, stop, named, onChange }: { comic: Comic; m: Mark; stop: Stop; named?: boolean; onChange: () => Promise<unknown> }) {
  const [writing, setWriting] = useState(false), [problem, setProblem] = useState(""), button = useRef<HTMLButtonElement>(null);
  const part = comic.kind === "book" ? "chapter" : "page", page = `${part} ${m.page + 1}`, name = named ? `${comic.title}, ${page}` : page;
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
      <a class="marked" href={to("read", comic.id, "at", String(m.page), String(m.panel))} aria-label={`Open ${name}`}>
        <Piece comic={comic} stop={stop} />
        <span>{named && <b>{comic.title}</b>}<small>{part[0]!.toUpperCase() + part.slice(1)} {m.page + 1}</small>{m.note && <span class="note-text">{m.note}</span>}</span>
      </a>
      {writing ? <NoteForm note={m.note} onSave={set} onCancel={() => { setWriting(false); setTimeout(() => button.current?.focus()); }} /> : (
        <div>
          <button class="button" ref={button} aria-label={`${m.note ? "Change" : "Add"} the note of ${name}`} onClick={() => setWriting(true)}>{m.note ? "Change note" : "Add note"}</button>
          <button class="button" aria-label={`Remove the bookmark of ${name}`} onClick={() => set(null)}>Remove</button>
        </div>
      )}
      {problem && <p class="problem" role="alert">{problem}</p>}
    </li>
  );
}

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
      <a class="marked" href={to("read", book.id, "at", String(h.chapter), String(h.panel))} aria-label={`Open ${name}${named ? ` in ${book.title}` : ""}`}>
        <span class={`lit ${h.color}`}>{named && <b>{book.title}</b>}<q>{text}</q>{h.note && <span class="note-text">{h.note}</span>}</span>
      </a>
      {writing ? <NoteForm note={h.note} onSave={(note) => set({ ...h, note })} onCancel={() => { setWriting(false); setTimeout(() => button.current?.focus()); }} /> : (
        <div>
          <button class="button" ref={button} aria-label={`${h.note ? "Change" : "Add"} the note of ${name}`} onClick={() => setWriting(true)}>{h.note ? "Change note" : "Add note"}</button>
          <button class="button" aria-label={`Remove the highlight ${name}`} onClick={() => set(null)}>Remove</button>
        </div>
      )}
      {problem && <p class="problem" role="alert">{problem}</p>}
    </li>
  );
}

export function BookLights({ book, onChange }: { book: OpenComic; onChange: () => Promise<unknown> }) {
  if (!book.highlights.length) return null;
  return (
    <section class="marks" aria-label="Highlights">
      <h2>Highlights</h2>
      <ul class="rows">{book.highlights.map((h) => <LightRow key={h.id} book={book} light={h} onChange={onChange} />)}</ul>
    </section>
  );
}

export function ComicMarks({ comic: c, onChange }: { comic: OpenComic; onChange: () => Promise<unknown> }) {
  if (!c.bookmarks.length || !c.pages.length) return null;
  return (
    <section class="marks" aria-label="Bookmarks">
      <h2>Bookmarks</h2>
      <ul class="rows">{c.bookmarks.map((m) => {
        const page = Math.min(m.page, c.pages.length - 1), p = c.pages[page]!, box = page === m.page ? stops(p)[m.panel] : undefined;
        return <Row key={`${m.page}/${m.panel}`} comic={c} m={m} stop={{ page, width: p.width ?? null, height: p.height ?? null, box: box ?? null }} onChange={onChange} />;
      })}</ul>
    </section>
  );
}

export function Bookmarks() {
  const { data, error, reload } = useLoad<(Mark & { comic: Comic; stop: Stop })[]>(within("bookmarks", useMe().library));
  const lights = useLoad<(Light & { comic: Comic })[]>(within("highlights", useMe().library));
  useScroll(!!data && !!lights.data);
  if (!data || !lights.data) return error || lights.error ? <Notice title="The bookmarks did not load"><p>{error || lights.error}</p></Notice> : null;
  if (!data.length && !lights.data.length) return <Notice title="No bookmarks yet"><p>While you read, press Bookmark, or the B key, to mark a panel, or a place in a book, you want to find again. Select text in a book to highlight it.</p></Notice>;
  return (
    <>
      <div class="bar"><h1>{data.length} {data.length === 1 ? "bookmark" : "bookmarks"}</h1></div>
      {!!data.length && <section class="marks all"><ul class="rows">{data.map((m) => <Row key={`${m.comic.id}/${m.page}/${m.panel}`} named comic={m.comic} m={m} stop={m.stop} onChange={reload} />)}</ul></section>}
      {!!lights.data.length && (
        <section class="marks all" aria-label="Highlights">
          <h2>{lights.data.length} {lights.data.length === 1 ? "highlight" : "highlights"}</h2>
          <ul class="rows">{lights.data.map((h) => <LightRow key={h.id} named book={h.comic} light={h} onChange={lights.reload} />)}</ul>
        </section>
      )}
    </>
  );
}
