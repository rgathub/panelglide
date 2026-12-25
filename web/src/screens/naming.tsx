/** Finding one name among thousands, to filter by it. */
import { t } from "../i18n";
import { useMemo, useState } from "preact/hooks";
import { focusTitle } from "../cards";
import { suggest } from "../library";

const MOST = 40;
type Props = { /** What the names are of, such as "author". */ kind: string; names: string[]; onPick: (name: string) => void; onClose: () => void };

export function Naming({ kind, names, onPick, onClose }: Props) {
  const [text, setText] = useState("");
  const { names: shown, more } = useMemo(() => suggest(names, text, MOST), [names, text]);
  const pick = (name: string) => { onPick(name); focusTitle(); };
  return (
    <form class="naming" aria-label={`Filter by ${kind}`} onSubmit={(e) => { e.preventDefault(); if (text.trim() && shown[0]) pick(shown[0]); }}
      onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); onClose(); focusTitle(); } }}>
      <input ref={(el) => { if (el && !el.dataset.met) { el.dataset.met = "1"; el.focus(); } }} type="search" class="field" autocomplete="off" aria-label={`Find ${/^[aeiou]/.test(kind) ? "an" : "a"} ${kind}`} placeholder={`Find ${/^[aeiou]/.test(kind) ? "an" : "a"} ${kind}`}
        onInput={(e) => setText(e.currentTarget.value)} />
      <button type="button" class="button" onClick={() => { onClose(); focusTitle(); }}>{t("Cancel")}</button>
      <ul>{shown.map((name) => <li key={name}><button type="button" class="button" onClick={() => pick(name)}>{name}</button></li>)}</ul>
      <p role="status">{!shown.length ? t("Nothing found") : more ? `${more.toLocaleString()} more. Type to find them` : ""}</p>
    </form>
  );
}
