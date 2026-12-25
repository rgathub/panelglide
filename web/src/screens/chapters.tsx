import { t } from "../i18n";
import { useState } from "preact/hooks";
import { api, useLoad } from "../api";
import type { Contents } from "../book";
import { saveContents } from "../kept";
import type { Comic } from "../types";

/** Makes a contents table for one book that has none, or a poor one, and takes it away again. */
export function FindChapters({ book, about, onChange }: { book: string; about: Contents; onChange: (about: Contents) => void }) {
  const [busy, setBusy] = useState(false), [said, setSaid] = useState("");
  const change = async (method: "POST" | "DELETE") => {
    setBusy(true);
    setSaid(method === "POST" ? t("Looking for chapters") : "");
    try {
      const next = await api<Contents | null>(`comics/${book}/contents`, { method }) ?? await api<Contents>(`comics/${book}/contents`);
      onChange(next);
      void saveContents(book, next).catch(() => {});
      setSaid(method === "POST" && !next.made ? t("No chapters were found in the text of this book.") : "");
    } catch (e) {
      setSaid((e as Error).message);
    }
    setBusy(false);
  };
  return (
    <>
      <button class="button" disabled={busy} onClick={() => change(about.made ? "DELETE" : "POST")}>{about.made ? t("Remove this list") : t("Find chapters")}</button>
      <span class="quiet" role="status">{said}</span>
    </>
  );
}

/** The same on the page of a book. Nothing for one with a good table of its own. */
export function BookContents({ book, onChange }: { book: Comic; onChange: () => void }) {
  const { data, reload } = useLoad<Contents>(`comics/${book.id}/contents`);
  if (!data?.few) return null;
  return (
    <>
      <dt>{t("Contents")}</dt>
      <dd class="keep"><span>{data.made ? t("{{count}} chapters, found by PanelGlide", { count: data.contents.length }) : t("None in the book, or a very short one")}</span><FindChapters book={book.id} about={data} onChange={() => { void reload(); onChange(); }} /></dd>
    </>
  );
}
