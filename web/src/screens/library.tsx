import { t } from "../i18n";
import { useMemo, useState } from "preact/hooks";
import { listed } from "../opened";
import { api, useLoad } from "../api";
import { Asking, Card, Empty, Fan, focusTitle, Notice, Unready } from "../cards";
import { AGES, ageName } from "../ages";
import { byName, called, compare, decade, filterComics, type Filter, type Group, groupSeries, groupsOf, type Lack, LACKS, READ, search, SHOWS, type Sort, sortComics, SORTS, withFilter } from "../library";
import { columnsOf, ownFilter, ownName, said } from "../finding";
import { named } from "../languages";
import { useComics, useMe } from "../me";
import { useMore } from "../more";
import { to, useScroll } from "../route";
import { Holder, SelectButton } from "../picking";
import { COVER_SIZES, remember, settings, sizeCovers } from "../settings";
import type { Comic, SavedFilter, Tag } from "../types";
import { Covering, MenuWindow } from "./covering";
import { Naming } from "./naming";
import { closeFilter, openFilter, OpenSaved, Saving, Years } from "./saving";

const unique = (values: string[], order = compare) => [...new Set(values.filter(Boolean))].sort(order);
const NAMES = ["genre", "publisher", "author", "character", "team", "arc"] as const, FEW = 60;       // more are not in the menu, but found by typing
const STARS = { 5: t("5 stars"), 4: t("4 stars and up"), 3: t("3 stars and up"), "": t("Not rated") };
const SHOWN: Record<(typeof SHOWS)[number], string> = { "not started": t("Not started"), "in progress": t("In progress"), finished: t("Finished"), "shown whole": t("Shown whole"),
  "not processed": t("Not processed"), failed: t("Failed"), missing: t("Missing") };
/** Kinds whose name in the menu is another one. */
const KINDS: Record<string, string> = { arc: "story arc" };
/** What the menu calls each kind of name. */
const HEADINGS: Record<(typeof NAMES)[number], string> = { genre: t("Genre"), publisher: t("Publisher"), author: t("Author"), character: t("Character"), team: t("Team"), arc: t("Story arc") };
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
    case "show": return SHOWN[value];
    case "kind": return value === "book" ? t("Books") : t("Comics");
    case "direction": return value === "ltr" ? t("Left to right") : t("Right to left");
    case "age": return value ? ageName(Number(value)) : t("No rating");
    case "stars": return STARS[value];
    case "tag": return value ? tags.find((x) => x.id === value)?.name ?? t("Tag") : t("No tag");
    case "lacks": return LACKS[value];
    case "decade": return t("{{year}}s", { year: value });
    case "language": return value ? named(value) : t("No language");
    case "read": return READ[value];
    case "own": return ownName(value);
    case "years": {
      const [from, to] = value.split("-");
      return !to ? t("From {{from}}", { from: from! }) : !from ? t("Up to {{to}}", { to }) : from === to ? from! : t("{{from}} to {{to}}", { from, to });
    }
  }
  return value;
};
/** From an address, if it is one. */
const asked = (kind: string, value: string) =>
  (["author", "genre", "publisher", "tag", "character", "team", "arc", "language"].includes(kind) || (kind === "show" && (SHOWS as readonly string[]).includes(value)) || (kind === "lacks" && value in LACKS) ? { kind, value } as Filter : null);

/** `kind` and `value` come from the address: a search, or the comics of one author or genre. */
export function Library({ kind, value }: { kind: string; value: string }) {
  return kind === "saved" ? <OpenSaved id={value} /> : <Listed kind={kind} value={value} />;
}

