import { heard } from "./heard";
import { t } from "./i18n";
import type { ComponentChildren } from "preact";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";
import { coverUrl, pageUrl } from "./api";
import { patiently, pause } from "./kept";
import { progress, rating, readOf } from "./library";
import { useMe } from "./me";
import { listed } from "./opened";
import { COVER_SIZES, settings } from "./settings";
import { Holder } from "./picking";
import { to } from "./route";
import { imageWidth } from "./steps";
import type { Comic, Direction as Reads, Shelf, Stop } from "./types";

function Bar({ comic }: { comic: Comic }) {
  const done = progress(comic);
  return done ? <i class={comic.finished ? "progress finished" : "progress"} style={{ width: `${done * 100}%` }} /> : null;
}

/** The width of each cover seen, for one unit of height, so that it has its place at once the next time. */
const shapes = new Map<string, number>();
const TALLEST = 0.5;      // a strip of a web comic would be as long as the page
const FLATTEST = 4, BROAD = 1.4;      // from there on a cover is as wide as two

const USUAL = COVER_SIZES.indexOf(1);
/** The picture for a cover on a shelf. Covers larger than usual need a sharper one, most of all on a phone, where they fill its width. */
const shelfWidth = () => (settings.covers <= USUAL ? 400
  : Math.min(800, imageWidth(Math.max(150 * COVER_SIZES[settings.covers]!, innerWidth > 720 ? 0 : innerWidth / (settings.covers > USUAL + 1 ? 1 : 2)), devicePixelRatio)));

let before: Promise<unknown> = Promise.resolve();
/** Whether a picture that failed comes after all. A picture does not say why it failed: if the server is busy, as with very large ones, it is asked again.
 * One picture at a time, or those of a whole shelf would leave no room for what others read. */
export async function comes(src: string, signal: AbortSignal) {
  const ask = () => fetch(src, { signal }), wait = async (ms: number) => { await pause(ms, signal); signal.throwIfAborted(); };
  let answer = await ask();
  if (answer.status === 429) {
    const mine = before.then(async () => { await wait(1000 + 1000 * Math.random()); return patiently(ask, () => {}, wait); });
    before = mine.catch(() => {});
    answer = await mine;
  }
  if (answer.ok) await answer.blob();       // all of it, so that it is in the browser's cache
  return answer.ok;
}

/** For a picture that asks again when it failed: `again` is its key, and `failed` its onError. It is `off` from then on until it comes, and `none` if it does not. */
function useComing(src: string) {
  const fresh = { src, again: 0, off: false, none: false }, [was, setWas] = useState(fresh), now = was.src === src ? was : fresh;      // of this picture, not of one before
  const leaving = useRef(new AbortController());
  useLayoutEffect(() => {
    const mine = leaving.current = new AbortController();
    return () => mine.abort();
  }, [src]);
  const failed = async () => {
    const { signal } = leaving.current;
    setWas({ ...now, off: true });
    const there = !now.again && await comes(src, signal).catch(() => false);
    if (!signal.aborted) setWas({ src, again: there ? 1 : now.again, off: !there, none: !there });      // with another key it would be loaded once more
  };
  return { ...now, failed };
}

/** A small picture beside something. Without one it is not there, or keeps its place if it `holds` it. With a text, that is shown instead. */
export function Picture({ src, holds, alt = "", style, ...rest }: { src: string; holds?: boolean; alt?: string; class?: string; style?: Record<string, string>; loading?: "lazy" }) {
  const { again, off, failed } = useComing(src), away = off && !alt;
  return <img key={again} {...rest} src={src} alt={alt} hidden={away && !holds} style={away && holds ? { ...style, visibility: "hidden" } : style} onError={() => void failed()} />;
}

