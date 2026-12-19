import { useMemo, useState } from "preact/hooks";
import { useLoad } from "../api";
import { Card, Fan, Notice } from "../cards";
import { compare, filterComics, type Filter, groupSeries, search, SHOWS, type Sort, sortComics, SORTS } from "../library";
import { to, useScroll } from "../route";
import { remember, settings } from "../settings";
import type { Comic } from "../types";

const unique = (values: string[]) => [...new Set(values.filter(Boolean))].sort(compare);
const sentence = (text: string) => text[0]!.toUpperCase() + text.slice(1);

/** `kind` and `value` come from the address: a search, or the comics of one author or genre. */
export function Library({ kind, value }: { kind: string; value: string }) {
  const { data, error } = useLoad<Comic[]>("comics");
  const [{ sort, descending, group, filter: kept }, redraw] = useState(settings);
  const filter = useMemo(() => !kind ? kept : kind === "author" || kind === "genre" || kind === "publisher" ? { kind, value } as Filter : null, [kind, value, kept]);
  const change = (next: Partial<typeof settings>) => { remember(next); redraw(settings); };
  useScroll(!!data);

  const shown = useMemo(() => {
    const all = data ?? [];
    return sortComics(filterComics(kind === "search" ? search(all, value).comics : all, filter), sort, descending);
  }, [data, kind, value, filter, sort, descending]);
  const options = useMemo(() => {
    const all = data ?? [];
    return {
      genre: unique(all.flatMap((c) => c.tags)), publisher: unique(all.map((c) => c.publisher)),
      author: unique(all.flatMap((c) => c.authors)),
    };
  }, [data]);
  if (!data) return error ? <Notice title="The library did not load"><p>{error}</p></Notice> : null;
  if (!data.length) return <Notice title="No comics yet"><a class="button" href="#/settings">Open settings</a></Notice>;

  const pickFilter = (text: string) => {
    const at = text.indexOf(":");
    change({ filter: text ? ({ kind: text.slice(0, at), value: text.slice(at + 1) } as Filter) : null });
    if (kind) location.hash = "#/library";
  };
  const heading = kind === "search" ? `${shown.length} for “${value}”`
    : filter ? `${shown.length} of ${data.length} comics` : `${data.length} comics`;
  return (
    <>
      <div class="bar">
        <h1>{heading}</h1>
        {kind === "search" && <a class="button" href="#/library">Clear search</a>}
        <button type="button" class="button" aria-pressed={group} onClick={() => change({ group: !group })}>Group series</button>
        <select aria-label="Show" value={filter ? `${filter.kind}:${filter.value}` : ""} onChange={(e) => pickFilter(e.currentTarget.value)}>
          <option value="">All comics</option>
          <optgroup label="Show">{SHOWS.map((s) => <option key={s} value={`show:${s}`}>{sentence(s)}</option>)}</optgroup>
          <optgroup label="Reads">
            <option value="direction:ltr">Left to right</option>
            <option value="direction:rtl">Right to left</option>
          </optgroup>
          {(["genre", "publisher", "author"] as const).map((k) => !!options[k].length && (
            <optgroup key={k} label={sentence(k)}>{options[k].map((v) => <option key={v} value={`${k}:${v}`}>{v}</option>)}</optgroup>
          ))}
        </select>
        <select aria-label="Sort by" value={sort} onChange={(e) => {
          const by = e.currentTarget.value as Sort;
          change({ sort: by, descending: by !== "title" && by !== "author" });
        }}>
          {Object.entries(SORTS).map(([k, name]) => <option key={k} value={k}>{name}</option>)}
        </select>
        <button type="button" class="button icon" aria-label={descending ? "Sorted high to low" : "Sorted low to high"}
          title="Reverse the order" onClick={() => change({ descending: !descending })}>{descending ? "↓" : "↑"}</button>
      </div>
      {!shown.length ? <Notice title="Nothing matches"><button class="button" onClick={() => pickFilter("")}>Show all comics</button></Notice> : (
        <div class={group ? "grid grouped" : "grid"}>
          {group ? groupSeries(shown).map((g) => g.key
            ? <Fan key={g.key} name={g.name} href={to("series", g.key)} comics={g.comics} />
            : <Card key={g.comics[0]!.id} comic={g.comics[0]!} text />)
            : shown.map((c) => <Card key={c.id} comic={c} text />)}
        </div>
      )}
    </>
  );
}