function Listed({ kind, value }: { kind: string; value: string }) {
  const { data, error, reload } = useComics(), { me, library } = useMe(), tags = useTags(), { data: allSaved = [], reload: resaved } = useLoad<SavedFilter[]>("filters");
  const saved = allSaved.filter((f) => f.library === library);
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
      author: unique(all.flatMap((c) => c.authors), byName),
      character: unique(all.flatMap((c) => c.characters ?? []), byName), team: unique(all.flatMap((c) => c.teams ?? []), byName), arc: unique(all.flatMap((c) => c.arcs ?? []), byName),
      language: unique(all.map((c) => c.language ?? "")).map((code) => [code, named(code)] as const).sort((a, b) => compare(a[1], b[1])), own: columnsOf(all), decade: unique(all.map((c) => (c.year === null ? "" : decade(c.year)))).reverse(),
      lacks: (Object.keys(LACKS) as Lack[]).filter((l) => all.some((c) => c.lacks.includes(l))),
    };
  }, [data]);
  const [fault, setFault] = useState(""), [naming, setNaming] = useState<string | null>(null), long = NAMES.filter((k) => options[k].length > FEW);
  const whole = useMemo(() => (group ? new Map(groupSeries(data ?? []).map((g) => [g.key, g.comics])) : null), [data, group]);       // also what is filtered out
  const groups = useMemo(() => (group ? groupsOf(shown, sort, descending) : null), [group, shown, sort, descending]);
  const inOrder = useMemo(() => (groups ? groups.flatMap((g) => g.comics) : shown), [groups, shown]);
  const { some, end } = useMore<Comic | Group>(groups ?? shown, `${library} ${group} ${sort} ${descending} ${seed} ${JSON.stringify(filters)}`);
  if (!data) return <Unready title={t("The library did not load")} error={error} />;
  if (!data.length) return <Empty />;
  const setFilters = (next: Filter[]) => {
    if (!next.length || kind) closeFilter();
    change({ filters: next });
    if (kind) location.hash = "#/library";
  };
  const pickFilter = (text: string) => {
    if (text.startsWith("find:")) return setNaming(text.slice(5));
    setNaming(null);
    const keep = text.startsWith("saved:") && saved.find((f) => f.id === text.slice(6));
    if (keep) {
      openFilter(keep);
      redraw(settings);
      if (kind) location.hash = "#/library";
      return;
    }
    const at = text.indexOf(":");
    setFilters(text ? withFilter(filters, { kind: text.slice(0, at), value: text.slice(at + 1) } as Filter) : []);
  };
  const column = (find: string) => options.own.find(([name]) => `own ${name}` === find)!;
  const names = (find: string) => (find.startsWith("own ") ? column(find)[1].map(said) : options[find as (typeof NAMES)[number]]);
  const picking = (find: string, name: string) => {
    if (!find.startsWith("own ")) return `${find}:${name}`;
    const [own, values] = column(find);
    return `own:${ownFilter(own, values.find((v) => said(v) === name)!).value}`;
  };
  const starred = sort === "rating" || filters.some((f) => f.kind === "stars");
  const missing = me.admin && filters.some((f) => f.kind === "show" && f.value === "missing") ? shown : [];
  const series = groups?.filter((g) => g.key).length ?? 0;
  const counted = kind === "search" ? t("{{shown}} for “{{value}}”", { shown: shown.length, value })
    : filters.length ? t("{{shown}} of {{all}}", { shown: shown.length, all: called(data) }) : called(data);
  const heading = series ? t("{{titles}}, {{series}}", { titles: counted, series: t("{{count}} series", { count: series }) }) : counted;
  const books = data.some((c) => c.kind === "book"), comics = data.some((c) => c.kind === "comic");
  listed(inOrder.map((c) => c.id));      // for the edit window
  const [asking, setAsking] = useState(false), [exporting, setExporting] = useState(false);
  const save = async (path: string, ending: string) => {
    setExporting(true);
    try {
      const file = URL.createObjectURL(await api<Blob>(path, { method: "POST", body: { comics: inOrder.map((c) => c.id) }, bytes: true }));
      Object.assign(document.createElement("a"), { href: file, download: `${(me.libraries.find((l) => l.id === library)?.name ?? t("Library")).replace(/[\\/:*?"<>|]/g, "-")}${ending}` }).click();
      setTimeout(() => URL.revokeObjectURL(file), 60_000);
      setFault("");
    } catch (e) {
      setFault((e as Error).message);
    }
    setExporting(false);
    setAsking(false);
  };
  const exportList = () => save("list", ".csv");
  return (
    <Covering comics={inOrder} reload={reload}>
      <div class="bar of-library">
        <h1>{heading}</h1>
        {kind === "search" && <a class="button" href="#/library">{t("Clear search")}</a>}
        {(me.upload || me.admin) && <a class="button by-title" href="#/upload">{t("Upload")}</a>}
        <SelectButton />
        <button type="button" class="button" aria-label={t("Group series")} aria-pressed={group} onClick={() => change({ group: !group })}><span class="roomy">{t("Group series")}</span><span class="tight">{t("Group")}</span></button>
        <select aria-label={t("Show")} value="" onChange={(e) => { const picked = e.currentTarget.value; e.currentTarget.value = ""; pickFilter(picked); }}>
          <option value="">{filters.length ? t("Add a filter") : !books ? t("All comics") : comics ? t("All comics and books") : t("All books")}</option>
          {!!saved.length && <optgroup label={t("Saved")}>{saved.map((f) => <option key={f.id} value={`saved:${f.id}`}>{f.name}</option>)}</optgroup>}
          {(mixed || filters.some((f) => f.kind === "kind")) && <optgroup label={t("Kind")}><option value="kind:comic">{t("Comics")}</option><option value="kind:book">{t("Books")}</option></optgroup>}
          <optgroup label={t("Show")}>{SHOWS.map((s) => <option key={s} value={`show:${s}`}>{SHOWN[s]}</option>)}</optgroup>
          <optgroup label={t("Reads")}>
            <option value="direction:ltr">{t("Left to right")}</option>
            <option value="direction:rtl">{t("Right to left")}</option>
          </optgroup>
          <optgroup label={t("Last read")}>{Object.entries(READ).map(([k, name]) => <option key={k} value={`read:${k}`}>{name}</option>)}</optgroup>
          <optgroup label={t("Rating")}>{(["5", "4", "3", ""] as const).map((n) => <option key={n} value={`stars:${n}`}>{STARS[n]}</option>)}</optgroup>
          <optgroup label={t("Age rating")}>
            {AGES.map(([age, name]) => <option key={age} value={`age:${age}`}>{name}</option>)}
            <option value="age:">{t("No rating")}</option>
          </optgroup>
          {!!options.lacks.length && <optgroup label={t("Missing details")}>{options.lacks.map((l) => <option key={l} value={`lacks:${l}`}>{LACKS[l]}</option>)}</optgroup>}
          {!!options.decade.length && <optgroup label={t("Year")}><option value="find:years">{t("From… to…")}</option>{options.decade.map((d) => <option key={d} value={`decade:${d}`}>{t("{{year}}s", { year: d })}</option>)}</optgroup>}
          {!!options.language.length && (
            <optgroup label={t("Language")}>
              {options.language.map(([code, name]) => <option key={code} value={`language:${code}`}>{name}</option>)}
              <option value="language:">{t("No language")}</option>
            </optgroup>
          )}
          {options.own.map(([column, values]) => (
            <optgroup key={column} label={column}>
              {values.length > FEW ? <option value={`find:own ${column}`}>{column}…</option> : values.map((v) => <option key={String(v)} value={`own:${ownFilter(column, v).value}`}>{typeof v === "boolean" ? (v ? t("Yes") : t("No")) : sentence(said(v))}</option>)}
            </optgroup>
          ))}
          {me.admin && (
            <optgroup label={t("Tag")}>
              {tags.map((x) => <option key={x.id} value={`tag:${x.id}`}>{x.name}</option>)}
              <option value="tag:">{t("No tag")}</option>
            </optgroup>
          )}
          {!!long.length && <optgroup label={t("By name")}>{long.map((k) => <option key={k} value={`find:${k}`}>{HEADINGS[k]}…</option>)}</optgroup>}
          {NAMES.filter((k) => options[k].length && !long.includes(k)).map((k) => (
            <optgroup key={k} label={HEADINGS[k]}>{options[k].map((v) => <option key={v} value={`${k}:${v}`}>{v}</option>)}</optgroup>
          ))}
        </select>
        <span class="sorting">
        <select aria-label={t("Sort by")} value={sort} onChange={(e) => {
          const by = e.currentTarget.value as Sort;
          change({ sort: by, descending: !["title", "author", "surname"].includes(by), ...(by === "random" && { seed: Date.now() % 2 ** 31 }) });
        }}>
          {Object.entries(SORTS).map(([k, name]) => <option key={k} value={k}>{name}</option>)}
        </select>
        {sort === "random" ? <button type="button" class="button" onClick={() => change({ seed: Date.now() % 2 ** 31 })}>{t("Shuffle")}</button> : <button type="button" class="button icon" aria-label={descending ? t("Sorted high to low") : t("Sorted low to high")}
          title={t("Reverse the order")} onClick={() => change({ descending: !descending })}>{descending ? "↓" : "↑"}</button>}
        </span>
        <button type="button" class="button icon to-file" aria-label={me.admin ? t("Export") : t("Export list")} title={me.admin ? t("Export") : t("Save this list for a spreadsheet")} onClick={me.admin ? () => setAsking(true) : exportList}>⤓</button>
        {asking && (
          <MenuWindow title={t("Export")} label={t("Export")} onClose={() => setAsking(false)}>
            <p>{t("{{count}} titles, as they are shown now.", { count: inOrder.length })}</p>
            <button type="button" class="button" disabled={exporting} onClick={exportList}>{t("A list for a spreadsheet")}</button>
            <button type="button" class="button" disabled={exporting} onClick={() => save("details/export", " details.zip")}>{t("Details for other apps")}</button>
            <p>{t("The details come as a metadata.opf for each title, in the folders of the library, with the covers you chose. Calibre and others read them.")}{exporting && " "}{exporting && t("Making the file…")}</p>
          </MenuWindow>
        )}
        <span class="sizes" role="group" aria-label={t("Cover size")}>
          {([[t("Smaller covers"), "−", -1], [t("Larger covers"), "+", 1]] as const).map(([name, sign, by]) => (
            <button key={sign} type="button" class="button icon" aria-label={name} title={name} disabled={!COVER_SIZES[covers + by]}
              onClick={() => { change({ covers: covers + by }); sizeCovers(); }}>{sign}</button>
          ))}
        </span>
        {naming === "years" && <Years onPick={(years) => pickFilter(`years:${years}`)} onClose={() => setNaming(null)} />}
        {naming && naming !== "years" && <Naming key={naming} kind={KINDS[naming] ?? naming.replace(/^own /, "")} names={names(naming)} onPick={(name) => pickFilter(picking(naming, name))} onClose={() => setNaming(null)} />}
        {!!missing.length && (
          <Asking button={t("Clear missing comics")} sure={t("Clear {{count}}", { count: missing.length })} onYes={async () => {
            const { cleared } = await api<{ cleared: number }>("comics/clear", { method: "POST", body: { comics: missing.map((c) => c.id) } });
            await reload();
            if (cleared < missing.length) throw new Error(t("{{count}} are not cleared, as their files are back. To show them, press Rescan in Settings, Libraries.", { count: missing.length - cleared }));
          }}>{missing.length === 1 ? t("This title leaves the library {{name}}. What was read stays, and comes back with the same file.", { name: me.libraries.find((l) => l.id === library)?.name ?? "" })
            : t("These {{titles}} leave the library {{name}}. What was read stays, and comes back with the same file.", { titles: called(missing), name: me.libraries.find((l) => l.id === library)?.name ?? "", count: missing.length })}</Asking>
        )}
      </div>
      {fault && <p class="problem" role="alert">{t("The list was not saved: {{fault}}", { fault })}</p>}
      {!!filters.length && (
        <div class="narrowed">
        <ul class="filters" aria-label={t("Filters")}>
          {filters.map((f) => {
            const name = nameOf(f, tags);
            return <li key={`${f.kind} ${f.value}`}>{name}<button type="button" aria-label={t("Remove filter {{name}}", { name })} onClick={() => { setFilters(filters.filter((other) => !same(other, f))); focusTitle(); }}>×</button></li>;
          })}
          {filters.length > 1 && <li class="all"><button type="button" onClick={() => { setFilters([]); focusTitle(); }}>{t("Clear all")}</button></li>}
        </ul>
        {kind !== "search" && <Saving all={saved} view={{ filters, sort, descending, group }} linked={!!kind} onChange={resaved} />}
        </div>
      )}
      {!shown.length ? <Notice title={t("Nothing matches")}><button class="button" onClick={() => pickFilter("")}>{t("Show all")}</button></Notice> : (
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
