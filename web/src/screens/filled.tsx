/** One collection that fills itself by rules. */
import { t } from "../i18n";
import { useEffect, useMemo } from "preact/hooks";
import { api } from "../api";
import { Asking, Notice, Unready } from "../cards";
import { filled, viewOf } from "../finding";
import { called } from "../library";
import { keepOrder } from "../lists";
import { useItsLibrary } from "../its";
import { useComics, useMe } from "../me";
import { listed } from "../opened";
import { readable } from "../picking";
import { replace, to, useScroll } from "../route";
import type { SavedFilter } from "../types";
import { Covering } from "./covering";
import { Chosen, Listing, useTags } from "./narrowing";

export function Filled({ one }: { one: SavedFilter }) {
  const { me, library } = useMe(), here = useItsLibrary(one.library), { data, error, reload } = useComics(), tags = useTags(), ready = here && !!data;
  const rules = JSON.stringify(one.view), view = useMemo(() => viewOf(one.view), [rules]);
  const { comics, usable } = useMemo(() => filled(ready ? data : [], one.view, me.admin), [ready, data, rules, me.admin]);
  const waiting = comics.filter(readable), next = waiting.find((c) => !c.finished);
  // What is read next is what follows here, also when a title that was finished is not in it any more
  useEffect(() => { if (ready) keepOrder(one.id, one.name, comics.map((c) => c.id), next ? comics.indexOf(next) : 0); }, [ready, one.id, one.name, comics]);
  useScroll(ready);
  if (!ready) return <Unready title={t("The collection did not load")} error={error} />;
  listed(comics.map((c) => c.id));      // for the edit window
  const change = <a class="button" href={to("collections", one.id, "rules")}>{t("Change rules")}</a>;
  return (
    <Covering comics={comics} reload={reload}>
      <div class="bar">
        <h1>{one.name}, {called(comics)}</h1>
        {next && <a class="button main" href={to("read", next.id)} title={next.title}>{next.place || waiting.some((c) => c.finished) ? t("Continue") : t("Start reading")}</a>}
        {change}
        <Asking button={t("Delete")} sure={t("Delete collection")} onYes={async () => { await api(`filters/${one.id}`, { method: "DELETE" }); replace("#/collections"); }}>{t("This deletes the collection, not its comics.")}</Asking>
      </div>
      {!!view.filters.length && <div class="narrowed"><Chosen filters={view.filters} tags={tags} /></div>}
      {!usable ? <Notice title={t("One of its rules cannot be used")}><p>{t("So that it does not show too much, it shows nothing. Change its rules, or ask the admin.")}</p>{change}</Notice>
        : !comics.length ? <Notice title={t("Nothing fits the rules of this collection yet")}>{change}</Notice>
          : <Listing comics={comics} all={data} view={view} of={`${library} ${rules}`} />}
    </Covering>
  );
}
