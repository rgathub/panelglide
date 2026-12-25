/** Deleting titles: the question before it, Undo after it, and the trash in Settings. Only for the admin. */
import { t } from "../i18n";
import { useEffect, useRef, useState } from "preact/hooks";
import { api, reloadAll, useLoad } from "../api";
import { Asking, enter, focusTitle, useReturn } from "../cards";
import { called, many } from "../library";
import { useMe } from "../me";
import { useMore } from "../more";
import { size } from "../time";
import type { Comic, InTrash, ToTrash } from "../types";

const DAY = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" });
/** As many as the server takes at once. */
export const MOST = 100;

type File = { library: string; path: string };
type Refusal = { title: string; problem: string };
type Moved = { moved: { key: string; title: string }[]; refused: Refusal[] };

let moved: Moved["moved"] = [], show: () => void = () => {};
const told = (now: Moved["moved"]) => { moved = now; show(); };

/** Moves them to the trash, and offers Undo. Returns those that stay, and why. */
export async function toTrash(comics: string[], files: File[] = []): Promise<Refusal[]> {
  const done = await api<Moved>("trash", { method: "POST", body: { comics, left_out: files } });
  if (done.moved.length) told(done.moved);
  return done.refused;
}

/** What was just moved to the trash, for a while. */
export function JustTrashed() {
  const [, redraw] = useState(0), [problem, setProblem] = useState(""), [busy, setBusy] = useState(false);
  show = () => { setProblem(""); redraw((n) => n + 1); };
  const now = moved;
  useEffect(() => {
    if (!now.length || problem) return;
    const timer = setTimeout(() => { if (moved === now) told([]); }, 30_000);
    return () => clearTimeout(timer);
  }, [now, problem]);
  if (!now.length) return null;
  const undo = async () => {
    setBusy(true);
    try {
      const { refused } = await api<{ refused: Refusal[] }>("trash/back", { method: "POST", body: { keys: now.map((tag) => tag.key) } });
      await reloadAll();
      if (refused.length) setProblem(refused.map((r) => `${r.title}: ${r.problem}.`).join(" "));
      else { told([]); focusTitle(); }
    } catch (e) {
      setProblem((e as Error).message);
    }
    setBusy(false);
  };
  return (
    <div class="trashed" role="status">
      <span>{problem || (now.length === 1 ? `${now[0]!.title} is in the trash.` : `${now.length} titles are in the trash.`)}</span>
      {!problem && <button type="button" class="button" disabled={busy} onClick={undo}>{t("Undo")}</button>}
      <button type="button" class="button icon" aria-label={t("Close")} onClick={() => told([])}>×</button>
    </div>
  );
}

/** Which files would go, and the button that does it. */
export function Doom({ comics, onClose, onDone }: { comics: Comic[]; onClose: () => void; onDone: (refused: Refusal[]) => unknown }) {
  const [found, setFound] = useState<ToTrash | null>(null), [problem, setProblem] = useState(""), [busy, setBusy] = useState(false);
  const ids = comics.map((c) => c.id), key = ids.join(" "), one = comics.length === 1;
  useEffect(() => {
    let current = true;
    setFound(null);
    setProblem("");
    api<ToTrash>("trash/look", { method: "POST", body: { comics: ids } })
      .then((f) => { if (current) setFound(f); }, (e: Error) => { if (current) setProblem(e.message); });
    return () => { current = false; };
  }, [key]);
  const go = async () => {
    setBusy(true);
    try {
      await onDone(await toTrash(ids));
    } catch (e) {
      setProblem((e as Error).message);
    }
    setBusy(false);
  };
  const stay = found?.titles.filter((tag) => tag.problem) ?? [], files = found?.titles.flatMap((tag) => tag.files) ?? [];
  return (
    <fieldset ref={enter} class="doom" tabIndex={-1} aria-label={`Delete ${one ? comics[0]!.title : called(comics)}`}>
      {!found ? !problem && <p>{t("Looking at the files…")}</p> : (
        <>
          {!!files.length && <p>This moves {many(files.length, "file")}, {size(found.size)}, to the trash. You can put {one ? "it" : "them"} back from Settings, Trash, for 30 days. After that the files are deleted for good.</p>}
          {one && <ul>{files.map((f) => <li key={f.name}>{f.name} <small>{size(f.size)}</small></li>)}</ul>}
          {!!files.length && found.calibre && <p><small>This library is also Calibre’s. Calibre will still list {one ? "the title" : "the titles"}, without the files.</small></p>}
          {!!stay.length && <ul class="problem">{stay.map((tag, i) => <li key={i}>{one ? "" : `${tag.title}: `}{tag.problem}.</li>)}</ul>}
        </>
      )}
      {problem && <p class="problem" role="alert">{problem}</p>}
      <div class="actions">
        <button type="button" class="button" disabled={busy || !files.length} onClick={go}>{t("Move to the trash")}</button>
        <button type="button" class="button" onClick={onClose}>{t("Cancel")}</button>
      </div>
    </fieldset>
  );
}

