import { t, locale } from "../i18n";
import { heard } from "../heard";
import { Say } from "../say";
import type { ComponentChildren } from "preact";
import { openEdit } from "../opened";
import { useEffect, useState } from "preact/hooks";
import { api, useLoad } from "../api";
import { Cover, Direction, focused, focusTitle, Notice, useReturn } from "../cards";
import { ageName } from "../ages";
import { type Named, percent, type Whereabouts } from "../book";
import { named } from "../languages";
import { own, progress } from "../library";
import { useMe } from "../me";
import { finishedEarly, forgetEarly, keepPlace, setFinished } from "../place";
import { Collect } from "./collections";
import { MenuWindow } from "./covering";
import { replace, to, useScroll } from "../route";
import type { Comic, OpenComic, Spot, Tag } from "../types";
import { BookLights, ComicMarks } from "./bookmarks";
import { BookContents } from "./chapters";
import { Rate } from "../stars";
import { TitleHistory } from "./history";
import { MoreLike } from "./like";
import { Keep } from "./offline";
import { AgePicker, TagPicker } from "./tags";
import { Doom } from "./trash";

const DAY = new Intl.DateTimeFormat(locale(), { dateStyle: "medium" });

/** "5 March 1994" or "March 1994", as it is written here. */
const dayOf = (text: string) => {
  const [year, month, day] = text.split("-").map(Number) as [number, number, number?];
  return new Intl.DateTimeFormat(locale(), { year: "numeric", month: "long", ...(day && { day: "numeric" }) }).format(new Date(year, month - 1, day ?? 1));
};
/** Its pages elsewhere. */
function Elsewhere({ comic: c }: { comic: OpenComic }) {
  const book = /^\d+/.exec(c.ids?.goodreads ?? "")?.[0], links: [string, string][] = book ? [["Goodreads", `https://www.goodreads.com/book/show/${book}`]] : [];
  try {
    const web = c.web ? new URL(c.web) : null;
    if (web && /^https?:$/.test(web.protocol)) links.push([web.hostname.replace(/^www\./, ""), web.href]);
  } catch { /* no address after all */ }
  return links.length ? <Fact name={t("Links")}>{links.map(([name, href], i) => [i > 0 && ", ", <a key={href} href={href} target="_blank" rel="noopener noreferrer">{name}</a>])}</Fact> : null;
}

const Links = ({ kind, names }: { kind: string; names: string[] }) => (
  <>{names.map((name, i) => [i > 0 && ", ", <a key={name} href={kind === "author" ? to("authors", name) : to("library", kind, name)}>{name}</a>])}</>
);

const Fact = ({ name, children }: { name: string; children: ComponentChildren }) => <><dt>{name}</dt><dd>{children}</dd></>;

/** The admin's own tags, which only the admin gets, and then those of the file. A name that is in both is shown once. */
function Tags({ ids, labels }: { ids: string[]; labels: string[] }) {
  const { data } = useLoad<Tag[]>(ids.length ? "tags" : "");
  const own = ids.length ? (data ?? []).filter((x) => ids.includes(x.id)) : [];
  const names = new Set(own.map((x) => x.name.toLowerCase()));
  const links = [...own.map((x) => ({ key: x.id, name: x.name, href: to("library", "tag", x.id) })),
    ...labels.filter((g) => !names.has(g.toLowerCase())).map((g) => ({ key: `label:${g}`, name: g, href: to("library", "label", g) }))];
  return <>{links.map(({ key, name, href }, i) => [i > 0 && ", ", <a key={key} href={href}>{name}</a>])}</>;
}

const ROLES: [string, string][] = [["Writer", t("Writer")], ["Penciller", t("Pencils")], ["Inker", t("Inks")], ["Colorist", t("Colors")],
  ["Letterer", t("Letters")], ["CoverArtist", t("Cover")], ["Editor", t("Editor")]];

/** Who made it: by what each did when the file says, the others as plain authors. */
function Credits({ authors, roles }: { authors: string[]; roles: Record<string, string[]> }) {
  const plain = authors.filter((name) => !own(roles, name));
  const done = ROLES.map(([role, label]) => [label, authors.filter((name) => own(roles, name)?.includes(role))] as const)
    .filter(([, names]) => names.length);
  return (
    <>
      {!!done.length && (
        <dl class="credits">
          {done.map(([label, names]) => [<dt key={label}>{label}</dt>, <dd key={`${label}:`}><Links kind="author" names={names} /></dd>])}
        </dl>
      )}
      {!!plain.length && <p><Say text="by <who></who>" who={() => <Links kind="author" names={plain} />} /></p>}
    </>
  );
}

