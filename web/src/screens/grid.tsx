/** Several comics at once, as a grid: a row each, and a value for a whole column. */
import { t } from "../i18n";
import { useMemo, useState } from "preact/hooks";
import { api, Refused, useLoad } from "../api";
import { Notice, Unready } from "../cards";
import { chosenComics } from "../edit";
import { applyAll, COLUMNS, LISTS, type Column, type How, numberFrom, type Row, rowOf, rowsToSave } from "../grid";
import { called } from "../library";
import { useMe } from "../me";
import { goTo, to, useScroll } from "../route";
import type { Comic } from "../types";
import { Leaving, useGoOn } from "./edit";

export function EditSeveral() {
  const { me } = useMe(), { data, error } = useLoad<Comic[]>("comics");
  const [chosen] = useState(chosenComics);
  if (!me.edit || !chosen?.ids.length) return <Notice title={t("Nothing is chosen")}><p>{t("Choose them with Select in the library, or open a series.")}</p><a class="button" href="#/library">{t("Library")}</a></Notice>;
  if (!data) return <Unready title={t("The comics did not load")} error={error} />;
  const known = new Map(data.map((c) => [c.id, c]));
  const comics = chosen.ids.flatMap((id) => known.get(id) ?? []);
  if (!comics.length) return <Notice title={t("These comics are not available any more")}><a class="button" href="#/library">{t("Library")}</a></Notice>;
  return <Grid comics={comics} from={chosen.from} />;
}

type Problem = { text: string; row?: number; field?: string } | null;

/** For the columns that hold several names. */
const HOW_TO: Partial<Record<Column, string>> = { authors: t("How to change authors"), genres: t("How to change genres"), characters: t("How to change characters"), teams: t("How to change teams"), arcs: t("How to change story arcs") };
/** The title is never for all, and the number is counted up. */
const APPLY: Partial<Record<Column, string>> = { series: t("Apply series to all"), year: t("Apply year to all"), publisher: t("Apply publisher to all"), authors: t("Apply authors to all"), genres: t("Apply genres to all"),
  characters: t("Apply characters to all"), teams: t("Apply teams to all"), arcs: t("Apply story arcs to all"), language: t("Apply language to all") };

function Grid({ comics, from }: { comics: Comic[]; from: string }) {
  const before = useMemo(() => comics.map(rowOf), [comics]);
  const [rows, setRows] = useState(before), [problem, setProblem] = useState<Problem>(null), [saving, setSaving] = useState(false);
  const [all, setAll] = useState<Partial<Record<Column, string>>>({}), [hows, setHows] = useState<Partial<Record<Column, How>>>({});
  const goOn = useGoOn();
  useScroll(true);
  const saved = rowsToSave(before, rows);
  const altered = comics.filter((c) => saved.some((s) => s.id === c.id));
  const change = (next: Row[]) => { setRows(next); setProblem(null); };
  const cell = (i: number, column: Column, text: string) => change(rows.map((r, at) => (at === i ? { ...r, [column]: text } : r)));
  const apply = (column: Column) => {
    const text = all[column] ?? "";
    change(column === "series_index" ? numberFrom(rows, Number(text) || 0) : applyAll(rows, column, text, hows[column] ?? "replace"));
  };

  const submit = async (e: Event) => {
    e.preventDefault();
    setSaving(true);
    try {
      await api("details/rows", { method: "PUT", body: { rows: saved } });
      let next = from;
      if (from.startsWith("#/series/")) {     // which can have another name now
        const key = (await api<Comic[]>("comics").catch(() => [])).find((c) => c.id === comics[0]!.id)?.series_key;
        next = key ? to("series", key) : "#/library";
      }
      goOn(next);
    } catch (x) {
      const refused = x instanceof Refused ? x : null;
      // The server counts the rows it was sent; this finds which comic that was
      const id = refused?.row === undefined ? undefined : saved[refused.row]?.id;
      setProblem({ text: (x as Error).message, row: id === undefined ? undefined : rows.findIndex((r) => r.id === id), field: refused?.field });
      setSaving(false);
    }
  };
  const marked = (i: number, column: Column) => problem?.row === i && problem.field === column;
  return (
    <div class="settings editing grid-editing">
      <a class="back" href={from}>{t("Back")}</a>
      <h1>{t("Edit details of {{titles}}", { titles: called(comics) })}</h1>
      <p>{t("Change any cell, or give a whole column one value. Names are told apart by commas; one with a comma in it goes in quotes, like &quot;Moore, Alan&quot;.")}</p>
      <form onSubmit={submit}>
        <div class="grid-scroll">
          <table class="batch">
            <thead>
              <tr>{COLUMNS.map(([c, name]) => <th key={c} scope="col">{name}</th>)}</tr>
              <tr class="for-all">
                {COLUMNS.map(([c, name]) => (
                  <td key={c}>
                    {c !== "title" && (
                      <div class="all">
                        {LISTS.has(c) && (
                          <select aria-label={HOW_TO[c]} value={hows[c] ?? "replace"} onChange={(e) => setHows({ ...hows, [c]: e.currentTarget.value as How })}>
                            <option value="add">{t("Add")}</option><option value="replace">{t("Replace")}</option><option value="remove">{t("Remove")}</option>
                          </select>
                        )}
                        <input class="field" aria-label={c === "series_index" ? t("Number from") : t("{{column}} for all", { column: name })} placeholder={c === "series_index" ? t("From") : t("For all")}
                          value={all[c] ?? ""} inputMode={c === "year" || c === "series_index" ? "decimal" : undefined}
                          onInput={(e) => setAll({ ...all, [c]: e.currentTarget.value })}
                          onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); apply(c); } }} />
                        <button type="button" class="button" aria-label={c === "series_index" ? t("Number them in this order") : APPLY[c]}
                          disabled={c === "series_index" && !(all[c] ?? "").trim()} onClick={() => apply(c)}>{c === "series_index" ? t("Number") : t("Apply")}</button>
                      </div>
                    )}
                  </td>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={r.id}>
                  {COLUMNS.map(([c, name]) => (
                    <td key={c} class={marked(i, c) ? "wrong" : undefined}>
                      <input class="field" aria-label={t("{{column}} of {{title}}", { column: name, title: before[i]!.title })} value={r[c]} aria-invalid={marked(i, c) || undefined}
                        required={c === "title"} maxLength={LISTS.has(c) && c !== "authors" ? 20_000 : 500}
                        inputMode={c === "year" || c === "series_index" ? "decimal" : undefined}
                        onInput={(e) => cell(i, c, e.currentTarget.value)} />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p role="status">{saved.length ? t("{{titles}} change.", { titles: called(altered), count: altered.length }) : t("Nothing changes yet.")}</p>
        {problem && <p class="problem" role="alert">{problem.row !== undefined && problem.row >= 0 ? `${before[problem.row]!.title}: ` : ""}{problem.text}</p>}
        <Leaving changed={!!saved.length} />
        <div class="actions saving">
          <button class="button main" disabled={saving || !saved.length}>{problem ? t("Try again") : t("Save {{titles}}", { titles: called(altered.length ? altered : comics) })}</button>
          <a class="button" href={from} onClick={(e) => { if (!saved.length) { e.preventDefault(); goTo(from); } }}>{t("Cancel")}</a>
        </div>
      </form>
    </div>
  );
}
