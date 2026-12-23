import { useMemo, useState } from "preact/hooks";
import { listed } from "../opened";
import { api, useLoad } from "../api";
import { Asking, Card, Empty, Fan, focusTitle, Notice, Unready } from "../cards";
import { AGES, ageName } from "../ages";
import { byName, called, compare, decade, filterComics, type Filter, type Group, groupSeries, groupsOf, type Lack, LACKS, kindsOf, many, search, SHOWS, type Sort, sortComics, SORTS, withFilter } from "../library";
import { useComics, useMe } from "../me";
import { useMore } from "../more";
import { to, useScroll } from "../route";
import { Holder, SelectButton } from "../picking";
import { COVER_SIZES, remember, settings, sizeCovers } from "../settings";
import type { Comic, Tag } from "../types";
import { Covering } from "./covering";
import { Naming } from "./naming";

const unique = (values: string[], order = compare) => [...new Set(values.filter(Boolean))].sort(order);
const NAMES = ["genre", "publisher", "author"] as const, FEW = 60;       // more are not in the menu, but found by typing
const STARS = { 5: "5 stars", 4: "4 stars and up", 3: "3 stars and up", "": "Not rated" };
const sentence = (text: string) => text[0]!.toUpperCase() + text.slice(1);

/** For the admin, who has tags. */
function useTags() {
  const { me } = useMe();
  const { data } = useLoad<Tag[]>(me.admin ? "tags" : "");
  return me.admin ? data ?? [] : [];
}

const same = (a: Filter, b: Filter) => a.kind === b.kind && a.value === b.value;
const nameOf = ({ kind, value }: Filter, tags: Tag[]) => {
  switch (kind) {
    case "show": return sentence(value);
    case "kind": return value === "book" ? "Books" : "Comics";
    case "direction": return value === "ltr" ? "Left to right" : "Right to left";
    case "age": return value ? ageName(Number(value)) : "No rating";
    case "stars": return STARS[value];
    case "tag": return value ? tags.find((t) => t.id === value)?.name ?? "Tag" : "No tag";
    case "lacks": return LACKS[value];
    case "decade": return `${value}s`;
  }
  return value;
};
/** From an address, if it is one. */
const asked = (kind: string, value: string) =>
  (["author", "genre", "publisher", "tag"].includes(kind) || (kind === "show" && (SHOWS as readonly string[]).includes(value)) ? { kind, value } as Filter : null);

