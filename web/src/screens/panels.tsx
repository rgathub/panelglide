/** Panels from another PanelGlide: choose a file, see which comics it is for, then import them. */
import { t } from "../i18n";
import { Fragment } from "preact";
import { useRef, useState } from "preact/hooks";
import { api } from "../api";
import { useMore } from "../more";
import type { PanelFile } from "../types";

type Entry = PanelFile["entries"][number];
const PARTS = { unsure: t("To check"), ready: t("Ready to import"), broken: t("Cannot be used"), missing: t("Not in your library"), double: t("Twice in this file"), same: t("Nothing new") } as const;
const ORDER = Object.keys(PARTS) as (keyof typeof PARTS)[];
const keyOf = (entry: number, comic: string) => `${entry} ${comic}`;

/** Without new panels, a comic can still get the direction of the file. */
const partOf = (e: Entry) => (e.state === "same" && e.comics.some((c) => c.direction) ? "ready" : e.state);

/** What it brings for one comic. */
const brings = (c: Entry["comics"][number]) => !c.changes && !c.kept ? t("The panels are the same") : [
  c.pages < c.of ? t("Panels for {{pages}} of {{of}} pages", { pages: c.pages, of: c.of }) : t("Panels for all {{count}} pages", { count: c.of }),
  !!c.corrected && t("{{count}} pages corrected by hand", { count: c.corrected }),
  !!c.kept && t("{{count}} pages keep your own correction", { count: c.kept }),
].filter(Boolean).join(", ");

/** With `comic`, only for that one. */
export function ImportPanels({ comic, onDone }: { comic?: string; onDone?: () => void }) {
  const [found, setFound] = useState<PanelFile | null>(null), [ticked, setTicked] = useState<string[]>([]), [turned, setTurned] = useState<string[]>([]);
  const [problem, setProblem] = useState(""), [busy, setBusy] = useState(false), [done, setDone] = useState(""), file = useRef<HTMLInputElement>(null);
  const rows = ORDER.flatMap((state) => (found?.entries ?? []).filter((e) => partOf(e) === state)), { some, end } = useMore(rows, "panels");
  const ready = rows.filter((e) => partOf(e) === "ready").flatMap((e) => e.comics.filter((c) => c.changes || turned.includes(c.id)).map((c) => c.id));
  const chosen = rows.filter((e) => e.state === "unsure").flatMap((e) => e.comics.filter((c) => ticked.includes(keyOf(e.entry, c.id)) && (c.changes || turned.includes(c.id))).map((c) => ({ entry: e.entry, comic: c.id })));
  const used = new Set([...ready, ...chosen.map((c) => c.comic)]), count = used.size;
  const attempt = async (what: () => Promise<unknown>) => {
    setBusy(true);
    setProblem("");
    try {
      await what();
    } catch (e) {
      setProblem((e as Error).message);
    }
    setBusy(false);
  };
  const open = (picked?: File) => picked && attempt(async () => {
    setDone("");
    setTicked([]);
    const sent = await api<PanelFile>(`panels/files${comic ? `?comic=${encodeURIComponent(comic)}` : ""}`, { method: "POST", file: picked });
    setTurned(sent.entries.flatMap((e) => e.comics.filter((c) => c.direction && !c.chosen).map((c) => c.id)));
    setFound(sent);
  });
  const save = () => attempt(async () => {
    const { comics } = await api<{ comics: number }>(`panels/files/${found!.id}`, { method: "POST", body: { comic: comic ?? null, confirmed: chosen, directions: turned.filter((id) => used.has(id)) } });
    setFound(null);
    setDone(t("Imported the panels of {{count}} comics.", { count: comics }));
    onDone?.();
  });
  const cancel = () => {
    void api(`panels/files/${found!.id}`, { method: "DELETE" }).catch(() => {});       // it goes by itself after a day
    setFound(null);
  };
  const direction = (c: Entry["comics"][number]) => c.direction && (
    <label class="tick"><input type="checkbox" checked={turned.includes(c.id)} onChange={(box) => {
      const on = box.currentTarget.checked;
      setTurned((now) => (on ? [...now, c.id] : now.filter((id) => id !== c.id)));
    }} /><span>{c.direction === "rtl" ? t("Read from right to left, as on the other PanelGlide") : t("Read from left to right, as on the other PanelGlide")}</span>
      {c.chosen && <small>{t("Here it has another direction than its own files say.")}</small>}</label>
  );
  return (
    <div class="importing from-another">
      {!found && <button type="button" class="button" disabled={busy} title={t("A file that another PanelGlide exported (.json or .zip)")} onClick={() => file.current?.click()}>{busy ? t("Reading the file…") : t("Import panels")}</button>}
      <input ref={file} type="file" accept=".json,.zip" hidden aria-label={t("File with panels")} onChange={(e) => { const box = e.currentTarget, picked = box.files?.[0]; void open(picked)?.then(() => { box.value = ""; }); }} />
      {problem && <p class="problem" role="alert">{problem}</p>}
      <p role="status">{done}</p>
      {found && (
        <div role="group" aria-label={t("Panels to import")}>
          {ORDER.map((state) => {
            const here = some.filter((e) => partOf(e) === state), all = rows.filter((e) => partOf(e) === state).length;
            return !!here.length && (
              <section key={state} aria-label={PARTS[state]}>
                <h3>{PARTS[state]}, {all.toLocaleString()}</h3>
                {state === "unsure" && <p>{t("These have other pages than your comic, for example from another scan. Tick those that are the same edition.")}</p>}
                <ul class="rows">
                  {here.map((e) => (
                    <li key={e.entry}>
                      <span><b>{e.title || t("Without a title")}</b>
                        {state !== "same" && e.comics.map((c) => <Fragment key={c.id}>{state === "unsure" ? (
                          <label class="tick"><input type="checkbox" checked={ticked.includes(keyOf(e.entry, c.id))} onChange={(box) => {
                            const key = keyOf(e.entry, c.id), on = box.currentTarget.checked;
                            setTicked((now) => (on ? [...now, key] : now.filter((k) => k !== key)));
                          }} />{t("Use for {{title}}", { title: c.title })}<small>{brings(c)}</small></label>
                        ) : <small>{c.title !== e.title && `${c.title}: `}{brings(c)}</small>}
                          {(state === "ready" || ticked.includes(keyOf(e.entry, c.id))) && direction(c)}</Fragment>)}
                      </span>
                    </li>
                  ))}
                </ul>
              </section>
            );
          })}
          {end}
          <p>{t("Your own corrections stay. If only some pages of a comic match, the panel finder does the rest.")}</p>
          <div class="actions">
            {rows.some((e) => ["ready", "unsure"].includes(partOf(e))) && <button type="button" class="button main" disabled={busy || !count} onClick={() => void save()}>{busy ? t("Importing…") : t("Import {{count}} comics", { count })}</button>}
            <button type="button" class="button" disabled={busy} onClick={cancel}>{t("Cancel")}</button>
          </div>
        </div>
      )}
    </div>
  );
}
