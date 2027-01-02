/** Making a collection that fills itself, or changing its rules. */
import { t } from "../i18n";
import { useMemo, useRef, useState } from "preact/hooks";
import { api, useLoad } from "../api";
import { Notice, Unready } from "../cards";
import { filled, sent, type Shown, viewOf } from "../finding";
import { called } from "../library";
import { useItsLibrary } from "../its";
import { useComics, useMe } from "../me";
import { goTo, replace, to, useScroll } from "../route";
import type { SavedFilter } from "../types";
import { Chosen, Listing, Narrowing, useTags } from "./narrowing";

const NOTHING: Shown = { filters: [], sort: "title", descending: false, group: false };

/** Makes one, or changes the one with this id. */
export function Rules({ id }: { id?: string }) {
  const { data, error, fresh } = useLoad<SavedFilter[]>(id ? "filters" : ""), one = data?.find((f) => f.id === id), here = useItsLibrary(one?.library);
  if (!id) return <Ruling />;
  if (!one && data && (fresh || error)) return <Notice title={t("There is no such collection")}><a class="button" href="#/collections">{t("All collections")}</a></Notice>;
  if (!one || !fresh || !here) return <Unready title={t("The collection did not load")} error={error} />;
  return <Ruling one={one} />;
}

function Ruling({ one }: { one?: SavedFilter }) {
  const { me, library } = useMe(), { data, error } = useComics(), tags = useTags();
  const [view, setView] = useState<Shown>(() => {
    if (!one) return NOTHING;
    const kept = viewOf(one.view);
    return me.admin ? kept : { ...kept, filters: kept.filters.filter((f) => f.kind !== "tag") };
  });
  const [problem, setProblem] = useState(""), busy = useRef(false), name = useRef<HTMLInputElement>(null), home = useRef<HTMLInputElement>(null);
  const { comics } = useMemo(() => filled(data ?? [], sent(view), me.admin), [data, view, me.admin]);
  useScroll(!!data);
  const save = async () => {
    if (busy.current) return;
    busy.current = true;
    const body = { name: name.current!.value, home: home.current!.checked, view: sent(view) };
    try {
      if (one) {
        await api(`filters/${one.id}`, { method: "PUT", body });
        return goTo(to("collections", one.id));
      }
      const { id } = await api<{ id: string }>("filters", { method: "POST", body: { ...body, library } });
      replace(to("collections", id));
    } catch (e) {
      setProblem((e as Error).message);
    } finally {
      busy.current = false;
    }
  };
  return (
    <>
      <div class="bar of-rules">
        <h1>{one ? t("Rules of {{name}}", { name: one.name }) : t("New collection that fills itself")}</h1>
        <form class="naming keeping" aria-label={t("Collection")} onSubmit={(e) => { e.preventDefault(); void save(); }}>
          <input ref={name} class="field" aria-label={t("Name")} placeholder={t("Name")} defaultValue={one?.name ?? ""} maxLength={100} required />
          <label><input ref={home} type="checkbox" defaultChecked={one?.home} />{" "}{t("Show on Home")}</label>
          <button class="button main" disabled={!view.filters.length}>{one ? t("Save") : t("Create")}</button>
          <a class="button" href={one ? to("collections", one.id) : "#/collections"}>{t("Cancel")}</a>
        </form>
        <Narrowing comics={data ?? []} tags={tags} admin={me.admin} view={view} onChange={({ seed: _, ...next }) => setView({ ...view, ...next })} />
      </div>
      {problem && <p class="problem" role="alert">{problem}</p>}
      {!data ? <Unready title={t("The library did not load")} error={error} /> : view.filters.length ? (
        <>
          <div class="narrowed"><Chosen filters={view.filters} tags={tags} onFilters={(filters) => setView({ ...view, filters })} /><p role="status">{called(comics)}</p></div>
          {/* Only to look at: opening one would lose what is chosen here */}
          <div inert><Listing comics={comics} all={data} view={view} of={`${library} ${JSON.stringify(view)}`} /></div>
        </>
      ) : <Notice title={t("What should be in it?")}><p>{t("Choose it in Show, such as a genre or a publisher. Titles that come later and fit are added by themselves.")}</p></Notice>}
    </>
  );
}