/** Delete, for the selected titles. */
export function DeleteThem({ comics, onChange }: { comics: Comic[]; onChange: () => Promise<void> }) {
  const [open, setOpen] = useState(false), [refused, setRefused] = useState<Refusal[]>([]), opener = useReturn(open);
  const shown = open && !!comics.length;
  return (
    <div class="collect">
      <button type="button" class="button" ref={opener} aria-expanded={shown} disabled={!comics.length} onClick={() => { setRefused([]); setOpen(!shown); }}>{t("Delete")}</button>
      {shown && (comics.length > MOST
        ? <fieldset aria-label={t("Delete")}><p>Up to {MOST} titles can be deleted at once. Select fewer.</p></fieldset>
        : <Doom comics={comics} onClose={() => setOpen(false)} onDone={async (r) => { setRefused(r); setOpen(false); await onChange(); }} />)}
      {!shown && !!refused.length && <ul class="problem stayed" role="alert">{refused.map((r, i) => <li key={i}>{r.title}: {r.problem}.</li>)}</ul>}
    </div>
  );
}

const left = (days: number | null) => (days === null ? "Stays until you decide" : days === 0 ? "Goes today" : `${many(days, "day")} left`);

export function TrashPage() {
  const { data, error, reload } = useLoad<InTrash>("trash"), { me } = useMe();
  const [problem, setProblem] = useState(""), [busy, setBusy] = useState(false), heading = useRef<HTMLHeadingElement>(null);
  const titles = data?.titles ?? [], { some, end } = useMore(titles, "trash");
  const back = async (key: string) => {
    setBusy(true);
    setProblem("");
    try {
      const { refused } = await api<{ refused: Refusal[] }>("trash/back", { method: "POST", body: { keys: [key] } });
      if (refused.length) setProblem(`${refused[0]!.title}: ${refused[0]!.problem}.`);
    } catch (e) {
      setProblem((e as Error).message);
    }
    if (moved.some((tag) => tag.key === key)) told([]);
    await reload();
    setBusy(false);
    heading.current?.focus();
  };
  const empty = async (keys: string[]) => {
    let refused: Refusal[] = [];
    try {
      ({ refused } = await api<{ refused: Refusal[] }>("trash/empty", { method: "POST", body: { keys } }));
    } finally {
      if (moved.some((tag) => keys.includes(tag.key))) told([]);
      await reload();
    }
    setProblem(refused.map((r) => `${r.title}: ${r.problem}.`).join(" "));
  };
  return (
    <section class="settings">
      <h1 ref={heading} tabIndex={-1}>{t("Trash")}</h1>
      <p>{t("Titles you delete stay here for 30 days, with their files, and then they are deleted for good. Until then they still take up space.")}</p>
      {(error || problem) && <p class="problem" role="alert">{error || problem}</p>}
      {data && !titles.length && <p>{t("The trash is empty.")}</p>}
      {!!titles.length && (
        <>
          <div class="empty-trash">
            <span>{many(titles.length, "title")}, {size(data!.size)}</span>
            <Asking button={t("Empty the trash")} sure={`Delete ${many(titles.length, "title")} for good`} onYes={() => empty(titles.map((tag) => tag.key))}>{t("This deletes the files of everything in the trash. It cannot be undone.")}</Asking>
          </div>
          <ul class="rows" aria-label={t("In the trash")}>
            {some.map((tag) => (
              <li key={tag.key}>
                <span><b>{tag.title}</b>
                  <small>{[me.libraries.length > 1 && me.libraries.find((l) => l.id === tag.library)?.name, `deleted ${DAY.format(tag.deleted * 1000)}`, size(tag.size), left(tag.left)].filter(Boolean).join(", ")}</small>
                  {tag.problem && <small class="problem">{tag.problem}.</small>}
                </span>
                <div>
                  <button type="button" class="button" disabled={busy || !!tag.problem} aria-label={`Put ${tag.title} back`} onClick={() => back(tag.key)}>{t("Put back")}</button>
                  <Asking button={t("Delete for good")} what={`Delete ${tag.title} for good`} sure={t("Delete for good")} onYes={() => empty([tag.key])}>
                    This deletes {many(tag.files.length, "file")} of {tag.title}. It cannot be undone.
                  </Asking>
                </div>
              </li>
            ))}
          </ul>
          {end}
        </>
      )}
    </section>
  );
}
