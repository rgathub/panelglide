/** Adding comics from this device. */
import { useEffect, useRef, useState } from "preact/hooks";
import { useLoad } from "../api";
import { Notice } from "../cards";
import { choose } from "../edit";
import { useMe, within } from "../me";
import { to, useScroll } from "../route";
import { type Item, Queue } from "../upload";
import { Leaving } from "./edit";

const size = (bytes: number) => (bytes < 1e9 ? `${Math.max(.1, bytes / 1e6).toFixed(bytes < 1e7 ? 1 : 0)} MB` : `${(bytes / 1e9).toFixed(1)} GB`);

function Line({ item: i, queue }: { item: Item; queue: Queue }) {
  const { answer } = i;
  return (
    <li>
      <span>
        {answer?.id ? <a href={to("comic", answer.id)}>{answer.name}</a> : answer?.name ?? i.file.name}
        {i.state === "waiting" && <small>Waiting, {size(i.file.size)}</small>}
        {i.state === "sending" && <small>{size(i.sent)} of {size(i.file.size)}</small>}
        {i.state === "checking" && <small>Checking</small>}
        {i.state === "done" && <small>{answer!.known ? "You already have this comic, so it was not added again" : answer!.id ? "Added" : "Added. You will see it once the admin has tagged it"}</small>}
        {i.state === "failed" && <small class="problem">{i.problem}</small>}
        {i.state === "sending" && <progress max={i.file.size || 1} value={i.sent} aria-label={`Sent of ${i.file.name}`} />}
      </span>
      <div>
        {i.again && <button type="button" class="button" aria-label={`Try ${i.file.name} again`} onClick={() => queue.retry(i.key)}>Try again</button>}
        {i.state !== "done" && i.state !== "checking" && <button type="button" class="button" aria-label={`Remove ${i.file.name}`} onClick={() => queue.remove(i.key)}>Remove</button>}
      </div>
    </li>
  );
}

export function Upload() {
  const { me, library } = useMe();
  if (!library || (!me.upload && !me.admin)) return <Notice title="You cannot upload comics"><p>{me.admin ? "Add a library first, under Settings, Libraries." : "Only the admin can change this."}</p><a class="button" href="#/library">Library</a></Notice>;
  return <Uploading />;
}

function Uploading() {
  const { me, library, lock } = useMe(), { data: about, error } = useLoad<{ problem: string | null; paused: boolean; hidden: boolean }>(within("uploads", library));
  const [, redraw] = useState(0), [over, setOver] = useState(false), input = useRef<HTMLInputElement>(null);
  const [queue] = useState(() => new Queue(library, () => redraw((n) => n + 1)));
  useScroll(true);
  useEffect(() => () => queue.stop(), []);
  const { items, left } = queue;
  useEffect(() => { lock(left); return () => lock(false); }, [left]);
  const here = me.libraries.find((l) => l.id === library)!, others = me.libraries.filter((l) => l.upload && l !== here).map((l) => l.name);
  const problem = !items.length && (about ? about.problem : error);     // later each file tells what went wrong
  const added = items.filter((i) => i.state === "done" && !i.answer!.known), failed = items.filter((i) => i.state === "failed").length;
  const seen = added.flatMap((i) => i.answer!.id ?? []);
  const drop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    if (e.dataTransfer?.files.length) queue.add(e.dataTransfer.files);
  };
  return (
    <div class="settings">
      <a class="back" href="#/library">Library</a>
      <h1>Upload to {here.name}</h1>
      {problem ? (
        <section>
          <p class="problem" role="alert">{problem}.</p>
          {!!others.length && <p>You can upload to {others.join(" and ")}. Choose it at the top.</p>}
        </section>
      ) : <section class={over ? "drop over" : "drop"} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={drop}>
        <p>CBZ and CBR files, up to 4 GB each. <span class="mouse">You can also drop them here.</span></p>
        {/* Without `accept`: phones do not know these kinds of files, and would not let them be chosen */}
        <input ref={input} type="file" multiple hidden aria-label="Files" onChange={(e) => {
          const { files } = e.currentTarget;
          if (files?.length) queue.add([...files]);
          e.currentTarget.value = "";
        }} />
        <button type="button" class="button main" onClick={() => input.current!.click()}>Choose files</button>
        {about?.hidden && <p><small>You see only comics with certain tags, so what you add may not show up for you until the admin has tagged it.</small></p>}
        {about?.paused && <p><small>Finding panels is paused. You can read full pages until {me.admin ? <a href="#/settings">you start it</a> : "the admin starts it"}.</small></p>}
      </section>}
      {!!items.length && (
        <section>
          <div role="status"><h2>{left ? `${items.filter((i) => i.state === "done").length} of ${items.length} done` : [`${added.length} added`, failed && `${failed} failed`].filter(Boolean).join(", ")}</h2></div>
          {left && <p>Keep this page open until they are done.</p>}
          <ul class="rows sending">{items.map((i) => <Line key={i.key} item={i} queue={queue} />)}</ul>
          {!left && !!seen.length && (
            <div class="actions">
              {me.edit && <button type="button" class="button main" onClick={() => choose(seen, "#/library")}>Edit details</button>}
              <a class="button" href="#/library">Show in the library</a>
            </div>
          )}
        </section>
      )}
      <Leaving changed={left} label="Stop the uploads?" text="Uploads are still going. What is not done yet is lost." stay="Stay here" go="Leave" />
    </div>
  );
}
