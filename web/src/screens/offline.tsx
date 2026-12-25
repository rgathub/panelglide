import { t } from "../i18n";
import { useEffect, useState } from "preact/hooks";
import { Cover, Notice } from "../cards";
import { forget, keep, openKept, POSSIBLE, useKept } from "../kept";
import { progress } from "../library";
import { useMe } from "../me";
import { to } from "../route";
import { size } from "../time";
import type { OpenComic } from "../types";

/** Keeps one comic on this device, or removes it from there. */
export function Keep({ comic }: { comic: OpenComic }) {
  const { me } = useMe(), { comics, doing, problems } = useKept();
  if (!POSSIBLE) return <small>{comic.kind === "book" ? t("To keep books on this device, open PanelGlide at an address that starts with https.") : t("To keep comics on this device, open PanelGlide at an address that starts with https.")}</small>;
  const now = doing.get(comic.id), kept = comics.find((c) => c.id === comic.id), problem = problems.get(comic.id);
  return (
    <span class="keep">
      {now ? (
        <>
          <span>{!now.of ? t("Starting") : comic.kind === "book" ? t("{{done}} of {{count}} files", { done: now.done, count: now.of }) : t("{{done}} of {{count}} pictures", { done: now.done, count: now.of })}</span>
          <progress max={now.of || 1} value={now.done} aria-label={t("Keeping on this device")} />
          <button class="button" onClick={now.stop}>{t("Cancel")}</button>
        </>
      ) : kept ? (
        <><span>{t("Kept, {{size}}", { size: size(kept.bytes) })}</span><button class="button" onClick={() => forget(comic.id)}>{t("Remove from this device")}</button></>
      ) : <button class="button" onClick={() => keep(comic.id, me)}>{t("Keep on this device")}</button>}
      {problem && !now && <span class="problem" role="alert">{problem}</span>}
    </span>
  );
}

/** "2 comics, 1 book" */
function counted(kept: { book?: boolean }[]) {
  const books = kept.filter((c) => c.book).length, comics = kept.length - books;
  return [comics && t("{{count}} comics", { count: comics }), books && t("{{count}} books", { count: books })].filter(Boolean).join(", ");
}

/** What is kept, for Settings. */
export function KeptList() {
  const { comics } = useKept();
  return (
    <section>
      <h2>{t("On this device")}</h2>
      {!POSSIBLE ? <p>{t("To keep comics and books here and read them without a connection, open PanelGlide at an address that starts with https.")}</p>
        : !comics.length ? <p>{t("Nothing is kept yet. Choose “Keep on this device” on the page of a comic or a book to read it without a connection.")}</p>
        : <p>{t("{{kept}}, {{size}}. You can read them without a connection. Signing out removes them.", { kept: counted(comics), size: size(comics.reduce((n, c) => n + c.bytes, 0)) })}</p>}
      {!!comics.length && (
        <ul class="rows">{comics.map((c) => (
          <li key={c.id}>
            <span><a href={to("comic", c.id)}>{c.title}</a><small>{size(c.bytes)}</small></span>
            <button class="button" aria-label={t("Remove {{title}} from this device", { title: c.title })} onClick={() => forget(c.id)}>{t("Remove")}</button>
          </li>
        ))}</ul>
      )}
    </section>
  );
}

/** The whole app while the server cannot be reached. */
export function Away({ onRetry }: { onRetry: () => Promise<unknown> }) {
  const [comics, setComics] = useState<OpenComic[] | null>(null), [busy, setBusy] = useState(false);
  useEffect(() => { openKept().then(setComics, () => setComics([])); }, []);
  return (
    <main class="away">
      <Notice title={t("No connection")}>
        <p>{t("PanelGlide cannot reach its server. You can read the comics and books kept on this device; what you read is sent once the server is back.")}</p>
        <button class="button" disabled={busy} onClick={async () => { setBusy(true); await onRetry(); setBusy(false); }}>{t("Try again")}</button>
      </Notice>
      <div class="grid">
        {comics?.map((c) => (
          <a key={c.id} class="card" href={to("read", c.id)} aria-label={c.finished ? t("Read {{title}}, finished", { title: c.title }) : c.place ? t("Read {{title}}, {{percent}}% read", { title: c.title, percent: Math.round(progress(c) * 100) }) : t("Read {{title}}", { title: c.title })}>
            <Cover comic={{ ...c, page_count: c.page_count || c.pages.length }} /><small>{c.title}</small>
          </a>
        ))}
      </div>
    </main>
  );
}
