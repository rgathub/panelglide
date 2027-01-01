import { t } from "../i18n";
import { useEffect, useState } from "preact/hooks";
import { api, useLoad } from "../api";
import { enter, NameForm, useOnly } from "../cards";
import { AGES, ageName } from "../ages";
import type { Comic, Tag } from "../types";

export const createTag = (name: string) => api<{ id: string }>("tags", { method: "POST", body: { name } });

/** The admin's tags on one or more comics. A box is half ticked when only some of them have the tag. */
export function TagPicker({ comics, onChange }: { comics: Pick<Comic, "id" | "tags">[]; onChange: () => Promise<void> }) {
  const { data = [], reload } = useLoad<Tag[]>("tags");
  const [open, setOpen] = useOnly(), [problem, setProblem] = useState("");
  const put = async (tag: string, tagged: boolean) => {
    await api(`tags/${tag}/comics`, { method: "PUT", body: { comics: comics.map((c) => c.id), tagged } });
    await reload();        // first, as the comic's page shows the names from it
    await onChange();
  };
  useEffect(() => { if (!comics.length) setOpen(false); }, [!comics.length]);
  const having = (tag: string) => comics.filter((c) => c.tags.includes(tag)).length;
  const used = data.filter((item) => having(item.id)).length;
  return (
    <div class="collect">
      <button class="button" aria-expanded={open} disabled={!comics.length} onClick={() => setOpen(!open)}>{used ? t("Tags ({{number}})", { number: used }) : t("Tags")}</button>
      {open && !!comics.length && (
        <fieldset ref={enter} aria-label={t("Tags")}>
          {data.map((item) => {
            const n = having(item.id);
            return (
              <label key={item.id}>
                <input type="checkbox" checked={n === comics.length} indeterminate={n > 0 && n < comics.length} onChange={async (e) => {
                  try {
                    await put(item.id, e.currentTarget.checked);
                    setProblem("");
                  } catch (x) {
                    setProblem((x as Error).message);
                  }
                }} />
                {item.name}
              </label>
            );
          })}
          <NameForm label={t("New tag")} button={t("Create and add")} onName={async (name) => put((await createTag(name)).id, true)} />
          {problem && <p class="problem" role="alert">{problem}</p>}
        </fieldset>
      )}
    </div>
  );
}

/** The admin's age rating of one or more comics, which decides who may see them. */
export function AgePicker({ comics, onChange }: { comics: Pick<Comic, "id" | "age" | "age_file" | "rated">[]; onChange: () => Promise<void> }) {
  const [open, setOpen] = useOnly(), [problem, setProblem] = useState("");
  const first = comics[0], same = !!first && comics.every((c) => c.age === first.age);
  const files = first && comics.every((c) => c.age_file === first.age_file) ? t("As the file says ({{age}})", { age: ageName(first.age_file) }) : t("As the file says");
  const put = async (age: number | null) => {
    try {
      await api("ages", { method: "PUT", body: { comics: comics.map((c) => c.id), age } });
      setProblem("");
    } catch (e) {
      setProblem((e as Error).message);
    }
    await onChange();
  };
  useEffect(() => { if (!first) setOpen(false); }, [!first]);
  const choice = (age: number | null, name: string, on: boolean) => (
    <button type="button" key={name} class="button" aria-pressed={on} onClick={() => { if (!on) put(age); }}>{name}</button>
  );
  return (
    <div class="collect">
      <button type="button" class="button" aria-expanded={open} disabled={!first} onClick={() => setOpen(!open)}>
        {same && first.age !== null ? t("Age rating: {{age}}", { age: ageName(first.age) }) : t("Age rating")}</button>
      {open && !!first && (
        <fieldset ref={enter} class="ages" aria-label={t("Age rating")}>
          {AGES.map(([age, name]) => choice(age, name, comics.every((c) => c.rated && c.age === age)))}
          {choice(null, files, comics.every((c) => !c.rated))}
          {problem && <p class="problem" role="alert">{problem}</p>}
        </fieldset>
      )}
    </div>
  );
}

/** Says of several whether they are comics or magazines. */
export function KindsPicker({ comics, onChange }: { comics: Pick<Comic, "id" | "kind" | "magazine">[]; onChange: () => Promise<void> }) {
  const [open, setOpen] = useOnly(), [said, setSaid] = useState(""), [problem, setProblem] = useState(""), [busy, setBusy] = useState(false);
  const none = !comics.length, which = comics.map((c) => c.id).join();
  useEffect(() => { if (none) setOpen(false); }, [none]);
  useEffect(() => setSaid(""), [which]);
  const put = async (magazine: boolean) => {
    setBusy(true);
    setSaid("");
    try {
      const { left } = await api<{ changed: number; left: number }>("magazines", { method: "PUT", body: { comics: comics.map((c) => c.id), magazine } });
      setProblem("");
      await onChange();
      if (left) setSaid(t("{{count}} EPUB files stay as they are, as they can only be a comic or a book.", { count: left }));
    } catch (e) {
      setProblem((e as Error).message);
    }
    setBusy(false);
  };
  const choice = (magazine: boolean, name: string) => {
    const on = comics.every((c) => c.kind === "comic" && !!c.magazine === magazine);
    return <button type="button" class="button" aria-pressed={on} disabled={busy} onClick={() => { if (!on) void put(magazine); }}>{name}</button>;
  };
  return (
    <div class="collect">
      <button type="button" class="button" aria-expanded={open} disabled={none} onClick={() => setOpen(!open)}>{t("Kind")}</button>
      {open && !none && (
        <fieldset ref={enter} class="ages" aria-label={t("Kind")}>
          {choice(false, t("Comics"))}
          {choice(true, t("Magazines"))}
          <p role="status">{said}</p>
          {problem && <p class="problem" role="alert">{problem}</p>}
        </fieldset>
      )}
    </div>
  );
}
