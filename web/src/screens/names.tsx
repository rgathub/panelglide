/** Settings, Names: another name for an author, a series or a publisher, in all titles. The files stay as they are. */
import { t } from "../i18n";
import { useRef, useState } from "preact/hooks";
import { api, useLoad } from "../api";
import { focused, Unready, useReturn } from "../cards";
import { useComics, useMe } from "../me";
import { useMore } from "../more";
import type { Names, NameKind, Spelled } from "../types";

const KINDS: Record<NameKind, { title: string; find: string }> = { authors: { title: t("Authors"), find: t("Find an author") },
  series: { title: t("Series", { count: 2 }), find: t("Find a series") }, publishers: { title: t("Publishers"), find: t("Find a publisher") } };
const plain = (s: string) => s.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase();
/** The server compares names like this. */
const same = (a: string, b: string) => a.normalize("NFC").toLowerCase() === b.normalize("NFC").toLowerCase();
type Named = Names["names"][number];

/** Says first when the name becomes one with another. */
function NameRow({ one, kind, all, where, onSaved }: { one: Named; kind: NameKind; all: Named[]; /** The library, when there are several. */ where?: string; onSaved: () => Promise<unknown> }) {
  const [open, setOpen] = useState(false), [into, setInto] = useState<Named | null>(null), [problem, setProblem] = useState("");
  const field = useRef<HTMLInputElement>(null), opener = useReturn(open), { name, library } = one;
  const close = () => { setOpen(false); setInto(null); setProblem(""); };
  const save = async (now: string) => {
    try {
      await api(`names/${kind}`, { method: "PUT", body: { name, now, library } });
      close();
      await onSaved();
    } catch (e) {
      setInto(null);
      setProblem((e as Error).message);
    }
  };
  return (
    <li>
      <span><b>{name}</b><small>{[t("{{count}} titles", { count: one.comics }), where].filter(Boolean).join(", ")}</small></span>
      <div>
        {!open ? <button type="button" class="button" ref={opener} aria-label={t("Rename {{name}}", { name })} onClick={() => setOpen(true)}>{t("Rename")}</button> : into ? (
          <div class="asking">
            <span>{t("{{name}} is there already, with {{titles}}. The two become one.", { name: into.name, titles: t("{{count}} titles", { count: into.comics }) })}</span>
            <button type="button" class="button" onClick={() => save(into.name)}>{t("Merge into {{name}}", { name: into.name })}</button>
            <button type="button" class="button" ref={focused} onClick={() => setInto(null)}>{t("Cancel")}</button>
          </div>
        ) : (
          <form onSubmit={(e) => {
            e.preventDefault();
            const next = field.current!.value.trim().replace(/\s+/g, " ");
            if (!next || next === name) return close();
            const there = same(next, name) ? undefined : all.find((n) => n.library === library && same(n.name, next));
            if (there) setInto(there);
            else void save(next);
          }}>
            <input ref={(el) => { if (el && !field.current) el.focus(); field.current = el; }} class="field" aria-label={t("New name for {{name}}", { name })} defaultValue={name} maxLength={500} required />
            <button class="button">{t("Save")}</button>
            <button type="button" class="button" onClick={close}>{t("Cancel")}</button>
            {problem && <p class="problem" role="alert">{problem}</p>}
          </form>
        )}
      </div>
    </li>
  );
}

