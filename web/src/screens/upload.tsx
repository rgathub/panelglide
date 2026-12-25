/** Adding comics and books from this device: choose, check the details, then upload. */
import { t } from "../i18n";
import { useEffect, useRef, useState } from "preact/hooks";
import { api, useLoad } from "../api";
import { Notice } from "../cards";
import { choose } from "../edit";
import { inside } from "../epub";
import { emptyTitle, providersFor, searchFor } from "../match";
import { openEdit } from "../opened";
import { beside, credited, type Fields, type Found, fromNames, fromOpf, gather, type Group, isEpub, isPicture, type Known, place, toSend, typed, wrong } from "../gather";
import { called } from "../library";
import { useMe, within } from "../me";
import { to, useScroll } from "../route";
import { size } from "../time";
import type { Comic, Provider, Result } from "../types";
import { type Entry, type Item, Queue } from "../upload";
import { Leaving } from "./edit";

type Card = Group & { key: number; /** An EPUB that opens as text. */ book: boolean; known: Known; fields: Fields; busy: boolean; problem: string; /** Its key in the queue, once it is sent. */ sent: number | null };

export function Upload() {
  const { me, library } = useMe();
  if (!library || (!me.upload && !me.admin)) return <Notice title={t("You cannot upload comics")}><p>{me.admin ? t("Add a library first, under Settings, Libraries.") : t("Only the admin can change this.")}</p><a class="button" href="#/library">{t("Library")}</a></Notice>;
  return <Uploading />;
}

let asked: Promise<string[]> | null = null;
/** The authors there are. Many files at once ask only once. */
function authorsNow() {
  if (!asked) {
    asked = api<Comic[]>("comics").then((all) => [...new Set(all.flatMap((c) => c.authors))], () => []);
    setTimeout(() => { asked = null; }, 30_000);
  }
  return asked;
}

/** Whether it is a book, and what its files say about it. */
async function read(group: Group): Promise<{ book: boolean; known: Known }> {
  let names = fromNames(group.folder, group.file.name);
  if (!names.authors.length && /\d - /.test(names.title)) names = credited(names, await authorsNow());
  const opf = group.opf && group.opf.size <= 5_000_000 ? fromOpf(await group.opf.text().catch(() => "")) : {};
  if (!isEpub(group.file)) return { book: false, known: { ...names, ...opf } };
  const { book, opf: own } = await inside(group.file);
  return { book, known: { ...names, ...(own ? fromOpf(own) : {}), ...opf } };
}

/** Every file that was dropped, also those in folders. */
async function dropped(data: DataTransfer): Promise<Found[]> {
  // All at once: the list is empty after the first wait
  const entries = [...data.items].map((i) => i.webkitGetAsEntry?.()).filter((e) => !!e);
  if (!entries.length) return [...data.files].map((file) => ({ folder: "", file }));
  const found: Found[] = [];
  const visit = async (entry: FileSystemEntry, folder: string): Promise<void> => {
    if (entry.isFile) {
      found.push({ folder, file: await new Promise<File>((yes, no) => (entry as FileSystemFileEntry).file(yes, no)) });
      return;
    }
    const reader = (entry as FileSystemDirectoryEntry).createReader();
    for (;;) {      // it gives at most 100 at a time
      const some = await new Promise<FileSystemEntry[]>((yes, no) => reader.readEntries(yes, no));
      if (!some.length) return;
      for (const each of some) await visit(each, `${folder}${entry.name}/`);
    }
  };
  for (const entry of entries) await visit(entry, "");
  return found;
}

const LABELS = (book: boolean): [keyof Fields, string, number][] => [["title", "Title", 500], ["authors", book ? "Author" : "Authors and artists", 2000], ["series", "Series", 500],
  ["series_index", book ? "Number in the series" : "Number", 20]];

