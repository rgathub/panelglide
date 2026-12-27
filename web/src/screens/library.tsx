import { t } from "../i18n";
import { useMemo, useState } from "preact/hooks";
import { listed } from "../opened";
import { api, useLoad } from "../api";
import { Asking, Card, Empty, Fan, focusTitle, Notice, Unready } from "../cards";
import { called, filterComics, type Filter, type Group, groupSeries, groupsOf, LACKS, search, SHOWS, sortComics } from "../library";
import { useComics, useMe } from "../me";
import { useMore } from "../more";
import { to, useScroll } from "../route";
import { Holder, SelectButton } from "../picking";
import { COVER_SIZES, remember, settings, sizeCovers } from "../settings";
import type { Comic, SavedFilter, Tag } from "../types";
import { Covering, MenuWindow } from "./covering";
import { FilterMenu, nameOf, SortMenu } from "./filtering";
import { closeFilter, openFilter, OpenSaved, Saving } from "./saving";

/** For the admin, who has tags. */
function useTags() {
  const { me } = useMe();
  const { data } = useLoad<Tag[]>(me.admin ? "tags" : "");
  return me.admin ? data ?? [] : [];
}

const same = (a: Filter, b: Filter) => a.kind === b.kind && a.value === b.value;
/** From an address, if it is one. */
const asked = (kind: string, value: string) =>
  (["author", "genre", "label", "publisher", "tag", "character", "team", "arc", "language"].includes(kind) || (kind === "show" && (SHOWS as readonly string[]).includes(value)) || (kind === "lacks" && value in LACKS) ? { kind, value } as Filter : null);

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
    const found = filterComics(kind === "search" ? search(all, value).comics : all, filters, undefined, all);
    return sortComics(found, sort, descending, seed);
  }, [data, kind, value, filters, sort, descending, seed]);
  const [fault, setFault] = useState("");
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
  const openSaved = (one: SavedFilter) => {
    openFilter(one);
    redraw(settings);
    if (kind) location.hash = "#/library";
  };
  const starred = sort === "rating" || filters.some((f) => f.kind === "stars");
  const missing = me.admin && filters.some((f) => f.kind === "show" && f.value === "missing") ? shown : [];
  const series = groups?.filter((g) => g.key).length ?? 0;
  const counted = kind === "search" ? t("{{shown}} for “{{value}}”", { shown: shown.length, value })
    : filters.length ? t("{{shown}} of {{all}}", { shown: shown.length, all: called(data) }) : called(data);
  const heading = series ? t("{{titles}}, {{series}}", { titles: counted, series: t("{{count}} series", { count: series }) }) : counted;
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
        <FilterMenu comics={data} tags={tags} admin={me.admin} saved={saved} filters={filters} onFilters={setFilters} onSaved={openSaved} />
        <span class="sorting">
        <SortMenu sort={sort} descending={descending} onChange={change} />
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
      {!shown.length ? <Notice title={t("Nothing matches")}><button class="button" onClick={() => setFilters([])}>{t("Show all")}</button></Notice> : (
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
