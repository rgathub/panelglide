import { t } from "../i18n";
import { useEffect, useRef, useState } from "preact/hooks";
import { Cover } from "../cards";
import { isAway, openComic } from "../kept";
import { replace, to } from "../route";
import { Rate } from "../stars";
import { api } from "../api";
import { listFor, nextIn, orderOf } from "../lists";
import type { Collection, OpenComic } from "../types";

export function End({ comic, onRate, onNext, onBack, onClose }: { /** Before the next one opens. */ onNext: () => void; comic: OpenComic; onRate: (stars: number | null) => void; onBack: () => void; onClose: () => void }) {
  const [following, setFollowing] = useState<OpenComic | null>(null);
  const button = useRef<HTMLAnchorElement>(null), [list, setList] = useState("");
  useEffect(() => {
    let here = true;
    const show = (c: OpenComic) => { if (here) setFollowing(c); };
    const usual = () => { if (comic.next) openComic(comic.next).then(show, () => {}); };
    const from = listFor();
    if (!from || isAway()) usual();
    else {
      void (async () => {
        const inside = nextIn(orderOf(from) ?? (await api<Collection[]>("collections")).find((c) => c.id === from), comic.id);
        if (!inside) return usual();
        for (const id of inside.next) {       // the first whose file is there
          const c = await openComic(id);
          if (c.missing) continue;
          if (here) setList(inside.name);
          return show(c);
        }
      })().catch(usual);
    }
    return () => { here = false; };
  }, [comic.id, comic.next]);
  useEffect(() => button.current?.focus(), [following]);
  return (
    <div class="message" role="dialog" aria-label={t("Finished")}>
      <p>{t("You finished {{title}}", { title: comic.title })}</p>
      {!isAway() && <Rate comic={comic} onChange={onRate} />}
      {following && <Cover comic={following} />}
      {following && <h2>{list ? t("Next in {{list}}: {{title}}", { list, title: following.title }) : t("Next: {{title}}", { title: following.title })}</h2>}
      <div class="actions">
        {/* Replaces this comic in the history, so that Close still leaves the reader */}
        {following && (
          <a ref={button} class="button main" href={to("read", following.id)}
            onClick={(e) => { e.preventDefault(); onNext(); replace(to("read", following.id)); }}>{t("Read next")}</a>
        )}
        <button class="button" onClick={onBack}>{t("Back")}</button>
        <button class="button" onClick={onClose}>{t("Close")}</button>
        {!following && <a class="button" href="#/">{t("Home")}</a>}
      </div>
    </div>
  );
}
