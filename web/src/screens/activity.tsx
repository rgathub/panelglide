/** Settings, Activity: who changed what in the library, for admins. */
import { useState } from "preact/hooks";
import { useLoad } from "../api";
import { Choose } from "../cards";
import { locale, t } from "../i18n";
import { useScroll } from "../route";
import type { Activity, Entry } from "../types";

const WHEN = new Intl.DateTimeFormat(locale(), { dateStyle: "medium", timeStyle: "short" });
const DONE: Record<string, string> = {
  "sign-in": t("Signed in"), "sign-in-failed": t("Wrong password"), "own-password": t("Changed their own password"), "key-add": t("Made a key"), "key-delete": t("Deleted a key"),
  "user-add": t("Added a user"), "user-change": t("Changed a user"), "user-delete": t("Deleted a user"), access: t("Changed who can see what"),
  trash: t("Moved to the trash"), "trash-back": t("Put back from the trash"), "trash-empty": t("Deleted for good"), clear: t("Removed missing titles from the list"), "file-delete": t("Deleted a file"),
  upload: t("Uploaded"), details: t("Changed the details"), cover: t("Changed the cover"), contents: t("Changed the chapters"), direction: t("Changed the reading direction"),
  panels: t("Fixed the panels of a page"), "find-panels": t("Had the panels found again"), "find-columns": t("Had the columns found"), "panels-import": t("Imported panels"), names: t("Changed a name in all titles"), author: t("Changed an author"),
  "library-add": t("Added a library"), "library-change": t("Changed a library"), "library-delete": t("Removed a library"), settings: t("Changed a setting"),
};
type About = "" | "titles" | "people" | "setup";

const what = ({ about, count }: Entry) => (about && count > 1 ? t("{{title}} and {{count}} more", { title: about, count: count - 1 }) : about ?? (count > 1 ? t("{{count}} titles", { count }) : ""));
const who = ({ who: name, key }: Entry) => (name && key ? t("{{name}}, with the key {{key}}", { name, key }) : name);

/** Some of it, and what was before that once it is asked for. */
function Part({ about, before }: { about: About; before?: number }) {
  const { data, error, reload } = useLoad<Activity>(`activity?about=${about}${before ? `&before=${before}` : ""}`), [older, setOlder] = useState(false);
  useScroll(!before && !!data);
  if (error && !data) return <p class="problem" role="alert">{error} <button type="button" class="button" onClick={reload}>{t("Try again")}</button></p>;
  if (!data) return null;
  if (!before && !data.entries.length) return <p>{t("Nothing yet.")}</p>;
  return (
    <>
      <ul class="rows" aria-label={before ? t("Older activity") : t("Activity")}>
        {data.entries.map((e) => (
          <li key={e.id}>
            <span>
              <b>{DONE[e.action] ?? e.action}</b>{what(e) && <> <bdi>{what(e)}</bdi></>}
              <small>{[who(e), WHEN.format(e.at * 1000), e.place && t("from {{address}}", { address: e.place })].filter(Boolean).join(", ")}</small>
            </span>
          </li>
        ))}
      </ul>
      {data.next && (older ? <Part about={about} before={data.next} /> : <button type="button" class="button" onClick={() => setOlder(true)}>{t("Show older activity")}</button>)}
    </>
  );
}

export function ActivityPage() {
  const [about, setAbout] = useState<About>("");
  return (
    <section class="settings">
      <h1>{t("Activity")}</h1>
      <p>{t("Who changed what, for the last 90 days. What people read is not in it.")}</p>
      <Choose label={t("Show")} value={about} onChange={setAbout} choices={{ "": t("All"), titles: t("Titles"), people: t("Users"), setup: t("Settings") }} />
      <Part key={about} about={about} />
    </section>
  );
}