/** `kind` and `value` come from the address: a search, or the comics of one author or genre. */
export function Library({ kind, value }: { kind: string; value: string }) {
  const { data, error, reload } = useComics(), { me, library } = useMe(), tags = useTags();
  const [{ sort, descending, group, seed, covers, filters: kept }, redraw] = useState(settings);
  const filters = useMemo(() => {
    const one = asked(kind, value), wanted = !kind ? kept : one ? [one] : [];
    return me.admin ? wanted : wanted.filter((f) => f.kind !== "tag");
  }, [kind, value, kept, me.admin]);
  const change = (next: Partial<typeof settings>) => { remember(next); redraw(settings); };
  useScroll(!!data);

  const shown = useMemo(() => {
    const all = data ?? [];
    const found = filterComics(kind === "search" ? search(all, value).comics : all, filters);
    return sortComics(found, sort, descending, seed);
  }, [data, kind, value, filters, sort, descending, seed]);
  const mixed = useMemo(() => !!data?.some((c) => c.kind === "book") && data.some((c) => c.kind === "comic"), [data]);
  const options = useMemo(() => {
    const all = data ?? [];
    return {
      genre: unique(all.flatMap((c) => c.genres), byName), publisher: unique(all.map((c) => c.publisher), byName),
      author: unique(all.flatMap((c) => c.authors), byName), decade: unique(all.map((c) => (c.year === null ? "" : decade(c.year)))).reverse(),
      lacks: (Object.keys(LACKS) as Lack[]).filter((l) => all.some((c) => c.lacks.includes(l))),
    };
  }, [data]);
  const [naming, setNaming] = useState<(typeof NAMES)[number] | null>(null), long = NAMES.filter((k) => options[k].length > FEW);
  const whole = useMemo(() => (group ? new Map(groupSeries(data ?? []).map((g) => [g.key, g.comics])) : null), [data, group]);       // also what is filtered out
  const groups = useMemo(() => (group ? groupsOf(shown, sort, descending) : null), [group, shown, sort, descending]);
  const inOrder = useMemo(() => (groups ? groups.flatMap((g) => g.comics) : shown), [groups, shown]);
  const { some, end } = useMore<Comic | Group>(groups ?? shown, `${library} ${group} ${sort} ${descending} ${seed} ${JSON.stringify(filters)}`);
  if (!data) return <Unready title="The library did not load" error={error} />;
  if (!data.length) return <Empty />;
  const setFilters = (next: Filter[]) => {
    change({ filters: next });
    if (kind) location.hash = "#/library";
  };
  const pickFilter = (text: string) => {
    if (text.startsWith("find:")) return setNaming(text.slice(5) as typeof naming);
    setNaming(null);
    const at = text.indexOf(":");
    setFilters(text ? withFilter(filters, { kind: text.slice(0, at), value: text.slice(at + 1) } as Filter) : []);
  };
  const starred = sort === "rating" || filters.some((f) => f.kind === "stars");
  const missing = me.admin && filters.some((f) => f.kind === "show" && f.value === "missing") ? shown : [];
  const series = groups?.filter((g) => g.key).length ?? 0;
  const heading = `${kind === "search" ? `${shown.length.toLocaleString()} for “${value}”`
    : filters.length ? `${shown.length.toLocaleString()} of ${called(data)}` : called(data)}${series ? `, ${many(series, "series", "series")}` : ""}`;
  listed(inOrder.map((c) => c.id));      // for the edit window
  return (
    <Covering comics={inOrder} reload={reload}>
      <div class="bar of-library">
        <h1>{heading}</h1>
        {kind === "search" && <a class="button" href="#/library">Clear search</a>}
        {(me.upload || me.admin) && <a class="button by-title" href="#/upload">Upload</a>}
        <SelectButton />
        <button type="button" class="button" aria-label="Group series" aria-pressed={group} onClick={() => change({ group: !group })}>Group<span class="roomy">&nbsp;series</span></button>
        <select aria-label="Show" value="" onChange={(e) => { const picked = e.currentTarget.value; e.currentTarget.value = ""; pickFilter(picked); }}>
          <option value="">{filters.length ? "Add a filter" : `All ${kindsOf(data).toLowerCase()}`}</option>
          {(mixed || filters.some((f) => f.kind === "kind")) && <optgroup label="Kind"><option value="kind:comic">Comics</option><option value="kind:book">Books</option></optgroup>}
          <optgroup label="Show">{SHOWS.map((s) => <option key={s} value={`show:${s}`}>{sentence(s)}</option>)}</optgroup>
          <optgroup label="Reads">
            <option value="direction:ltr">Left to right</option>
            <option value="direction:rtl">Right to left</option>
          </optgroup>
          <optgroup label="Rating">{(["5", "4", "3", ""] as const).map((n) => <option key={n} value={`stars:${n}`}>{STARS[n]}</option>)}</optgroup>
          <optgroup label="Age rating">
            {AGES.map(([age, name]) => <option key={age} value={`age:${age}`}>{name}</option>)}
            <option value="age:">No rating</option>
          </optgroup>
          {!!options.lacks.length && <optgroup label="Missing details">{options.lacks.map((l) => <option key={l} value={`lacks:${l}`}>{LACKS[l]}</option>)}</optgroup>}
          {!!options.decade.length && <optgroup label="Decade">{options.decade.map((d) => <option key={d} value={`decade:${d}`}>{d}s</option>)}</optgroup>}
          {me.admin && (
            <optgroup label="Tag">
              {tags.map((t) => <option key={t.id} value={`tag:${t.id}`}>{t.name}</option>)}
              <option value="tag:">No tag</option>
            </optgroup>
          )}
          {!!long.length && <optgroup label="By name">{long.map((k) => <option key={k} value={`find:${k}`}>{sentence(k)}…</option>)}</optgroup>}
          {NAMES.filter((k) => options[k].length && !long.includes(k)).map((k) => (
            <optgroup key={k} label={sentence(k)}>{options[k].map((v) => <option key={v} value={`${k}:${v}`}>{v}</option>)}</optgroup>
          ))}
        </select>
        <select aria-label="Sort by" value={sort} onChange={(e) => {
          const by = e.currentTarget.value as Sort;
          change({ sort: by, descending: by !== "title" && by !== "author", ...(by === "random" && { seed: Date.now() % 2 ** 31 }) });
        }}>
          {Object.entries(SORTS).map(([k, name]) => <option key={k} value={k}>{name}</option>)}
        </select>
        {sort === "random" ? <button type="button" class="button" onClick={() => change({ seed: Date.now() % 2 ** 31 })}>Shuffle</button> : <button type="button" class="button icon" aria-label={descending ? "Sorted high to low" : "Sorted low to high"}
          title="Reverse the order" onClick={() => change({ descending: !descending })}>{descending ? "↓" : "↑"}</button>}
        <span class="sizes" role="group" aria-label="Cover size">
          {([["Smaller covers", "−", -1], ["Larger covers", "+", 1]] as const).map(([name, sign, by]) => (
            <button key={sign} type="button" class="button icon" aria-label={name} title={name} disabled={!COVER_SIZES[covers + by]}
              onClick={() => { change({ covers: covers + by }); sizeCovers(); }}>{sign}</button>
          ))}
        </span>
        {naming && <Naming key={naming} kind={naming} names={options[naming]} onPick={(name) => pickFilter(`${naming}:${name}`)} onClose={() => setNaming(null)} />}
        {!!missing.length && (
          <Asking button="Clear missing comics" sure={`Clear ${missing.length}`} onYes={async () => {
            const { cleared } = await api<{ cleared: number }>("comics/clear", { method: "POST", body: { comics: missing.map((c) => c.id) } });
            await reload();
            if (cleared < missing.length) throw new Error(`${missing.length - cleared} are not cleared, as their files are back. To show them, look for new comics in Settings, Panel finder.`);
          }}>{missing.length === 1 ? "This title leaves" : `These ${called(missing)} leave`} the library {me.libraries.find((l) => l.id === library)?.name}. What was read stays, and comes back with the same file.</Asking>
        )}
      </div>
      {!!filters.length && (
        <ul class="filters" aria-label="Filters">
          {filters.map((f) => {
            const name = nameOf(f, tags);
            return <li key={f.kind}>{name}<button type="button" aria-label={`Remove filter ${name}`} onClick={() => { setFilters(filters.filter((other) => !same(other, f))); focusTitle(); }}>×</button></li>;
          })}
          {filters.length > 1 && <li class="all"><button type="button" onClick={() => { setFilters([]); focusTitle(); }}>Clear all</button></li>}
        </ul>
      )}
      {!shown.length ? <Notice title="Nothing matches"><button class="button" onClick={() => pickFilter("")}>Show all</button></Notice> : (
        <div class={group ? "grid grouped" : "grid"}>
          {some.map((one) => ("comics" in one ? one : { key: "", name: one.title, comics: [one] })).map(({ key, name, comics }) => {
            if (!key) return <Card key={comics[0]!.id} comic={comics[0]!} text stars={starred} />;
            return (
              <Holder key={key} ids={comics.map((c) => c.id)} name={name}>
                <Fan name={name} href={to("series", key)} comics={comics} volumes={whole!.get(key)} />
              </Holder>
            );
          })}
        </div>
      )}
      {end}
    </Covering>
  );
}
