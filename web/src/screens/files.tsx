/** All files of a comic in its folder. The admin can delete those that only support it. */
import { t, locale } from "../i18n";
import { Say } from "../say";
import { heard } from "../heard";
import { useEffect, useRef, useState } from "preact/hooks";
import { api } from "../api";
import { Asking } from "../cards";
import { useComics, useMe } from "../me";
import { size } from "../time";
import type { BesideFile, BesideFiles } from "../types";
import { ImportPanels } from "./panels";

const DAY = new Intl.DateTimeFormat(locale(), { dateStyle: "medium" });
const KINDS = { comic: t("What you read here"), book: t("The book in another format"), unknown: t("Not a kind the app knows"), other: "" };
/** What else goes with it. */
const LOST: Record<string, string> = {
  "cover.jpg": t("The found cover is then the comic’s first page."),
  "metadata.opf": t("The comic keeps its details, as corrections of yours. Only a star rating in this file goes with it."),
};

/** A small one of a picture. One that cannot be read leaves its place empty. */
function Small({ from }: { from: string }) {
  const [bad, setBad] = useState(false);
  return <i>{!bad && <img src={from} alt="" loading="lazy" onError={() => setBad(true)} />}</i>;
}

/** `onDeleted`: what is found about the comic can be different then. */
export function FilesTab({ id, panels, onDeleted }: { id: string; /** It can have panels. */ panels: boolean; onDeleted: () => void }) {
  const [found, setFound] = useState<BesideFiles | null>(null), [error, setError] = useState(""), heading = useRef<HTMLHeadingElement>(null);
  const { me } = useMe(), { data: comics } = useComics(), here = `comics/${encodeURIComponent(id)}/files`;
  const load = () => api<BesideFiles>(here).then((f) => { setFound(f); setError(""); }, (e: Error) => setError(e.message));
  useEffect(() => { void load(); }, [id]);
  const remove = async (f: BesideFile) => {
    try {
      await api(`${here}/${encodeURIComponent(f.name)}?size=${f.size}&modified=${f.modified}`, { method: "DELETE" });
    } catch (e) {
      await load();     // it can have changed, or be gone
      throw e;
    }
    onDeleted();
    await load();
    heading.current?.focus();       // the button is gone
  };
  const state = comics?.find((c) => c.id === id)?.state;
  const pictures = !!found?.files.some((f) => f.picture);     // then all names line up
  return (
    <div>
      <div class="detail files" role="group" aria-label={t("Files")}>
        <h2 ref={heading} tabIndex={-1}>{t("Files")}</h2>
        {error && <p class="problem" role="alert">{error}</p>}
        {found && !error && (
          <>
            <p>{found.folder ? <Say text="In the folder <b>{{folder}}</b>." values={{ folder: found.folder }} b={(inside: string) => <b>{inside}</b>} /> : t("In the library’s own folder.")}{found.shared && " "}{found.shared && t("Other comics are there too, so only files with this comic’s name are listed.")}</p>
            <ul>
              {found.files.map((f) => (
                <li key={f.name}>
                  {pictures && (f.picture ? <Small key={f.modified} from={`/api/${here}/${encodeURIComponent(f.name)}/picture?${f.size}-${f.modified}`} /> : <i />)}
                  <span><b>{f.name}</b><small>{[KINDS[f.kind], size(f.size), DAY.format(f.modified)].filter(Boolean).join(", ")}</small></span>
                  {me.admin && f.kind === "other" && !found.problem && (
                    <Asking button={t("Delete")} what={t("Delete {{name}}", { name: f.name })} sure={t("Delete the file")} onYes={() => remove(f)}>
                      {t("This deletes {{name}} from the folder.", { name: f.name })} {LOST[f.name.toLowerCase()]} {t("It cannot be undone.")}
                    </Asking>
                  )}
                </li>
              ))}
            </ul>
            {!found.files.length && <p>{t("There are no files here now.")}</p>}
            {me.admin && <p><small>{found.problem ? `${heard(found.problem)}.` : t("The comic, and other files that could be books, can’t be deleted here.")}</small></p>}
          </>
        )}
      </div>
      {me.admin && panels && (
        <div class="detail files" role="group" aria-label={t("Panels")}>
          <h2>{t("Panels")}</h2>
          <p>{t("Take the panels and corrections of this comic to another PanelGlide, or use those that another one exported.")}</p>
          {state === "done" && <div class="actions"><a class="button" href={`/api/comics/${encodeURIComponent(id)}/panels/file`} download>{t("Export panels")}</a></div>}
          <ImportPanels comic={id} onDone={onDeleted} />
        </div>
      )}
    </div>
  );
}
