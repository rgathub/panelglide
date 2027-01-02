/** Making a collection of what the library shows, and the years to filter by. */
import { t } from "../i18n";
import { useRef, useState } from "preact/hooks";
import { api } from "../api";
import { focusTitle } from "../cards";
import { sent, type Shown } from "../finding";
import { yearsOf } from "../library";
import { useMe } from "../me";
import { to } from "../route";

/** A collection that goes on filling itself with what is shown now. */
export function SaveAs({ view }: { view: Shown }) {
  const { library } = useMe(), [naming, setNaming] = useState(false), [problem, setProblem] = useState(""), name = useRef<HTMLInputElement>(null), home = useRef<HTMLInputElement>(null), busy = useRef(false);
  const close = () => { setNaming(false); setProblem(""); focusTitle(); };
  const save = async () => {
    if (busy.current) return;
    busy.current = true;
    try {
      const { id } = await api<{ id: string }>("filters", { method: "POST", body: { name: name.current!.value, home: home.current!.checked, library, view: sent(view) } });
      location.hash = to("collections", id);
    } catch (e) {
      setProblem((e as Error).message);
    } finally {
      busy.current = false;
    }
  };
  if (!naming) return <button type="button" class="button" title={t("A collection that fills itself with what fits these filters")} onClick={() => setNaming(true)}>{t("Save as collection")}</button>;
  return (
    <form class="naming keeping" aria-label={t("Save as collection")} onSubmit={(e) => { e.preventDefault(); void save(); }} onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); close(); } }}>
      <input ref={(el) => { if (el && !name.current) el.focus(); name.current = el; }} class="field" aria-label={t("Name")} placeholder={t("Name")} maxLength={100} required />
      <label><input ref={home} type="checkbox" />{" "}{t("Show on Home")}</label>
      <button class="button main">{t("Save")}</button>
      <button type="button" class="button" onClick={close}>{t("Cancel")}</button>
      {problem && <p class="problem" role="alert">{problem}</p>}
    </form>
  );
}

/** From one year to another. Either can be left out. */
export function Years({ onPick }: { onPick: (years: string) => void }) {
  const [from, setFrom] = useState(""), [to, setTo] = useState(""), value = yearsOf(from, to);
  const field = (label: string, now: string, set: (text: string) => void) => (
    <input class="field" inputMode="numeric" maxLength={4} autocomplete="off" aria-label={label} placeholder={label} value={now} onInput={(e) => set(e.currentTarget.value)} />
  );
  return (
    <form class="years" aria-label={t("Filter by years")} onSubmit={(e) => { e.preventDefault(); if (value) onPick(value); }}>
      {field(t("From year"), from, setFrom)}{field(t("To year"), to, setTo)}
      <button class="button main" disabled={!value}>{t("Show")}</button>
    </form>
  );
}
