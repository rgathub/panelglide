import { useState } from "preact/hooks";
import { api, useLoad } from "../api";
import { NameForm } from "../cards";
import type { Comic, Tag } from "../types";

export const createTag = (name: string) => api<{ id: string }>("tags", { method: "POST", body: { name } });

/** The admin's tags on one or more comics. A box is half ticked when only some of them have the tag. */
export function TagPicker({ comics, onChange }: { comics: Pick<Comic, "id" | "tags">[]; onChange: () => Promise<void> }) {
  const { data = [], reload } = useLoad<Tag[]>("tags");
  const [open, setOpen] = useState(false), [problem, setProblem] = useState("");
  const put = async (tag: string, tagged: boolean) => {
    await api(`tags/${tag}/comics`, { method: "PUT", body: { comics: comics.map((c) => c.id), tagged } });
    await reload();        // first, as the comic's page shows the names from it
    await onChange();
  };
  const having = (tag: string) => comics.filter((c) => c.tags.includes(tag)).length;
  const used = data.filter((t) => having(t.id)).length;
  return (
    <div class="collect">
      <button class="button" aria-expanded={open} disabled={!comics.length} onClick={() => setOpen(!open)}>Tags{!!used && ` (${used})`}</button>
      {open && !!comics.length && (
        <fieldset aria-label="Tags">
          {data.map((t) => {
            const n = having(t.id);
            return (
              <label key={t.id}>
                <input type="checkbox" checked={n === comics.length} indeterminate={n > 0 && n < comics.length} onChange={async (e) => {
                  try {
                    await put(t.id, e.currentTarget.checked);
                    setProblem("");
                  } catch (x) {
                    setProblem((x as Error).message);
                  }
                }} />
                {t.name}
              </label>
            );
          })}
          <NameForm label="New tag" button="Create and add" onName={async (name) => put((await createTag(name)).id, true)} />
          {problem && <p class="problem" role="alert">{problem}</p>}
        </fieldset>
      )}
    </div>
  );
}
