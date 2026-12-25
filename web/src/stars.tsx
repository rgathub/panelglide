/** Stars: one's own, and those of the files. */
import { t } from "./i18n";
import { useEffect, useState } from "preact/hooks";
import { api } from "./api";
import { enter, useOnly } from "./cards";
import type { Comic } from "./types";

const ALL = [1, 2, 3, 4, 5];
const named = (n: number) => t("{{count}} stars", { count: n });
type Rated = Pick<Comic, "id" | "stars" | "stars_file">;
const give = (comics: Rated[], stars: number | null) => api("stars", { method: "PUT", body: { comics: comics.map((c) => c.id), stars } });

/** Stars to look at, with parts of one. */
export const Stars = ({ value }: { value: number }) =>
  <span class="stars" role="img" aria-label={t("{{stars}} of 5 stars", { stars: value })} style={{ "--filled": `${value * 20}%` }} />;

/** One's own rating of a comic. The same star again takes it away. */
export function Rate({ comic, onChange }: { comic: Rated; onChange?: (own: number | null) => unknown }) {
  const [own, setOwn] = useState(comic.stars ?? null), [problem, setProblem] = useState("");
  useEffect(() => setOwn(comic.stars ?? null), [comic.id, comic.stars]);
  const press = async (n: number) => {
    const before = own, now = n === own ? null : n;
    setOwn(now);
    try {
      await give([comic], now);
      setProblem("");
    } catch (e) {
      setOwn(before);
      return setProblem((e as Error).message);
    }
    await onChange?.(now);
  };
  return (
    <span class="rate">
      <span role="group" aria-label={t("Your rating")}>
        {ALL.map((n) => (
          <button type="button" key={n} class={own !== null && n <= own ? "full" : ""} aria-label={named(n)} aria-pressed={n === own}
            title={n === own ? t("Remove your rating") : named(n)} onClick={() => press(n)}>★</button>
        ))}
      </span>
      {own === null && !!comic.stars_file && <small>{t("From the file")} <Stars value={comic.stars_file} /></small>}
      {problem && <span class="problem" role="alert">{problem}</span>}
    </span>
  );
}

/** One's own rating of one or more comics. */
export function StarPicker({ comics, onChange }: { comics: Rated[]; onChange: () => Promise<void> }) {
  const [open, setOpen] = useOnly(), [problem, setProblem] = useState("");
  const first = comics[0], same = !!first && comics.every((c) => c.stars === first.stars);
  useEffect(() => { if (!first) setOpen(false); }, [!first]);
  const put = async (stars: number | null) => {
    try {
      await give(comics, stars);
      setProblem("");
    } catch (e) {
      setProblem((e as Error).message);
    }
    await onChange();
  };
  return (
    <div class="collect">
      <button type="button" class="button" aria-expanded={open} disabled={!first} onClick={() => setOpen(!open)}>
        {t("Your rating")}{same && first.stars !== null && `: ${named(first.stars)}`}</button>
      {open && !!first && (
        <fieldset ref={enter} class="ages" aria-label={t("Your rating")}>
          {[...ALL, null].map((n) => (
            <button type="button" key={n} class="button" aria-pressed={same && first.stars === n} onClick={() => { if (!same || first.stars !== n) put(n); }}>{n === null ? t("Not rated") : named(n)}</button>
          ))}
          {problem && <p class="problem" role="alert">{problem}</p>}
        </fieldset>
      )}
    </div>
  );
}
