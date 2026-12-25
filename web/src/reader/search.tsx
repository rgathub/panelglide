/** Searching the text of a book. It is done here, so that it works for a kept book without a connection too. */
import { t } from "../i18n";
import { useEffect, useRef, useState } from "preact/hooks";
import type { Contents, Entry } from "../book";
import { fold, type Folded, type Match, matches } from "../search";
import { unshown } from "../text";

const MOST = 200, WAIT = 350, AHEAD = 3, HOLD = 30;
export type Find = Match & { chapter: number; title: string };
type Known = { text: string; folded: Folded; starts: { at: number; entry: Entry }[] };
export type Search = { words: string; finds: Find[]; /** Chapters looked through. */ done: number; busy: boolean; failed: number };
const NOTHING: Search = { words: "", finds: [], done: 0, busy: false, failed: 0 };

/** Where each entry of the contents begins in this chapter, in letters. */
function startsOf(body: HTMLElement, entries: Entry[]) {
  const panels = new Map(entries.filter((e) => e.panel).map((e) => [String(e.panel), e])), ids = new Map(entries.filter((e) => e.to).map((e) => [`b-${e.to}`, e]));
  const starts = entries.filter((e) => !e.panel && !e.to).map((entry) => ({ at: 0, entry }));
  if (!panels.size && !ids.size) return starts;
  const walker = body.ownerDocument.createTreeWalker(body, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
  let letters = 0;
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    if (node.nodeType === 3) { letters += (node as Text).length; continue; }
    const entry = panels.get((node as Element).getAttribute("data-p") ?? "") ?? ids.get((node as Element).id);
    if (entry) starts.push({ at: letters, entry });
  }
  return starts;
}

/** Keeps what was found while the panel is closed. */
export function useSearch(load: (chapter: number) => Promise<string>, count: number, about: Contents | null) {
  const [search, setSearch] = useState(NOTHING), run = useRef(0), known = useRef(new Map<number, Known>());
  useEffect(() => { known.current.clear(); }, [about]);
  useEffect(() => () => { run.current++; }, []);
  const open = async (chapter: number): Promise<Known> => {
    const before = known.current.get(chapter);
    if (before) return before;
    const body = unshown(await load(chapter)), text = body.textContent ?? "";
    const now = { text, folded: fold(text), starts: startsOf(body, about?.contents.filter((e) => e.chapter === chapter) ?? []) };
    known.current.set(chapter, now);
    return now;
  };
  const start = async (words: string) => {
    const mine = ++run.current, finds: Find[] = [];
    if (!words.trim()) return setSearch(NOTHING);
    let failed = 0, last = performance.now();
    setSearch({ ...NOTHING, words, busy: true });
    for (let chapter = 0; chapter < count && finds.length < MOST; chapter++) {
      for (let next = chapter + 1; next < Math.min(count, chapter + AHEAD); next++) load(next).catch(() => {});
      try {
        const { text, folded, starts } = await open(chapter);
        for (const m of matches(text, folded, words, MOST - finds.length)) {
          const entry = starts.filter((s) => s.at <= m.start).at(-1)?.entry ?? about?.contents.filter((e) => e.chapter < chapter).at(-1);
          finds.push({ ...m, chapter, title: entry?.title ?? t("Part {{number}}", { number: String(chapter + 1) }) });
        }
      } catch { failed++; }
      if (run.current !== mine) return;
      if (performance.now() - last > HOLD) {        // let the page answer in between
        setSearch({ words, finds: [...finds], done: chapter + 1, busy: true, failed });
        await new Promise((r) => setTimeout(r));
        if (run.current !== mine) return;
        last = performance.now();
      }
    }
    setSearch({ words, finds, done: count, busy: false, failed });
  };
  return { search, start };
}

export function SearchPanel({ search, count, onSearch, onPick, onClose }: { search: Search; count: number; onSearch: (words: string) => void; onPick: (find: Find) => void; onClose: () => void }) {
  const field = useRef<HTMLInputElement>(null), timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const { words, finds, done, busy, failed } = search;
  useEffect(() => { field.current?.focus(); field.current?.select(); return () => clearTimeout(timer.current); }, []);
  const said = busy ? t("Searching, {{done}} of {{count}} chapters", { done: String(done), count: String(count) }) : !words ? "" : !finds.length ? t("Nothing found")
    : finds.length >= MOST ? t("The first {{count}} places", { count: MOST }) : t("{{count}} places", { count: finds.length });
  return (
    <div class="book-panel searching" role="dialog" aria-label={t("Search in the book")}>
      <div class="head"><h2>{t("Search")}</h2><button class="button" onClick={onClose}>{t("Close search")}</button></div>
      <form onSubmit={(e) => { e.preventDefault(); clearTimeout(timer.current); onSearch(field.current!.value); }}>
        <input ref={field} type="search" class="field" aria-label={t("Words to find")} placeholder={t("Words to find")} maxLength={200} defaultValue={words} autocomplete="off"
          onInput={(e) => { const next = e.currentTarget.value; clearTimeout(timer.current); if (next.trim().length !== 1) timer.current = setTimeout(() => onSearch(next), WAIT); }} />
      </form>
      <p class="quiet" role="status">{said}{!busy && failed > 0 && `. ${t("{{count}} chapters could not be read", { count: failed })}`}</p>
      {!!finds.length && (
        <ul>{finds.map((f) => (
          <li key={`${f.chapter}/${f.start}`}><button onClick={() => onPick(f)}><small>{f.title}</small><span>{f.before}<mark>{f.text}</mark>{f.after}</span></button></li>
        ))}</ul>
      )}
    </div>
  );
}
