/** Filters that are kept under a name, and the years to filter by. */
import { t } from "../i18n";
import { useEffect, useRef, useState } from "preact/hooks";
import { api, useLoad } from "../api";
import { Asking, focusTitle, Unready } from "../cards";
import { type Shown, viewOf } from "../finding";
import { yearsOf } from "../library";
import { useMe } from "../me";
import { replace } from "../route";
import { remember } from "../settings";
import type { SavedFilter } from "../types";

/** The one that was opened, until another list is made. It stays while the page does. */
let opened = "";
export const openedFilter = () => opened;
export const closeFilter = () => { opened = ""; };
export function openFilter(one: SavedFilter) {
  opened = one.id;
  remember(viewOf(one.view));
}
const sent = ({ filters, sort, descending, group }: Shown): SavedFilter["view"] => ({ filters, sort, descending, grouped: group });

/** The address of a saved filter: opens it in the library it belongs to. */
export function OpenSaved({ id }: { id: string }) {
  const { data, error, fresh } = useLoad<SavedFilter[]>("filters"), { library, pick } = useMe(), one = data?.find((f) => f.id === id);
  useEffect(() => {
    if (!one && !fresh) return;
    if (one) {
      openFilter(one);
      if (one.library !== library) pick(one.library);
    }
    replace("#/library");
  }, [one, fresh]);
  return error ? <Unready title={t("The filter did not load")} error={error} /> : null;
}

/** Keeps the list that is shown, or changes the kept one that is open. */
export function Saving({ all, view, linked, onChange }: { all: SavedFilter[]; view: Shown; /** The list came from a link, not from the menu, so it is not the open one. */ linked: boolean; onChange: () => Promise<unknown> }) {
  const { library } = useMe(), one = linked ? undefined : all.find((f) => f.id === opened && f.library === library);
  const [naming, setNaming] = useState(false), [problem, setProblem] = useState(""), name = useRef<HTMLInputElement>(null), home = useRef<HTMLInputElement>(null);
  const run = async (what: () => Promise<unknown>) => {
    try {
      await what();
      setProblem("");
    } catch (e) {
      return setProblem((e as Error).message);
    }
    await onChange();
    setNaming(false);
    focusTitle();
  };
  const change = (body: Partial<SavedFilter>) => api(`filters/${one!.id}`, { method: "PUT", body });
  const save = async () => {
    const chosen = { name: name.current!.value, home: home.current!.checked };
    if (one) return change(chosen);
    const { id } = await api<{ id: string }>("filters", { method: "POST", body: { ...chosen, library, view: sent(view) } });
    opened = id;
    remember(view);
    if (linked) location.hash = "#/library";
  };
  if (naming) {
    return (
      <form class="naming keeping" aria-label={t("Save filter")} onSubmit={(e) => { e.preventDefault(); void run(save); }}
        onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); setNaming(false); setProblem(""); focusTitle(); } }}>
        <input ref={(el) => { if (el && !name.current) el.focus(); name.current = el; }} class="field" aria-label={t("Name of the filter")} placeholder={t("Name of the filter")} defaultValue={one?.name ?? ""} maxLength={100} required />
        <label><input ref={home} type="checkbox" defaultChecked={one?.home} />{" "}{t("Show on Home")}</label>
        <button class="button main">{t("Save")}</button>
        <button type="button" class="button" onClick={() => { setNaming(false); setProblem(""); focusTitle(); }}>{t("Cancel")}</button>
        {problem && <p class="problem" role="alert">{problem}</p>}
      </form>
    );
  }
  if (!one) return <button type="button" class="button" onClick={() => setNaming(true)}>{t("Save filter")}</button>;
  const changed = JSON.stringify(sent(viewOf(one.view))) !== JSON.stringify(sent(view));
  return (
    <div class="kept">
      <strong>{one.name}</strong>
      {changed && <button type="button" class="button main" onClick={() => run(() => change({ view: sent(view) }))}>{t("Save changes")}</button>}
      <button type="button" class="button" title={t("Its name, and whether it is on Home")} onClick={() => setNaming(true)}>{t("Rename")}</button>
      <Asking button={t("Delete")} sure={t("Delete the filter")} onYes={async () => { await api(`filters/${one.id}`, { method: "DELETE" }); closeFilter(); await onChange(); }}>{t("No comic is deleted.")}</Asking>
      {problem && <p class="problem" role="alert">{problem}</p>}
    </div>
  );
}

/** From one year to another. Either can be left out. */
export function Years({ onPick, onClose }: { onPick: (years: string) => void; onClose: () => void }) {
  const [from, setFrom] = useState(""), [to, setTo] = useState(""), value = yearsOf(from, to);
  const field = (label: string, now: string, set: (text: string) => void, first = false) => (
    <input ref={(el) => { if (first && el && !el.dataset.met) { el.dataset.met = "1"; el.focus(); } }} class="field" inputMode="numeric" maxLength={4} autocomplete="off" aria-label={`${label} year`} placeholder={`${label} year`} value={now} onInput={(e) => set(e.currentTarget.value)} />
  );
  return (
    <form class="naming years" aria-label={t("Filter by years")} onSubmit={(e) => { e.preventDefault(); if (value) { onPick(value); focusTitle(); } }}
      onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); onClose(); focusTitle(); } }}>
      {field("From", from, setFrom, true)}{field("To", to, setTo)}
      <button class="button main" disabled={!value}>{t("Show")}</button>
      <button type="button" class="button" onClick={() => { onClose(); focusTitle(); }}>{t("Cancel")}</button>
    </form>
  );
}
