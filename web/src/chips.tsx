/** Names as chips, with a box that suggests names used before, and for authors what each did. */
import { t } from "./i18n";
import { useId, useRef, useState } from "preact/hooks";
import { all, COMMAS, type ListField, type Names, ROLES, toggled } from "./edit";

type Props = {
  field: ListField; names: Names; options: string[]; onNames: (names: Names) => void;
  roles?: [string, string][]; onRoles?: (roles: [string, string][]) => void;
};

const fold = (s: string) => s.toLowerCase();
const ADD: Record<ListField, string> = { authors: t("Add an author"), genres: t("Add a genre"), labels: t("Add a tag"), characters: t("Add a character"), teams: t("Add a team"), arcs: t("Add a story arc") };
const SUGGESTED: Record<ListField, string> = { authors: t("Suggested authors"), genres: t("Suggested genres"), labels: t("Suggested tags"), characters: t("Suggested characters"), teams: t("Suggested teams"), arcs: t("Suggested arcs") };

export function Chips({ field, names, options, onNames, roles, onRoles }: Props) {
  const id = useId(), box = useRef<HTMLInputElement>(null);
  const [active, setActive] = useState(-1), [open, setOpen] = useState<string | null>(null);
  const typed = fold(names.text.trim());
  const shown = typed
    ? options.filter((o) => fold(o).includes(typed) && !names.list.some((n) => fold(n) === fold(o))).slice(0, 8)
    : [];
  const add = (text = names.text) => {
    onNames({ list: all(field, { list: names.list, text }), text: "" });
    setActive(-1);
  };
  const remove = (name: string, item: Element) => {
    // The chip goes, so the one beside it gets the focus
    const beside = (item.nextElementSibling ?? item.previousElementSibling)?.querySelector<HTMLElement>("button[data-remove]");
    (beside ?? box.current)?.focus();
    onNames({ ...names, list: names.list.filter((x) => x !== name) });
  };
  const keys = (e: KeyboardEvent) => {
    if (e.key === "ArrowDown" && shown.length) { e.preventDefault(); setActive((a) => (a + 1) % shown.length); }
    else if (e.key === "ArrowUp" && shown.length) { e.preventDefault(); setActive((a) => (a <= 0 ? shown.length - 1 : a - 1)); }
    else if (e.key === "Escape" && shown.length) { e.preventDefault(); e.stopPropagation(); onNames({ ...names, text: "" }); }
    else if (e.key === "Enter" || (e.key === "," && COMMAS[field])) {
      e.preventDefault();
      add(active >= 0 && shown[active] ? shown[active] : names.text);
    }
  };
  const did = (name: string) => ROLES.filter(([role]) => roles?.some(([n, r]) => n === name && r === role));
  return (
    <div class="chipped">
      {!!names.list.length && (
        <ul class="chips">
          {names.list.map((n) => (
            <li key={n}>
              <span>{n}{roles && !!did(n).length && <small> {did(n).map(([, label]) => label).join(", ")}</small>}</span>
              {roles && onRoles && (
                <button type="button" class="roled" aria-label={t("Roles of {{name}}", { name: n })} aria-expanded={open === n} onClick={() => setOpen(open === n ? null : n)}>▾</button>
              )}
              <button type="button" data-remove aria-label={t("Remove {{name}}", { name: n })} onClick={(e) => remove(n, e.currentTarget.parentElement!)}>×</button>
              {roles && onRoles && open === n && (
                <fieldset class="roles">
                  <legend>{t("What {{name}} did", { name: n })}</legend>
                  {ROLES.map(([role, label]) => (
                    <label key={role}>
                      <input type="checkbox" checked={roles.some(([x, r]) => x === n && r === role)} onChange={() => onRoles(toggled(roles, n, role))} /> {label}
                    </label>
                  ))}
                </fieldset>
              )}
            </li>
          ))}
        </ul>
      )}
      <div class="adding">
        <input ref={box} class="field" aria-label={ADD[field]} placeholder={ADD[field]} value={names.text} autocomplete="off"
          maxLength={COMMAS[field] ? 20_000 : 200 /* many can be pasted */}
          role="combobox" aria-expanded={!!shown.length} aria-controls={id} aria-autocomplete="list"
          aria-activedescendant={active >= 0 && shown[active] ? `${id}-${active}` : undefined}
          onInput={(e) => { onNames({ ...names, text: e.currentTarget.value }); setActive(-1); }}
          onKeyDown={keys} />
        <button type="button" class="button" disabled={!names.text.trim()} onClick={() => add()}>{t("Add")}</button>
        {!!shown.length && (
          <ul class="suggested" role="listbox" id={id} aria-label={SUGGESTED[field]}>
            {shown.map((o, i) => (
              <li key={o} id={`${id}-${i}`} role="option" aria-selected={i === active}
                onMouseDown={(e) => { e.preventDefault(); add(o); box.current?.focus(); }}>{o}</li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