/** A cover, in the shape of its picture. */
export function Cover({ comic, width = shelfWidth(), children }: { comic: Comic; width?: number; children?: ComponentChildren }) {
  const src = coverUrl(comic, width);
  const seen = coverUrl(comic, 0);      // the same for every width
  const [shape, setShape] = useState(shapes.get(seen));
  const { again, none, failed } = useComing(src);
  return (
    <span class={shape && shape >= BROAD && !none ? "cover broad" : "cover"} style={shape && !none ? { aspectRatio: String(shape) } : undefined}>
      {!none && !shape && <span class="no-cover soon" data-title={comic.title} aria-hidden="true" />}
      {none ? <span class="no-cover">{comic.title}</span> : (
        <img key={again} class="front" src={src} alt="" loading="lazy" onError={() => void failed()} onLoad={(e) => {
          const { naturalWidth: w, naturalHeight: h } = e.currentTarget;
          if (!w || !h) return;
          shapes.set(seen, Math.min(FLATTEST, Math.max(TALLEST, w / h)));
          setShape(shapes.get(seen));
        }} />
      )}
      {children}
      <Bar comic={comic} />
    </span>
  );
}

/** Only what is wrong or going on. Most comics can wait for the panel finder for good, as it can be off. */
const readShare = (c: Comic) => t("{{percent}}% read", { percent: Math.round(progress(c) * 100) });
export const condition = (c: Comic) =>
  c.missing ? t("File missing") : c.state === "failed" ? t("Failed") : c.state === "processing" ? t("Finding panels") : "";

/** `plain` has no buttons, and cannot be selected. With `stars`, it shows its rating. */
export function Card({ comic: c, text, plain, stars }: { comic: Comic; text?: boolean; plain?: boolean; stars?: boolean }) {
  const rated = stars ? rating(c) : null;
  const state = c.finished ? `, ${t("finished")}` : c.place ? `, ${readShare(c)}` : "";
  const card = (
    <a class="card" href={to("comic", c.id)} title={c.title} aria-label={c.title + state + (rated === null ? "" : `, ${t("{{stars}} of 5 stars", { stars: rated })}`)}>
      <Cover key={c.cover_version} comic={c}>{c.series_index !== null && <span class="number">#{c.series_index}</span>}{rated !== null && <span class="number rated">★ {rated}</span>}</Cover>
      {text && <small>{c.title}</small>}
      {text && <small>{condition(c) || c.authors.join(", ")}</small>}
    </a>
  );
  return plain ? card : <Holder name={c.title} comics={[c]}>{card}</Holder>;
}

const WIDEST = 1.9, NARROWEST = 0.6;      // there is room for the buttons

/** The panel where reading stopped. Opens the reader there. */
function StopCard({ comic: c, stop }: { comic: Comic; stop: Stop }) {
  const { box, width, height } = stop;
  const shown = box && width && height ? { ...box, shape: (box.w * width) / (box.h * height) } : null;
  if (shown && shown.shape > WIDEST) {
    const w = (shown.w * WIDEST) / shown.shape;
    Object.assign(shown, { x: shown.x + (shown.w - w) / 2, w, shape: WIDEST });
  } else if (shown && shown.shape < NARROWEST) {
    const w = Math.min(1, (shown.w * NARROWEST) / shown.shape);
    Object.assign(shown, { x: Math.min(1 - w, Math.max(0, shown.x + (shown.w - w) / 2)), w, shape: (shown.shape * w) / shown.w });
  }
  return (
    <Holder name={c.title} comics={[c]}><a class={shown ? "card stop" : "card"} href={to("read", c.id)} aria-label={`${t("Continue reading {{title}}", { title: c.title })}, ${c.kind === "book" ? readShare(c) : t("page {{page}}", { page: stop.page + 1 })}`}
      style={shown ? { aspectRatio: String(shown.shape) } : undefined}>
      {shown ? (
        <>
          <Picture src={pageUrl(c, stop.page, imageWidth((240 * Math.max(1, COVER_SIZES[settings.covers]!) * shown.shape) / shown.w, devicePixelRatio))} style={{
            width: `${100 / shown.w}%`, height: `${100 / shown.h}%`,
            left: `${(-100 * shown.x) / shown.w}%`, top: `${(-100 * shown.y) / shown.h}%`,
          }} />
          <span class="name">{c.title}</span>
          <Bar comic={c} />
        </>
      ) : <Cover comic={c}><span class="name">{c.title}</span></Cover>}
    </a></Holder>
  );
}

/** How far each shelf was moved, so that it is there again after a comic or the edit window. */
const moved = new Map<string, number>();

export function ShelfRow({ shelf, href }: { shelf: Shelf; /** Where its name leads. */ href?: string }) {
  const name = href ? shelf.name : heard(shelf.name), key = `${useMe().library}/${href ?? shelf.name}`, row = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => { row.current!.scrollLeft = moved.get(key) ?? 0; }, [key]);
  return (
    <section aria-label={name}>
      <div class="row" ref={row} onScroll={(e) => { moved.set(key, e.currentTarget.scrollLeft); }}
        onClickCapture={() => listed(shelf.comics.map((c) => c.id))}>
        {shelf.comics.map((c) => c.stop ? <StopCard key={c.id} comic={c} stop={c.stop} /> : <Card key={c.id} comic={c} />)}
      </div>
      <div class="ledge"><h2>{href ? <a href={href}>{name}</a> : name}</h2></div>
    </section>
  );
}