/** The picture that goes with a comic, and the way to choose another. */
function Cover({ file, book, name, choose }: { file: File | null; book: boolean; name: string; choose: (file: File | null) => void }) {
  const [src, setSrc] = useState(""), [broken, setBroken] = useState(false), input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    setBroken(false);
    if (!file) return setSrc("");
    const address = URL.createObjectURL(file);
    setSrc(address);
    return () => URL.revokeObjectURL(address);
  }, [file]);
  return (
    <div class="card-cover">
      {src && !broken ? <img src={src} alt={`Cover of ${name}`} onError={() => setBroken(true)} />
        : <span class="empty"><small>{broken ? t("This picture cannot be shown") : book ? t("The book’s own cover will be used") : t("The first page will be the cover")}</small></span>}
      <input ref={input} type="file" accept="image/jpeg,image/png,image/webp" hidden aria-label={`Cover picture of ${name}`} onChange={(e) => {
        const chosen = e.currentTarget.files?.[0];
        e.currentTarget.value = "";
        if (chosen) choose(chosen);
      }} />
      <button type="button" class="button" onClick={() => input.current!.click()}>{file ? t("Change cover") : t("Choose a cover")}</button>
      {file && <button type="button" class="button" onClick={() => choose(null)}>{t("No cover")}</button>}
    </div>
  );
}

function Waiting({ card: c, lookUp, change, remove }: { card: Card; lookUp: (() => void) | null; change: (next: Partial<Card>) => void; remove: () => void }) {
  return (
    <>
      <div class="card-head">
        <small>{c.book ? t("Book: ") : t("Comic: ")}{c.file.name}, {size(c.file.size)}{c.opf && `, with ${c.opf.name}`}</small>
        <button type="button" class="button" aria-label={`Remove ${c.file.name}`} onClick={remove}>{t("Remove")}</button>
      </div>
      <div class="card-body">
      <Cover file={c.cover} book={c.book} name={c.file.name} choose={(cover) => change(cover && !isPicture(cover) ? { problem: "The cover must be a JPEG, PNG or WebP picture" } : { cover, problem: "" })} />
      <div>
      <div class="cells">
        {LABELS(c.book).map(([key, label, longest]) => (
          <label key={key}>{label}<input class="field" value={c.fields[key]} maxLength={longest} disabled={c.busy} autocomplete="off" inputMode={key === "series_index" ? "decimal" : undefined}
            onInput={(e) => change({ fields: { ...c.fields, [key]: e.currentTarget.value }, problem: "" })} /></label>
        ))}
      </div>
      <p><small>Goes to {place(c.fields)}</small></p>
      {c.problem && <p class="problem" role="alert">{c.problem}</p>}
      {lookUp && <button type="button" class="button" disabled={c.busy || !c.fields.title.trim()} onClick={lookUp}>{c.busy ? t("Looking up…") : t("Look up")}</button>}
      </div>
      </div>
    </>
  );
}

function Sending({ item: i, book, title, queue, remove }: { item: Item; book: boolean; title: string; queue: Queue; remove: () => void }) {
  const { answer } = i;
  return (
    <>
      <div class="card-head">
        <span>{answer?.id ? <a href={to("comic", answer.id)}>{title}</a> : title}</span>
        <div class="actions">
          {i.again && <button type="button" class="button" aria-label={`Try ${i.file.name} again`} onClick={() => queue.retry(i.key)}>{t("Try again")}</button>}
          {i.state !== "done" && i.state !== "checking" && <button type="button" class="button" aria-label={`Remove ${i.file.name}`} onClick={remove}>{t("Remove")}</button>}
        </div>
      </div>
      {i.state === "waiting" && <small>Waiting, {size(i.file.size)}</small>}
      {i.state === "sending" && <small>{size(i.sent)} of {size(i.file.size)}</small>}
      {i.state === "checking" && <small>{t("Checking")}</small>}
      {i.state === "done" && <small>{answer!.known ? `You already have this ${book ? "book" : "comic"}, so it was not added again` : answer!.id ? `Added${answer!.place ? ` to ${answer!.place}` : ""}` : t("Added. You will see it once the admin has tagged it")}</small>}
      {i.state === "failed" && <small class="problem">{i.problem}</small>}
      {i.state === "sending" && <progress max={i.file.size || 1} value={i.sent} aria-label={`Sent of ${i.file.name}`} />}
      {!answer?.known && i.notes.map((n) => <p key={n}><small class="problem">{n}</small></p>)}
    </>
  );
}

