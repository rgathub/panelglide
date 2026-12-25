/** Finding one name among thousands, to filter by it. */
import { t } from "../i18n";
import { useMemo, useState } from "preact/hooks";
import { focusTitle } from "../cards";
import { suggest } from "../library";

const MOST = 40;
/** The label of the form and of the box, for the kinds that are built in. */
const TEXTS: Record<string, [string, string]> = {
  author: [t("Filter by author"), t("Find an author")], publisher: [t("Filter by publisher"), t("Find a publisher")], genre: [t("Filter by genre"), t("Find a genre")],
  character: [t("Filter by character"), t("Find a character")], team: [t("Filter by team"), t("Find a team")], "story arc": [t("Filter by story arc"), t("Find a story arc")],
};
type Props = { /** What the names are of, such as "author". */ kind: string; names: string[]; onPick: (name: string) => void; onClose: () => void };

export function Naming({ kind, names, onPick, onClose }: Props) {
  const [text, setText] = useState("");
  const { names: shown, more } = useMemo(() => suggest(names, text, MOST), [names, text]);
  const pick = (name: string) => { onPick(name); focusTitle(); };
  const [filter, find] = Object.hasOwn(TEXTS, kind) ? TEXTS[kind]! : [t("Filter by {{name}}", { name: kind }), /^[aeiou]/.test(kind) ? t("Find an {{name}}", { name: kind }) : t("Find a {{name}}", { name: kind })];
  return (
    <form class="naming" aria-label={filter} onSubmit={(e) => { e.preventDefault(); if (text.trim() && shown[0]) pick(shown[0]); }}
      onKeyDown={(e) => { if (e.key === "Escape") { e.preventDefault(); onClose(); focusTitle(); } }}>
      <input ref={(el) => { if (el && !el.dataset.met) { el.dataset.met = "1"; el.focus(); } }} type="search" class="field" autocomplete="off" aria-label={find} placeholder={find}
        onInput={(e) => setText(e.currentTarget.value)} />
      <button type="button" class="button" onClick={() => { onClose(); focusTitle(); }}>{t("Cancel")}</button>
      <ul>{shown.map((name) => <li key={name}><button type="button" class="button" onClick={() => pick(name)}>{name}</button></li>)}</ul>
      <p role="status">{!shown.length ? t("Nothing found") : more ? t("{{count}} more. Type to find them", { count: more }) : ""}</p>
    </form>
  );
}
