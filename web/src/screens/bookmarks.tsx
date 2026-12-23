import { useRef, useState } from "preact/hooks";
import { coverUrl, pageUrl, useLoad } from "../api";
import { Notice } from "../cards";
import { mark } from "../kept";
import { useMe, within } from "../me";
import { to, useScroll } from "../route";
import { imageWidth, stops } from "../steps";
import type { Comic, Mark, OpenComic, Stop } from "../types";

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
  useScroll(!!data);
  if (!data) return error ? <Notice title="The bookmarks did not load"><p>{error}</p></Notice> : null;
  if (!data.length) return <Notice title="No bookmarks yet"><p>While you read, press Bookmark, or the B key, to mark a panel, or a place in a book, you want to find again.</p></Notice>;
  return (
    <>
      <div class="bar"><h1>{data.length} {data.length === 1 ? "bookmark" : "bookmarks"}</h1></div>
      <section class="marks all"><ul class="rows">{data.map((m) => <Row key={`${m.comic.id}/${m.page}/${m.panel}`} named comic={m.comic} m={m} stop={m.stop} onChange={reload} />)}</ul></section>
    </>
  );
}
