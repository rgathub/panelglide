import { t } from "../i18n";
import { useEffect, useMemo, useState } from "preact/hooks";
import { listed } from "../opened";
import { api } from "../api";
import { Asking, Empty, Notice, Unready } from "../cards";
import { called, filterComics, type Filter, groupsOf, LACKS, search, SHOWS, sortComics } from "../library";
import { useComics, useMe } from "../me";
import { replace, to, useScroll } from "../route";
import { SelectButton } from "../picking";
import { COVER_SIZES, remember, settings, sizeCovers } from "../settings";
import { Covering, MenuWindow } from "./covering";
import { Chosen, Listing, Narrowing, useTags } from "./narrowing";
import { SaveAs } from "./saving";

/** From an address, if it is one. */
const asked = (kind: string, value: string) =>
  (["author", "genre", "label", "publisher", "tag", "character", "team", "arc", "language"].includes(kind) || (kind === "show" && (SHOWS as readonly string[]).includes(value)) || (kind === "lacks" && value in LACKS) ? { kind, value } as Filter : null);

/** `kind` and `value` come from the address: a search, or the comics of one author or genre. */
export function Library({ kind, value }: { kind: string; value: string }) {
  // Where filters were saved before they were collections
  useEffect(() => { if (kind === "saved") replace(to("collections", value)); }, [kind, value]);
  return kind === "saved" ? null : <Listed kind={kind} value={value} />;
}

function Listed({ kind, value }: { kind: string; value: string }) {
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
    const found = filterComics(kind === "search" ? search(all, value).comics : all, filters, undefined, all);
    return sortComics(found, sort, descending, seed);
  }, [data, kind, value, filters, sort, descending, seed]);
  const [fault, setFault] = useState("");
  const groups = useMemo(() => (group ? groupsOf(shown, sort, descending) : null), [group, shown, sort, descending]);
  const inOrder = useMemo(() => (groups ? groups.flatMap((g) => g.comics) : shown), [groups, shown]);
  if (!data) return <Unready title={t("The library did not load")} error={error} />;
  if (!data.length) return <Empty />;
  const setFilters = (next: Filter[]) => {
    change({ filters: next });
    if (kind) location.hash = "#/library";
  };
  const view = { filters, sort, descending, group };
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
        <Narrowing comics={data} tags={tags} admin={me.admin} view={view} shuffles onChange={({ filters: next, ...rest }) => { if (next) setFilters(next); else change(rest); }} />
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
          <Chosen filters={filters} tags={tags} onFilters={setFilters} />
          {kind !== "search" && <SaveAs view={view} />}
        </div>
      )}
      {!shown.length ? <Notice title={t("Nothing matches")}><button class="button" onClick={() => setFilters([])}>{t("Show all")}</button></Notice> : (
        <Listing comics={inOrder} all={data} view={view} of={`${library} ${group} ${sort} ${descending} ${seed} ${JSON.stringify(filters)}`} />
      )}
    </Covering>
  );
}
