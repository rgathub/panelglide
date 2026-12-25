import { useEffect, useRef, useState } from "preact/hooks";
import { Cover } from "../cards";
import { isAway, openComic } from "../kept";
import { replace, to } from "../route";
import { Rate } from "../stars";
import type { OpenComic } from "../types";

export function End({ comic, onRate, onNext, onBack, onClose }: { /** Before the next one opens. */ onNext: () => void; comic: OpenComic; onRate: (stars: number | null) => void; onBack: () => void; onClose: () => void }) {
  const [following, setFollowing] = useState<OpenComic | null>(null);
  const button = useRef<HTMLAnchorElement>(null);
  useEffect(() => {
    if (comic.next) openComic(comic.next).then(setFollowing, () => {});
  }, [comic.next]);
  useEffect(() => button.current?.focus(), [following]);
  return (
    <div class="message" role="dialog" aria-label="Finished">
      <p>You finished {comic.title}</p>
      {!isAway() && <Rate comic={comic} onChange={onRate} />}
      {following && <Cover comic={following} />}
      {following && <h2>Next: {following.title}</h2>}
      <div class="actions">
        {/* Replaces this comic in the history, so that Close still leaves the reader */}
        {following && (
          <a ref={button} class="button main" href={to("read", following.id)}
            onClick={(e) => { e.preventDefault(); onNext(); replace(to("read", following.id)); }}>Read next</a>
        )}
        <button class="button" onClick={onBack}>Back</button>
        <button class="button" onClick={onClose}>Close</button>
        {!following && <a class="button" href="#/">Home</a>}
      </div>
    </div>
  );
}
