/** What was found for a reading list from a file, to correct before it is saved. */
import { t } from "../i18n";
import { useState } from "preact/hooks";
import { api } from "../api";
import { NameForm } from "../cards";
import { search } from "../library";
import { calledIn } from "../lists";
import { useMe } from "../me";
import { useMore } from "../more";
import { to } from "../route";
import type { Comic, ReadList } from "../types";

type Row = ReadList["entries"][number] & { at: number; comic: string | null };
const PARTS = { unsure: t("Unsure"), missing: t("Not in your library"), sure: t("Found") } as const;

function Entry({ row, known, comics, onPick }: { row: Row; known: Map<string, Comic>; comics: Comic[]; onPick: (id: string | null) => void }) {
  const [open, setOpen] = useState(false), [text, setText] = useState(""), called = calledIn(row), now = row.comic ? known.get(row.comic) : undefined;
  const found = text.trim() ? search(comics, text).comics.slice(0, 8) : row.comics.flatMap((id) => known.get(id) ?? []);
  const pick = (id: string | null) => { onPick(id); setOpen(false); };
  return (
    <li>
      <span><b>{called}</b><small>{now ? t("Is {{title}}", { title: now.title }) : row.state === "unsure" && row.comics.length ? t("Could be one of yours. Stays a gap until you choose") : t("Stays a gap until it is added")}</small></span>
      <div>
        <button type="button" class="button" aria-expanded={open} aria-label={t("Choose for {{title}}", { title: called })} onClick={() => setOpen(!open)}>{t("Choose")}</button>
        {now && <button type="button" class="button" aria-label={t("Not this one for {{title}}", { title: called })} onClick={() => pick(null)}>{t("Not this one")}</button>}
      </div>
      {open && (
        <div class="found choosing" role="group" aria-label={t("Titles for {{title}}", { title: called })}>
          <input class="field" type="search" placeholder={t("Search your titles")} aria-label={t("Search your titles")} value={text} onInput={(e) => setText(e.currentTarget.value)} />
          {found.map((c) => <button key={c.id} type="button" class="button" onClick={() => pick(c.id)}>{c.title}{c.year ? ` (${c.year})` : ""}</button>)}
          {!found.length && <p>{text.trim() ? t("Nothing found.") : t("Type a title to look for it.")}</p>}
        </div>
      )}
    </li>
  );
}

export function Importing({ list, comics, library, onClose, onSaved }: { list: ReadList; comics: Comic[]; library: string; onClose: () => void; onSaved: () => Promise<unknown> }) {
  const known = new Map(comics.map((c) => [c.id, c]));
  const [rows, setRows] = useState<Row[]>(() => list.entries.map((e, at) => ({ ...e, at, comic: e.state === "sure" ? e.comics[0] ?? null : null })));
  const order = (Object.keys(PARTS) as (keyof typeof PARTS)[]).flatMap((state) => rows.filter((r) => r.state === state)), { some, end } = useMore(order, "import");
  const { me } = useMe(), where = me.libraries.find((l) => l.id === library)?.name, gaps = rows.filter((r) => !r.comic).length;
  return (
    <div class="settings importing">
      <h1>{t("Import a list")}</h1>
      <p>{t("{{titles}} found, {{gaps}} not. What is not found stays in the list as a gap that only you see, and fills itself when the title is added.", { titles: t("{{count}} titles", { count: rows.length - gaps }), gaps })}</p>
      {me.libraries.length > 1 && where && <p>{t("It only looks for titles in the library {{name}}, and the list will be of that one.", { name: where })}</p>}
      <NameForm label={t("Name")} name={list.name.slice(0, 100)} button={t("Save the list")} onName={async (name) => {
        const entries = rows.map(({ comic, series, number, volume, year }) => ({ comic, series, number, volume, year }));
        const { id } = await api<{ id: string }>("collections/import", { method: "POST", body: { name, entries, library: library || null } });
        await onSaved();
        location.hash = to("collections", id);
      }} />
      <button type="button" class="button" onClick={onClose}>{t("Cancel")}</button>
      {(Object.keys(PARTS) as (keyof typeof PARTS)[]).map((state) => {
        const here = some.filter((r) => r.state === state);
        return !!here.length && (
          <section key={state} aria-label={PARTS[state]}>
            <h2>{PARTS[state]}, {rows.filter((r) => r.state === state).length.toLocaleString()}</h2>
            <ul class="rows">{here.map((r) => <Entry key={r.at} row={r} known={known} comics={comics} onPick={(comic) => setRows((all) => all.map((x) => (x.at === r.at ? { ...x, comic } : x)))} />)}</ul>
          </section>
        );
      })}
      {end}
    </div>
  );
}