export function NamesPage() {
  const [kind, setKind] = useState<NameKind>("authors"), [words, setWords] = useState(""), [said, setSaid] = useState("");
  const { data, error, reload } = useLoad<Names>(`names/${kind}`), { reload: again } = useComics(), { me } = useMe();
  const { title, find } = KINDS[kind], asked = plain(words).split(/\s+/).filter(Boolean);
  const found = (data?.names ?? []).filter((n) => { const text = plain(n.name); return asked.every((w) => text.includes(w)); });
  const { some, end } = useMore(found, `${kind} ${words}`);
  const where = (id: string) => (id && me.libraries.length > 1 ? me.libraries.find((l) => l.id === id)?.name : undefined);
  const saved = () => Promise.all([reload(), again()]);
  return (
    <div class="settings names">
      <h1>{t("Names")}</h1>
      <p>{t("Give an author, a series or a publisher another name in all titles, also in those that are added later. A name that is there already becomes one with it. Your files stay as they are.")}</p>
      <div class="finding-names">
        <label>{t("Kind")}<select class="field" value={kind} onChange={(e) => { setKind(e.currentTarget.value as NameKind); setWords(""); setSaid(""); }}>
            {Object.entries(KINDS).map(([id, k]) => <option key={id} value={id}>{k.title}</option>)}
          </select>
        </label>
        <label>{find}<input class="field" type="search" value={words} onInput={(e) => setWords(e.currentTarget.value)} /></label>
      </div>
      {!data ? <Unready title={t("The names did not load")} error={error} /> : (
        <>
          {!!(data.changed.length || said) && (
            <section aria-labelledby="changed-names">
              <h2 id="changed-names">{t("Changed names")}</h2>
              <p>{t("Undo brings back what the files say, once they are scanned.")}</p>
              <ul class="rows" aria-labelledby="changed-names">
                {data.changed.map(({ name, now, library }) => (
                  <li key={library + name}>
                    <span>{name}<small>{[t("Shown as {{name}}", { name: now }), where(library)].filter(Boolean).join(", ")}</small></span>
                    <div><button type="button" class="button" aria-label={t("Undo {{name}}", { name })} onClick={async () => {
                      try {
                        await api(`names/${kind}/undo`, { method: "POST", body: { name, library } });
                        setSaid(t("{{name}} comes back as the files are scanned.", { name }));
                      } catch (e) {
                        setSaid((e as Error).message);
                      }
                      await saved();
                    }}>{t("Undo")}</button></div>
                  </li>
                ))}
              </ul>
              <p role="status">{said}</p>
            </section>
          )}
          <section aria-labelledby="all-names">
            <h2 id="all-names">{title}</h2>
            {!found.length && <p>{words ? t("No name has these words.") : t("There are none yet.")}</p>}
            <ul class="rows" aria-labelledby="all-names">
              {some.map((n) => <NameRow key={kind + n.library + n.name} one={n} kind={kind} all={data.names} where={where(n.library)} onSaved={saved} />)}
            </ul>
            {end}
          </section>
        </>
      )}
    </div>
  );
}

/** In Check-up: one name in several spellings, to choose the right one. */
export function SpelledRow({ one: { kind, library, names }, busy, act }: { one: Spelled; busy: boolean; act: (does: () => Promise<unknown>) => Promise<void> }) {
  const [right, setRight] = useState(names[0]!.name), { reload } = useComics();
  const what = { authors: t("Author"), series: t("Series", { count: 1 }), publishers: t("Publisher") }[kind];
  const use = async () => {
    for (const { name } of names) if (name !== right) await api(`names/${kind}`, { method: "PUT", body: { name, now: right, library } });
    await reload();
  };
  return (
    <li>
      <fieldset class="spellings">
        <legend>{what}</legend>
        {names.map(({ name, comics }) => (
          <label key={name}><input type="radio" name={`${kind} ${library} ${names[0]!.name}`} checked={right === name} onChange={() => setRight(name)} /><span>{name}<small>{t("{{count}} titles", { count: comics })}</small></span></label>
        ))}
      </fieldset>
      <div>
        <button type="button" class="button" disabled={busy} onClick={() => act(use)}>{t("Use {{name}}", { name: right })}</button>
        <button type="button" class="button" disabled={busy} onClick={() => act(() => api("checkup/apart", { method: "PUT", body: { kind, library, names: names.map((n) => n.name) } }))}>{t("Keep them apart")}</button>
      </div>
    </li>
  );
}