/** What goes on with this title, beside the buttons, as one of them started it. */
const Going = ({ text, then, label, done = 0, of = 0 }: { text: string; then?: string; label?: string; done?: number; of?: number }) => (
  <div class="going">
    <p>{text}{then && ` ${then}`}</p>
    {!!of && <progress max={of} value={done} aria-label={label} />}
  </div>
);

/** The buttons and the question take each other's place, so the second click of a double one would land on something else. */
const once = (e: MouseEvent) => { if (e.detail > 1) { e.preventDefault(); e.stopPropagation(); } };

export function ComicPage({ id }: { id: string }) {
  const { data: c, error, reload } = useLoad<OpenComic>(`comics/${encodeURIComponent(id)}`);
  const [problem, setProblem] = useState(""), [asking, setAsking] = useState(false), [deleting, setDeleting] = useState(false), [busy, setBusy] = useState(false), [pressed, setPressed] = useState(false);
  const { me, library, pick } = useMe(), unread = useReturn(asking), remover = useReturn(deleting);
  const [loading, setLoading] = useState(false), loader = useReturn(loading);
  const coming = !!c && !c.missing && (c.finding && (c.state === "queued" || c.state === "processing") || c.guided?.state === "waiting" || c.guided?.state === "processing");
  useEffect(() => {
    if (!coming || deleting) return;       // it can be gone by then
    const timer = setInterval(() => { if (!document.hidden) void reload(); }, 5_000);
    return () => clearInterval(timer);
  }, [coming, deleting, id]);
  const { data: within, reload: again } = useLoad<Whereabouts>(c?.kind === "book" && !c.missing ? `comics/${encodeURIComponent(id)}/progress` : "");
  useScroll(!!c);
  // It says once that closing it near the end finished it
  const early = c?.finished ? finishedEarly(id) : undefined;
  useEffect(() => () => forgetEarly(id), [id]);
  // Its series and genres are those of its own library
  useEffect(() => { if (c && c.library !== library && me.libraries.some((l) => l.id === c.library)) pick(c.library); }, [c?.library, me]);
  if (error && !coming) return <Notice title={t("This comic did not open")}><p>{error}</p><a class="button" href="#/library">{t("Library")}</a></Notice>;
  if (!c) return null;

  const send = async (path: string, method: "PUT" | "POST", body?: unknown) => {
    try {
      await api(`comics/${c.id}/${path}`, { method, body });
      setProblem("");
    } catch (e) {
      setProblem((e as Error).message);
    }
    await reload();
    if (path === "hidden") focusTitle();      // the button can be gone
  };
  const carry = async () => {
    const file = `comics/${c.id}/file?details=true`;
    try {
      await api(`${file}&look=true`);       // first, as a download could not say what is wrong
      setProblem("");
      Object.assign(document.createElement("a"), { href: `/api/${file}`, download: "" }).click();
    } catch (e) {
      setProblem((e as Error).message);
    }
  };
  const finish = async (finished: boolean, place?: Spot) => {
    setBusy(true);
    try {
      await (place ? keepPlace(c.id, place) : setFinished(c.id, finished));
      if (!place) forgetEarly(c.id);
      setProblem("");
    } catch (e) {
      setProblem((e as Error).message);
    }
    await Promise.all([reload(), again()]);
    setBusy(false);
    if (!finished) setAsking(false);      // not before, or the old buttons would show for a moment
    focusTitle();
  };
  const pages = c.page_count || c.pages.length, unreadable = c.pages.filter((p) => p.width === 0).length, whole = c.unsure_pages - unreadable;       // those that could not be read are among the unsure ones
  const waits = !c.missing && (c.state === "queued" || c.state === "processing"), before = c.pages.some((p) => p.mode);
  const columns = c.magazine && !c.missing && (c.guided?.state === "waiting" || c.guided?.state === "processing");
  const meanwhile = before ? t("The ones from before are used meanwhile.") : t("You can read full pages meanwhile.");
  const readable = !!c.pages.length, book = c.kind === "book";
  const published = [c.publisher, c.published ? dayOf(c.published) : c.year].filter(Boolean).join(", ");
  return (
    <>
    <article class="item">
      <Cover key={c.cover_version} comic={{ ...c, page_count: pages }} width={800} />
      <div>
        <h1>{c.title}</h1>
        {c.series && <p><a href={to("series", c.series_key)}>{c.series}</a>{c.series_index !== null && ` ${c.count ? t("#{{number}} of {{total}}", { number: String(c.series_index), total: String(c.count) }) : `#${c.series_index}`}`}</p>}
        <Credits authors={c.authors} roles={c.kind === "book" ? {} : c.roles} />
        {c.state === "failed" && <p class="problem">{t("This comic could not be processed: {{why}}", { why: heard(c.error ?? "") })}</p>}
        {c.state === "done" && !book && !c.magazine && me.fix && (c.error || (pressed && !c.finding && c.finder_problem)) && (
          <p class="problem">
            {c.error ? t("The panels could not be found again: {{why}}.", { why: heard(c.error).replace(/\.$/, "") }) : t("The panel finder did not start: {{why}}.", { why: heard(c.finder_problem!).replace(/\.$/, "") })} {t("The ones from before are kept.")}
          </p>
        )}
        {early && !asking && (
          <p class="asking early">
            <span role="status">{book ? t("Marked as finished, near its end.") : early.left ? t("Marked as finished, {{count}} pages left.", { count: early.left }) : t("Marked as finished, on its last page.")}</span>
            <button class="button" disabled={busy} onClick={() => finish(false, early.spot)}>{t("Keep my place")}</button>
          </p>
        )}
        {/* In place of the buttons, so that it is seen, and nothing offers to go on meanwhile */}
        {asking ? (
          <p class="asking" onClickCapture={once}>
            <span>{t("This forgets your place.")}</span>
            <button class="button" disabled={busy} onClick={() => finish(false)}>{t("Mark as unread")}</button>
            <button class="button" ref={focused} disabled={busy} onClick={() => setAsking(false)}>{t("Keep it")}</button>
          </p>
        ) : (
          <div class="actions" onClickCapture={once}>
            {readable && <a class="button main" href={to("read", c.id)}>{c.finished ? t("Read again") : c.place ? t("Continue reading") : t("Read")}</a>}
            {readable && !c.finished && !!c.place && <a class="button" href={to("read", c.id, "start")}>{t("Read from beginning")}</a>}
            {c.state === "failed" && me.fix && <button class="button" onClick={() => send("process", "POST")}>{t("Try again")}</button>}
            {waits && !c.finding && me.fix && <button class="button" onClick={() => send("process", "POST")}>{t("Find panels")}</button>}
            {c.state === "done" && !book && !c.magazine && !c.missing && me.fix && <button class="button" onClick={() => { setPressed(true); void send("process", "POST"); }}>{t("Find panels again")}</button>}
            {c.magazine && !c.missing && me.fix && c.guided?.state !== "waiting" && c.guided?.state !== "processing" && (c.guided || me.admin) && <button class="button" onClick={() => send("guided", "POST")}>{c.guided?.state === "done" ? t("Find columns again") : t("Find columns")}</button>}
            {!c.finished && <button class="button" disabled={busy} onClick={() => finish(true)}>{t("Mark as finished")}</button>}
            {c.place && <button class="button" ref={unread} disabled={busy} onClick={() => { setDeleting(false); setAsking(true); }}>{t("Mark as unread")}</button>}
            {c.hidden && <button class="button" onClick={() => send("hidden", "PUT", { hidden: false })}>{t("Show on Home")}</button>}
            {me.edit && <a class="button" href={to("edit", c.id)} onClick={(e) => { e.preventDefault(); openEdit(c.id); }}>{t("Edit details")}</a>}
            {me.download && !c.missing && <button class="button" ref={loader} aria-haspopup="dialog" onClick={() => setLoading(true)}>{t("Download")}</button>}
          </div>
        )}
        {waits && c.finding && (c.state === "processing"
          ? <Going done={c.pages_done} of={pages} text={t("Finding panels, {{done}} of {{count}} pages.", { done: String(c.pages_done), count: String(pages) })} label={t("Finding panels")} then={meanwhile} />
          : <Going text={t("Waiting to find panels.")} then={meanwhile} />)}
        {columns && (c.guided!.state === "processing" && c.guided!.count
          ? <Going done={c.guided!.done} of={c.guided!.count} text={t("Finding columns, {{done}} of {{count}} pages.", { done: String(c.guided!.done), count: String(c.guided!.count) })} label={t("Finding columns")} />
          : <Going text={t("Waiting to find columns.")} />)}
        {loading && (
          <MenuWindow title={t("Download")} label={t("Download")} onClose={() => setLoading(false)}>
            <a class="button" href={`/api/comics/${c.id}/file`} download onClick={() => setLoading(false)}>{t("The file as it is")}</a>
            <button type="button" class="button" onClick={() => { setLoading(false); void carry(); }}>{t("With details")}</button>
            <p>{t("With details, you get a copy that has the title, series and the rest as they are here, for other apps.")}</p>
          </MenuWindow>
        )}
        <div class="pickers">
          <Collect comics={[c.id]} library={c.library} />
          {me.admin && <TagPicker comics={[c]} onChange={reload} />}
          {me.admin && <AgePicker comics={[c]} onChange={reload} />}
          {me.admin && !c.missing && !deleting && <button class="button" ref={remover} onClick={() => setDeleting(true)}>{t("Delete")}</button>}
        </div>
        {deleting && (
          <div class="collect"><Doom comics={[c]} onClose={() => setDeleting(false)} onDone={(refused) => {
            if (!refused.length) return replace("#/library");
            setProblem(`${heard(refused[0]!.problem)}.`);
            setDeleting(false);
          }} /></div>
        )}
        {problem && <p class="problem" role="alert">{problem}</p>}
        <div class="told">
          <dl>
            <Fact name={t("Progress")}>
              {c.finished ? t("Finished {{date}}", { date: DAY.format(c.finished * 1000) })
                : c.place ? book ? <InBook place={c} at={within?.now} of={within?.entries} /> : t("{{percent}}%, page {{page}} of {{total}}", { percent: String(Math.round(progress({ ...c, page_count: pages }) * 100)), page: String(c.place.page + 1), total: String(pages) }) : t("Not started")}
            </Fact>
            <Fact name={t("Rating")}><Rate comic={c} onChange={reload} /></Fact>
            {published && <Fact name={t("Published")}>{published}</Fact>}
            {!!c.genres.length && <Fact name={t("Genres")}><Links kind="genre" names={c.genres} /></Fact>}
            {!!(c.tags.length || c.labels?.length) && <Fact name={t("Tags")}><Tags ids={c.tags} labels={c.labels ?? []} /></Fact>}
            {!!c.characters?.length && <Fact name={t("Characters")}><Links kind="character" names={c.characters} /></Fact>}
            {!!c.teams?.length && <Fact name={t("Teams")}><Links kind="team" names={c.teams} /></Fact>}
            {!!c.arcs?.length && <Fact name={t("Story arcs")}>{c.arcs.map((arc, i) => {
              const link = () => <a key={arc} href={to("library", "arc", arc)}>{arc}</a>, number = c.arc_numbers?.[arc];
              return [i > 0 && ", ", number ? <Say key={arc} text="<arc></arc>, part {{number}}" values={{ number: String(number) }} arc={link} /> : link()];
            })}</Fact>}
            {c.language && <Fact name={t("Language")}><a href={to("library", "language", c.language)}>{named(c.language)}</a></Fact>}
            {c.isbn && <Fact name={t("ISBN")}>{c.isbn}</Fact>}
            <Elsewhere comic={c} />
            {c.age !== null && <Fact name={t("Age rating")}>{ageName(c.age)}</Fact>}
            {c.magazine && <Fact name={t("Kind")}>{t("Magazine")}</Fact>}
            {book ? (within?.entries ?? 0) > 1 && <Fact name={t("Chapters")}>{within!.entries}</Fact> : !!pages && <Fact name={t("Pages")}>{whole > 0 ? t("{{pages}}, {{count}} shown whole", { pages: String(pages), count: whole }) : pages}
              {unreadable > 0 && <span class="problem"> {t("{{count}} pages could not be read.", { count: unreadable })}</span>}</Fact>}
            {c.magazine && (c.guided?.state === "done" || c.guided?.state === "failed") && (
              <Fact name={t("Columns")}>
                {c.guided.state === "done" ? t("Found.") : <span class="problem">{t("The columns could not be found: {{why}}.", { why: heard(c.guided.error).replace(/\.$/, "") })}</span>}
              </Fact>
            )}
            {waits && !c.finding && (
              <Fact name={t("Panels")}>
                {before ? t("Not found again yet.") : t("Not found yet.")} {meanwhile}
                {c.finder_problem && <span class="problem"> {t("The panel finder did not start: {{why}}.", { why: heard(c.finder_problem).replace(/\.$/, "") })}</span>}
              </Fact>
            )}
            {!book && <Fact name={t("Reads")}>{me.fix ? <Direction value={c.direction} onChange={(direction) => send("direction", "PUT", { direction })} />
              : c.direction === "rtl" ? t("Right to left") : t("Left to right")}</Fact>}
            {readable && book && me.edit && <BookContents book={c} onChange={() => void again()} />}
            {readable && <Fact name={t("Offline")}><Keep comic={c} /></Fact>}
          </dl>
          {c.description && <p class="about" translate>{c.description}</p>}
        </div>
        <TitleHistory comic={c} />
        <ComicMarks comic={c} names={within?.marks} onChange={reload} />
        <BookLights book={c} onChange={reload} />
      </div>
    </article>
    {!c.missing && <MoreLike comic={c} />}
    </>
  );
}

/** "12%, The storm (3 of 24)". The names are those of the contents. */
function InBook({ place, at, of = 0 }: { place: Comic; at?: Named | null; of?: number }) {
  const share = percent(place.place?.share ?? at?.share ?? progress(place));
  return <>{at?.title && of > 1 ? t("{{percent}}, {{title}} ({{number}} of {{total}})", { percent: share, title: at.title, number: String(at.entry + 1), total: String(of) }) : share}</>;
}