/** Several comics together, such as a series: their covers fanned out, and how many there are. `volumes` is the whole series, to show how far it is. */
export function Fan({ name, note, href, comics, volumes, photo }: { name: string; note?: string; href: string; comics: Comic[]; volumes?: Comic[]; /** Of the author, in place of the covers. */ photo?: string }) {
  const { read, of, state } = readOf(volumes ?? []), few = comics.length < 5;
  const from = `max(0px, 50% - (var(--slice) + ${comics.length - 1} * var(--fanned)) / 2)`;      // a few are in the middle
  return (
    <div class="stand"><a class="fan-card" href={href} title={name}>
      <span class={photo ? "fan solo pictured" : comics.length === 1 ? "fan solo" : "fan"}>
        {photo && <img class="portrait" src={photo} alt="" loading="lazy" />}
        {!photo && comics[0] && few && <Picture class="backdrop" src={coverUrl(comics[0], 200)} loading="lazy" />}
        {!photo && comics.slice(0, 6).map((c, i) => (
          <span key={c.id} class="slice" style={{ left: `calc(${few ? from : "0px"} + ${i} * var(--fanned))`, zIndex: 6 - i }}>
            <Cover comic={{ ...c, place: null, finished: null }} />
          </span>
        ))}
        <span class="number count">{comics.length.toLocaleString()}</span>
        {!!read && <span class={`progress ${state}`} style={{ width: `${(100 * read) / of}%` }} />}
      </span>
      <span class="name">{name}</span>
      <small>{note ?? [...new Set(comics.flatMap((c) => c.authors))].slice(0, 3).join(", ")}</small>
      {!!of && <small class="read-of">{state === "finished" ? t("Finished") : t("{{read}} of {{of}} read", { read, of })}</small>}
    </a></div>
  );
}

/** A `Fan` with the buttons of a cover. They are for all of its comics. */
export const Stack = (fan: Parameters<typeof Fan>[0]) => <Holder name={fan.name} comics={fan.comics} stack><Fan {...fan} /></Holder>;

type Choice<T extends string> = { label: string; value: T | null; choices: Record<T, string>; onChange: (value: T) => void };
export function Choose<T extends string>({ label, value, choices, onChange }: Choice<T>) {
  return (
    <span class="choose" role="group" aria-label={label}>
      {(Object.entries(choices) as [T, string][]).map(([key, text]) => (
        <button type="button" key={key} aria-pressed={key === value} onClick={() => { if (key !== value) onChange(key); }}>{text}</button>
      ))}
    </span>
  );
}

export const Direction = ({ value, onChange }: { value: Reads | null; onChange: (value: Reads) => void }) =>
  <Choose label={t("Reading direction")} value={value} onChange={onChange} choices={{ ltr: t("Left to right"), rtl: t("Right to left") }} />;

export function Notice({ title, children }: { title: string; children?: ComponentChildren }) {
  return <div class="notice"><h2>{title}</h2>{children}</div>;
}

/** Until a screen has what it shows, or why it does not have it. */
export const Unready = ({ title, error }: { title: string; error: string }) =>
  (error ? <Notice title={title}><p>{error}</p></Notice> : <p class="loading" role="status">{t("Loading")}</p>);

