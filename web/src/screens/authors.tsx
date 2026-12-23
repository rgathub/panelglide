import { useMemo } from "preact/hooks";
import { Card, Fan, Notice } from "../cards";
import { called, compare, groupSeries, sortComics } from "../library";
import { useComics, useElsewhere, useMe } from "../me";
import { useMore } from "../more";
import { to, useScroll } from "../route";
import { listed } from "../opened";
import type { Comic } from "../types";
import { Covering } from "./covering";

const some = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

export function Authors() {
  const { data, error } = useComics();
  const names = useMemo(() => {
    const found = new Map<string, Comic[]>();
    for (const c of sortComics(data ?? [], "title", false)) for (const a of c.authors) {
      const theirs = found.get(a);
      if (theirs) theirs.push(c);
      else found.set(a, [c]);
    }
    return [...found].sort(([a], [b]) => compare(a, b));
  }, [data]);
  const { some: near, end } = useMore(names, useMe().library);
  useScroll(!!data);
  if (!data) return error ? <Notice title="The authors did not load"><p>{error}</p></Notice> : null;
  if (!names.length) return <Notice title="No authors yet"><p>Authors come from Calibre's details or the folder names.</p></Notice>;
  return (
    <>
      <div class="bar"><h1>{some(names.length, "author", "authors")}</h1></div>
      <div class="grid wide">
        {near.map(([name, comics]) => <Fan key={name} name={name} href={to("authors", name)} comics={comics} note={called(comics)} />)}
      </div>
      {end}
    </>
  );
}

export function OneAuthor({ name }: { name: string }) {
  const list = useComics(), { data, error, reload } = list;
  const looking = useElsewhere(list, (c) => c.authors.includes(name));
  useScroll(!!data && !looking);
  if (looking) return null;
  if (!data) return error ? <Notice title="The author did not load"><p>{error}</p></Notice> : null;
  const comics = sortComics(data.filter((c) => c.authors.includes(name)), "title", false);
  if (!comics.length) return <Notice title="There is no such author"><a class="button" href="#/authors">All authors</a></Notice>;
  const series = groupSeries(comics.filter((c) => c.series_key)), single = comics.filter((c) => !c.series_key);
  const whole = new Map(groupSeries(data).map((g) => [g.key, g.comics]));       // others can have written some of it
  listed(single.map((c) => c.id));      // for the edit window
  return (
    <Covering comics={single} reload={reload}>
      <div class="bar"><h1>{name}, {called(comics)}</h1></div>
      {!!series.length && (
        <section aria-label="Series">
          <h2 class="part">Series</h2>
          <div class="grid wide">{series.map((g) => <Fan key={g.key} name={g.name} href={to("series", g.key)} comics={g.comics} volumes={whole.get(g.key)} />)}</div>
        </section>
      )}
      {!!single.length && (
        <section aria-label="Comics">
          {!!series.length && <h2 class="part">{single.some((c) => c.kind === "book") ? "Others" : "Other comics"}</h2>}
          <div class="grid">{single.map((c) => <Card key={c.id} comic={c} text />)}</div>
        </section>
      )}
    </Covering>
  );
}
