/** What a word in a book means. */
import { useEffect, useRef, useState } from "preact/hooks";
import { api } from "../api";
import { isAway } from "../kept";
import { inEnglish, wiktionary } from "../words";

type Entry = { word: string; kind: string; meanings: { text: string; example: string; same: string[] }[] };
const FIRST = 3;

export function Meaning({ word, language, high, onClose }: { word: string; language: string | undefined; /** At the top of the screen. */ high: boolean; onClose: () => void }) {
  const [found, setFound] = useState<Entry[] | null>(), [problem, setProblem] = useState(""), [all, setAll] = useState(false);
  const box = useRef<HTMLDivElement>(null), known = inEnglish(language);
  useEffect(() => {
    box.current?.focus();
    if (!known) return;
    if (isAway()) return setProblem("The dictionary needs a connection to PanelGlide.");
    api<{ found: Entry[] | null }>(`words?word=${encodeURIComponent(word)}`).then((r) => setFound(r.found), (e: Error) => setProblem(e.message));
  }, []);
  const more = found?.some((e) => e.meanings.length > FIRST);
  return (
    <div class={high ? "note lit-note meaning" : "note lit-note low meaning"} ref={box} tabIndex={-1} role="dialog" aria-label="Meaning">
      <div class="entries">
        {!found?.length && <h2>{word}</h2>}
        {found?.map((e, i) => (
          <section key={i}>
            <h2>{e.word} <small>{e.kind}</small></h2>
            <ol>
              {e.meanings.slice(0, all ? undefined : FIRST).map((m) => (
                <li key={m.text}>{m.text}{m.example && <q>{m.example}</q>}{!!m.same.length && <small>Also: {m.same.join(", ")}</small>}</li>
              ))}
            </ol>
          </section>
        ))}
        {!known ? <p>The dictionary knows only English, and this book is in another language.</p>
          : problem ? <p role="alert">{problem}</p>
          : found === undefined ? <p role="status">Looking it up</p>
          : found === null ? <p>This copy of PanelGlide has no dictionary.</p>
          : !found.length && <p>This word is not in the dictionary.</p>}
        {!!found?.length && <small class="credit">From Open English WordNet 2026</small>}
      </div>
      {more && !all && <button class="button" onClick={() => { setAll(true); box.current?.focus(); }}>More</button>}
      {!isAway() && <a class="button" href={wiktionary(found?.[0]?.word ?? word, language)} target="_blank" rel="noopener noreferrer">Wiktionary</a>}
      <button class="button" onClick={onClose}>Done</button>
    </div>
  );
}