let shut: (() => void) | null = null;
/** Whether something beside others like it is open. Opening one closes the other. */
export function useOnly() {
  const [open, setOpen] = useState(false), [close] = useState(() => () => setOpen(false));
  useEffect(() => () => { if (shut === close) shut = null; }, []);
  return [open, (on: boolean) => {
    if (on && shut !== close) shut?.();
    shut = on ? close : shut === close ? null : shut;
    setOpen(on);
  }] as const;
}
/** Puts the keyboard in what was just opened. */
export const enter = (box: HTMLElement | null) => {
  if (!box || box.dataset.met) return;
  box.dataset.met = "1";
  box.querySelector<HTMLElement>("input, button")?.focus();
};

/** For the button that asks something: it has the focus again after the answer, if nothing else took it. */
export function useReturn(asking: boolean) {
  const button = useRef<HTMLButtonElement>(null), asked = useRef(false);
  useLayoutEffect(() => {
    if (asked.current && !asking && (!document.activeElement || document.activeElement === document.body)) button.current?.focus();
    asked.current = asking;
  }, [asking]);
  return button;
}
/** A `ref` for the answer that changes nothing, so that Enter twice is harmless. */
export const focused = (button: HTMLButtonElement | null) => button?.focus();

/** Once what had the focus is gone, reading goes on at the title. */
export const focusTitle = () => setTimeout(() => {
  const title = document.querySelector<HTMLElement>("main h1");
  if (!title || (document.activeElement && document.activeElement !== document.body)) return;
  title.tabIndex = -1;
  title.focus({ preventScroll: true });
});

/** A button that first asks. `what` names it for who cannot see what it stands beside. */
export function Asking({ button, what, sure, children, onYes }: { button: string; what?: string; sure: string; children: ComponentChildren; onYes: () => Promise<unknown> }) {
  const [asking, setAsking] = useState(false), [problem, setProblem] = useState(""), opener = useReturn(asking);
  if (!asking) return <button type="button" class="button" ref={opener} aria-label={what} onClick={() => { setAsking(true); setProblem(""); }}>{button}</button>;
  const yes = async () => {
    try {
      await onYes();
    } catch (e) {
      return setProblem((e as Error).message);
    }
    focusTitle();       // what was asked about is gone, and the button with it
  };
  return (
    <div class="asking">
      <span>{children}</span>
      <button type="button" class="button" onClick={yes}>{sure}</button>
      <button type="button" class="button" ref={focused} onClick={() => setAsking(false)}>{t("Cancel")}</button>
      {problem && <p class="problem" role="alert">{problem}</p>}
    </div>
  );
}

/** One field for a name. Says beside it why a name was refused. */
export function NameForm({ label, name = "", button, onName }: { label: string; name?: string; button: string; onName: (name: string) => Promise<unknown> }) {
  const field = useRef<HTMLInputElement>(null), [problem, setProblem] = useState("");
  return (
    <form onSubmit={async (e) => {
      e.preventDefault();
      try {
        await onName(field.current!.value);
        setProblem("");
        if (field.current) field.current.value = "";
      } catch (x) {
        setProblem((x as Error).message);
      }
    }}>
      <input ref={field} class="field" aria-label={label} placeholder={label} defaultValue={name} maxLength={100} required />
      <button class="button">{button}</button>
      {problem && <p class="problem" role="alert">{problem}</p>}
    </form>
  );
}

/** A library without comics, or without any that this user may see. */
export function Empty() {
  const { me } = useMe();
  if (me.admin && !me.libraries.length) {
    return (
      <Notice title={t("No libraries yet")}>
        <p>{t("Each folder in the comics folder can be a library, such as Manga with all its comics. Put your comics in one, then add it.")}</p>
        <a class="button" href="#/settings/libraries">{t("Add a library")}</a>
      </Notice>
    );
  }
  return me.admin ? (
    <Notice title={t("No comics yet")}>
      <p>{t("Put CBZ, CBR or EPUB files in the folder of this library, then press Rescan in Settings, Libraries.")}</p>
      <a class="button" href="#/settings/panels">{t("Open the panel finder")}</a>
      <a class="button" href="#/upload">{t("Upload")}</a>
    </Notice>
  ) : <Notice title={t("No comics for you yet")}><p>{t("Ask the admin which comics you can read.")}</p>{me.upload && <a class="button" href="#/upload">{t("Upload")}</a>}</Notice>;
}
