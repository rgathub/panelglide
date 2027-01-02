import { t } from "../i18n";
import { useMemo, useState } from "preact/hooks";
import { useLoad } from "../api";
import { Card, Notice, Stack, Unready } from "../cards";
import { arrangeAuthors, AUTHOR_SORTS, type AuthorSort, called, compare, groupSeries, letterOf, own, sortComics, sortName } from "../library";
import { useComics, useElsewhere, useMe } from "../me";
import { useMore } from "../more";
import { to, useScroll } from "../route";
import { listed } from "../opened";
import type { Comic } from "../types";
import { About, photoOf } from "./author";
import { Covering } from "./covering";

/** Until the page is closed. */
let view: { sort: AuthorSort; descending: boolean; letter: string } = { sort: "name", descending: false, letter: "" };

export function Authors() {
  const { data, error, reload } = useComics(), { library } = useMe(), { data: photos } = useLoad<Record<string, string>>("authors"), [{ sort, descending, letter }, redraw] = useState(view);
  const change = (next: Partial<typeof view>) => { view = { ...view, ...next }; redraw(view); };
  const authors = useMemo(() => {
    const found = new Map<string, Comic[]>();
    for (const c of sortComics(data ?? [], "title", false)) for (const a of c.authors) {
      const theirs = found.get(a);
      if (theirs) theirs.push(c);
      else found.set(a, [c]);
    }
    return [...found];
  }, [data]);
  const letters = useMemo(() => [...new Set(authors.map(([name, comics]) => letterOf(sort === "surname" ? sortName(comics.find((c) => own(c.sorts, name)), name) : name)))].sort((a, b) => Number(a === t("Others")) - Number(b === t("Others")) || compare(a, b)), [authors, sort]);
  const only = letters.includes(letter) ? letter : "";       // another library may have none
  const shown = useMemo(() => arrangeAuthors(authors, sort, descending, only), [authors, sort, descending, only]);
  const { some: near, end } = useMore(shown, `${library} ${sort} ${descending} ${only}`);
  useScroll(!!data);
  if (!data) return <Unready title={t("The authors did not load")} error={error} />;
  if (!authors.length) return <Notice title={t("No authors yet")}><p>{t("Authors come from Calibre's details or the folder names.")}</p></Notice>;
  listed([]);      // the edit window has nothing to step through here
  return (
    <Covering comics={shown.flatMap(([, comics]) => comics)} reload={reload}>
      <div class="bar">
        <h1>{only ? t("{{shown}} of {{count}} authors", { shown: shown.length, count: authors.length }) : t("{{count}} authors", { count: authors.length })}</h1>
        {letters.length > 1 && (
          <select aria-label={t("Letter")} value={only} onChange={(e) => change({ letter: e.currentTarget.value })}>
            <option value="">{t("All letters")}</option>
            {letters.map((l) => <option key={l} value={l}>{l}</option>)}
          </select>
        )}
        <select aria-label={t("Sort by")} value={sort} onChange={(e) => {
          const by = e.currentTarget.value as AuthorSort;
          change({ sort: by, descending: by !== "name" && by !== "surname" });
        }}>
          {Object.entries(AUTHOR_SORTS).map(([k, name]) => <option key={k} value={k}>{name}</option>)}
        </select>
        <button type="button" class="button icon" aria-label={descending ? t("Sorted high to low") : t("Sorted low to high")}
          title={t("Reverse the order")} onClick={() => change({ descending: !descending })}>{descending ? "↓" : "↑"}</button>
      </div>
      <div class="grid wide">
        {near.map(([name, comics]) => <Stack key={name} name={name} href={to("authors", name)} comics={comics} note={called(comics)} photo={photos?.[name] && photoOf(name, photos[name])} />)}
      </div>
      {end}
    </Covering>
  );
}

export function OneAuthor({ name }: { name: string }) {
  const list = useComics(), { data, error, reload } = list;
  const looking = useElsewhere(list, (c) => c.authors.includes(name));
  useScroll(!!data && !looking);
  if (looking) return <Unready title="" error="" />;
  if (!data) return <Unready title={t("The author did not load")} error={error} />;
  const comics = sortComics(data.filter((c) => c.authors.includes(name)), "title", false);
  if (!comics.length) return <Notice title={t("There is no such author")}><a class="button" href="#/authors">{t("All authors")}</a></Notice>;
  const series = groupSeries(comics.filter((c) => c.series_key)), single = comics.filter((c) => !c.series_key);
  const whole = new Map(groupSeries(data).map((g) => [g.key, g.comics]));       // others can have written some of it
  const shown = [...series.flatMap((g) => g.comics), ...single];
  listed(shown.map((c) => c.id));      // for the edit window
  return (
    <Covering comics={shown} reload={reload}>
      <About name={name} count={called(comics)} />
      {!!series.length && (
        <section aria-label={t("Series", { count: 2 })}>
          <h2 class="part">{t("Series", { count: 2 })}</h2>
          <div class="grid wide">{series.map((g) => <Stack key={g.key} name={g.name} href={to("series", g.key)} comics={g.comics} volumes={whole.get(g.key)} />)}</div>
        </section>
      )}
      {!!single.length && (
        <section aria-label={t("Titles")}>
          {!!series.length && <h2 class="part">{single.some((c) => c.kind === "book") ? t("Others") : t("Other comics")}</h2>}
          <div class="grid">{single.map((c) => <Card key={c.id} comic={c} text />)}</div>
        </section>
      )}
    </Covering>
  );
}