function Uploading() {
  const { me, library, lock } = useMe(), { data: about, error } = useLoad<{ problem: string | null; paused: boolean; hidden: boolean }>(within("uploads", library));
  const { data: providers } = useLoad<Provider[]>(me.edit ? "match/providers" : "");
  const [, redraw] = useState(0), [over, setOver] = useState(false), files = useRef<HTMLInputElement>(null), folder = useRef<HTMLInputElement>(null);
  const [queue] = useState(() => new Queue(library, () => redraw((n) => n + 1)));
  const [cards, setCards] = useState<Card[]>([]), [unused, setUnused] = useState<string[]>([]), [problem, setProblem] = useState("");
  const [auto, setAuto] = useState(false), [picked, setPicked] = useState("");
  const keys = useRef(0), removed = useRef(new Set<number>()), here = useRef(true), now = useRef(cards), looking = useRef<Promise<void>>(Promise.resolve());
  now.current = cards;
  useScroll(true);
  useEffect(() => () => { here.current = false; queue.stop(); }, []);
  const { items, left } = queue, waiting = cards.filter((c) => c.sent === null), held = left || !!waiting.length;
  useEffect(() => { lock(held); return () => lock(false); }, [held]);
  const home = me.libraries.find((l) => l.id === library)!, others = me.libraries.filter((l) => l.upload && l !== home).map((l) => l.name);
  const closed = !cards.length && (about ? about.problem : error);     // later each comic tells what went wrong
  const added = items.filter((i) => i.state === "done" && !i.answer!.known), failed = items.filter((i) => i.state === "failed").length;
  const seen = added.flatMap((i) => i.answer!.id ?? []);
  const usable = (providers ?? []).filter((p) => p.ready && p.on), chosenOne = usable.find((p) => p.id === picked) ?? usable[0];
  /** Where to look it up: the others know no books. */
  const providerFor = (book: boolean) => (book ? providersFor(book, usable)[0] : chosenOne);

  const change = (key: number, next: Partial<Card>) => setCards((all) => all.map((c) => (c.key === key ? { ...c, ...next } : c)));

  /** The best result fills the fields. One after the other: providers do not like many questions at once. */
  const lookUp = (card: Card, asked = true) => {
    const provider = providerFor(card.book);
    if (!provider) return;
    change(card.key, { busy: true, problem: "" });
    looking.current = looking.current.then(async () => {
      const c = now.current.find((x) => x.key === card.key) ?? card;
      if (!here.current || removed.current.has(card.key)) return;
      if (emptyTitle(c.fields.title) && !c.fields.series.trim())
        return change(card.key, { busy: false, problem: `Type the series first: “${c.fields.title.trim()}” alone finds other comics` });
      try {
        const q = new URLSearchParams({ provider: provider.id, q: searchFor(c.fields.title, c.fields.series), series: c.fields.series.trim(), number: c.fields.series_index.trim() });
        let [best] = await api<Result[]>(`match/search?${q}`);
        if (best && !best.full) best = await api<Result>(`match/results/${best.provider}/${encodeURIComponent(best.id)}`);
        if (!best) return change(card.key, { busy: false, problem: `${provider.name} found nothing. Try another title` });
        const found = typed(best), fields: Fields = { title: (emptyTitle(found.title) && c.fields.title.trim()) || found.title || c.fields.title, authors: found.authors || c.fields.authors,
          series: found.series || c.fields.series, series_index: (found.series && found.series_index) || c.fields.series_index };
        // One that nobody asked for on this card counts as a guess, so what the comic itself says comes first
        const known: Known = asked ? c.known : { title: fields.title, authors: best.authors.length ? best.authors : c.known.authors, series: fields.series,
          series_index: fields.series_index.trim() ? Number(fields.series_index) : null };
        change(card.key, { busy: false, fields, known });
      } catch (e) {
        change(card.key, { busy: false, problem: (e as Error).message });
      }
    });
  };

  const take = async (found: Found[]) => {
    setProblem("");
    const { groups, unused: rest } = gather(found), open = now.current.filter((c) => c.sent === null);
    let extra = rest;
    if (!groups.length && open.length === 1 && rest.every((r) => !r.folder)) {      // the cover of the comic that was chosen before
      const card = open[0]!, more = beside(rest.map((r) => r.file)), next = { ...card, cover: more.cover ?? card.cover, opf: more.opf ?? card.opf };
      extra = rest.filter((r) => r.file !== more.cover && r.file !== more.opf);
      if (more.opf) {
        const { known } = await read(next), was = typed(card.known), says = typed(known);
        const current = now.current.find((c) => c.key === card.key)?.fields ?? card.fields;
        for (const k of Object.keys(says) as (keyof Fields)[]) if (current[k] !== was[k]) says[k] = current[k];     // what was typed stays
        change(card.key, { cover: next.cover, opf: next.opf, known, fields: says });
      } else if (more.cover) change(card.key, { cover: next.cover });
    }
    const made = await Promise.all(groups.map(async (g): Promise<Card> => {
      const { book, known } = await read(g);
      return { ...g, key: keys.current++, book, known, fields: typed(known), busy: false, problem: "", sent: null };
    }));
    if (!here.current) return;
    setCards((all) => [...all, ...made]);
    setUnused((all) => [...all, ...extra.map((r) => r.folder + r.file.name)]);
    if (!found.length) setProblem(t("There are no files in it"));
    if (auto) made.filter((c) => !c.opf).forEach((c) => lookUp(c, false));
  };
  const chosen = (e: { currentTarget: HTMLInputElement }) => {
    const list = [...(e.currentTarget.files ?? [])];
    e.currentTarget.value = "";
    if (list.length) void take(list.map((file) => ({ file, folder: file.webkitRelativePath.slice(0, file.webkitRelativePath.lastIndexOf("/") + 1) })));
  };
  const drop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    if (e.dataTransfer) dropped(e.dataTransfer).then(take, () => setProblem(t("Some of these files could not be read, so nothing was added")));
  };
  const remove = (card: Card) => {
    removed.current.add(card.key);
    if (card.sent !== null) queue.remove(card.sent);
    setCards((all) => all.filter((c) => c.key !== card.key));
  };
  const upload = () => {
    const bad = new Map(waiting.map((c) => [c.key, wrong(c.fields)]));
    if ([...bad.values()].some(Boolean)) return setCards((all) => all.map((c) => (bad.get(c.key) ? { ...c, problem: bad.get(c.key)! } : c)));
    const sent = queue.add(waiting.map((c): Entry => ({
      file: c.file, details: toSend(c.known, c.fields),
      beside: [...(c.cover ? [{ name: "cover.jpg" as const, file: c.cover }] : []), ...(c.opf ? [{ name: "metadata.opf" as const, file: c.opf }] : [])],
    })));
    setCards((all) => all.map((c) => { const at = waiting.findIndex((w) => w.key === c.key); return at < 0 ? c : { ...c, sent: sent[at]!, problem: "" }; }));
  };
  const reset = () => {
    for (const c of cards) removed.current.add(c.key);
    for (const i of items) queue.remove(i.key);
    setCards([]);
    setUnused([]);
    setProblem("");
  };
  return (
    <div class="settings uploading">
      <a class="back" href="#/library">{t("Library")}</a>
      <h1>Upload to {home.name}</h1>
      {closed ? (
        <section>
          <p class="problem" role="alert">{closed}.</p>
          {!!others.length && <p>You can upload to {others.join(" and ")}. Choose it at the top.</p>}
        </section>
      ) : !left && (
        <section class={over ? "drop over" : "drop"} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={drop}>
          <p>{t("CBZ, CBR and EPUB files, up to 4 GB each, with a cover picture (JPEG, PNG or WebP) and metadata.opf if you have them.")}{" "}<span class="mouse">{t("You can also drop files or folders here.")}</span></p>
          {/* Without `accept`: phones do not know these kinds of files, and would not let them be chosen */}
          <input ref={files} type="file" multiple hidden aria-label={t("Files")} onChange={chosen} />
          <input ref={folder} type="file" {...{ webkitdirectory: true }} multiple hidden aria-label={t("Folder")} onChange={chosen} />
          <div class="choices">
            <button type="button" class={waiting.length ? "button" : "button main"} onClick={() => files.current!.click()}>{t("Choose files")}</button>
            <button type="button" class="button mouse" onClick={() => folder.current!.click()}>{t("Choose a folder")}</button>
          </div>
          {problem && <p class="problem" role="alert">{problem}.</p>}
          {chosenOne && (
            <div class="lookup">
              <label><input type="checkbox" checked={auto} onChange={(e) => setAuto(e.currentTarget.checked)} />{" "}{t("Look up details")}</label>
              {usable.length > 1 ? (
                <select aria-label={t("Provider")} value={chosenOne.id} onChange={(e) => setPicked(e.currentTarget.value)}>{usable.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>
              ) : <small>In {chosenOne.name}</small>}
            </div>
          )}
          {about?.hidden && <p><small>{t("You see only certain comics, so what you add may not show up for you until the admin has tagged or rated it.")}</small></p>}
          {about?.paused && <p><small>Finding panels is off. You can read full pages until {me.admin ? <a href="#/settings/panels">{t("you switch it on")}</a> : "the admin switches it on"}.</small></p>}
        </section>
      )}
      {!!(cards.length || unused.length) && (
        <section>
          <div class="cards-head">
            <div role="status"><h2>{left ? `${items.filter((i) => i.state === "done").length} of ${items.length} done`
              : waiting.length || !items.length ? called(waiting.map((c) => ({ kind: c.book ? "book" : "comic" })))
              : [`${added.length} added`, failed && `${failed} failed`].filter(Boolean).join(", ")}</h2></div>
            {!left && <button type="button" class="button" onClick={reset}>{waiting.length || !items.length ? t("Reset") : t("Upload more")}</button>}
          </div>
          {left && <p>{t("Keep this page open until they are done.")}</p>}
          {!!unused.length && !left && (
            <details open={unused.length <= 5}>
              <summary>Not used: {unused.length} {unused.length === 1 ? "file" : "files"}</summary>
              <ul>{unused.map((name, i) => <li key={i}><small>{name}</small></li>)}</ul>
              <p><small>{t("Only CBZ, CBR and EPUB files can be added. A cover and a metadata.opf go with the one comic or book in their folder.")}</small></p>
            </details>
          )}
          {cards.map((c) => {
            const item = c.sent === null ? undefined : items.find((i) => i.key === c.sent);
            return (
              <div key={c.key} class="upload-card" role="group" aria-label={c.file.name}>
                {item ? <Sending item={item} book={c.book} title={c.fields.title} queue={queue} remove={() => remove(c)} />
                  : <Waiting card={c} lookUp={providerFor(c.book) ? () => lookUp(c) : null} change={(next) => change(c.key, next)} remove={() => remove(c)} />}
              </div>
            );
          })}
          <div class="actions">
            {!left && !!waiting.length && <button type="button" class="button main" disabled={waiting.some((c) => c.busy)} onClick={upload}>{t("Upload")}</button>}
            {!held && !!seen.length && (
              <>
                {me.edit && <button type="button" class="button main" onClick={() => seen.length === 1 ? openEdit(seen[0]!, "#/library") : choose(seen, "#/library")}>{t("Edit details")}</button>}
                <a class="button" href="#/library">{t("Show in the library")}</a>
              </>
            )}
          </div>
        </section>
      )}
      <Leaving changed={held} label={left ? t("Stop the uploads?") : t("Leave without uploading?")} stay={t("Stay here")} go={t("Leave")}
        text={left ? "Uploads are still going. What is not done yet is lost." : "What you chose is not uploaded yet."} />
    </div>
  );
}
