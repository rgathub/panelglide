import type { ComponentChildren } from "preact";
import { useState } from "preact/hooks";
import { api, useLoad } from "../api";
import { condition, Cover, Direction, Notice } from "../cards";
import { progress } from "../library";
import { dropPlace } from "../place";
import { Collect } from "./collections";
import { to, useScroll } from "../route";
import type { OpenComic } from "../types";

const DAY = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" });

const Links = ({ kind, names }: { kind: string; names: string[] }) => (
  <>{names.map((name, i) => [i > 0 && ", ", <a key={name} href={kind === "author" ? to("authors", name) : to("library", kind, name)}>{name}</a>])}</>
);

const Fact = ({ name, children }: { name: string; children: ComponentChildren }) => <><dt>{name}</dt><dd>{children}</dd></>;

export function ComicPage({ id }: { id: string }) {
  const { data: c, error, reload } = useLoad<OpenComic>(`comics/${encodeURIComponent(id)}`);
  const [problem, setProblem] = useState(""), [asking, setAsking] = useState(false);
  useScroll(!!c);
  if (error) return <Notice title="This comic did not open"><p>{error}</p><a class="button" href="#/library">Library</a></Notice>;
  if (!c) return null;

  const send = async (path: string, method: "PUT" | "POST", body?: unknown) => {
    setAsking(false);
    if (path === "finished") dropPlace(c.id);
    try {
      await api(`comics/${c.id}/${path}`, { method, body });
      setProblem("");
    } catch (e) {
      setProblem((e as Error).message);
    }
    await reload();
  };
  const pages = c.page_count || c.pages.length;
  const readable = !!c.pages.length;
  const published = [c.publisher, c.year].filter(Boolean).join(", ");
  return (
    <article class="item">
      <Cover key={c.cover_version} comic={{ ...c, page_count: pages }} width={800} />
      <div>
        <h1>{c.title}</h1>
        {c.series && <p><a href={to("series", c.series_key)}>{c.series}</a>{c.series_index !== null && ` #${c.series_index}`}</p>}
        {!!c.authors.length && <p>by <Links kind="author" names={c.authors} /></p>}
        {c.state === "failed" && <p class="problem">This comic could not be processed: {c.error}</p>}
        <div class="actions">
          {readable && <a class="button main" href={to("read", c.id)}>{c.finished ? "Read again" : c.place ? "Continue reading" : "Read"}</a>}
          {c.state === "failed" && <button class="button" onClick={() => send("process", "POST")}>Try again</button>}
          {!c.finished && <button class="button" onClick={() => send("finished", "PUT", { finished: true })}>Mark as finished</button>}
          {c.place && !asking && <button class="button" onClick={() => setAsking(true)}>Mark as unread</button>}
        </div>
        <Collect comic={c.id} />
        {asking && (
          <p class="asking">
            <span>This forgets your place.</span>
            <button class="button" onClick={() => send("finished", "PUT", { finished: false })}>Mark as unread</button>
            <button class="button" onClick={() => setAsking(false)}>Keep it</button>
          </p>
        )}
        {problem && <p class="problem" role="alert">{problem}</p>}
        <dl>
          <Fact name="Progress">
            {c.finished ? `Finished ${DAY.format(c.finished * 1000)}`
              : c.place ? `${Math.round(progress({ ...c, page_count: pages }) * 100)}%, page ${c.place.page + 1} of ${pages}` : "Not started"}
          </Fact>
          {published && <Fact name="Published">{published}</Fact>}
          {!!c.tags.length && <Fact name="Genres"><Links kind="genre" names={c.tags} /></Fact>}
          {!!pages && <Fact name="Pages">{pages}{!!c.unsure_pages && `, ${c.unsure_pages} shown whole`}</Fact>}
          {c.state !== "failed" && condition(c) && <Fact name="Panels">Not found yet. You can read full pages meanwhile.</Fact>}
          <Fact name="Reads"><Direction value={c.direction} onChange={(direction) => send("direction", "PUT", { direction })} /></Fact>
        </dl>
        {c.description && <p class="about">{c.description}</p>}
      </div>
    </article>
  );
}
