/** More like this, on a title's page. It loads after the rest, and is not there when nothing is alike. */
import { t } from "../i18n";
import { useLoad } from "../api";
import { Card } from "../cards";
import { listed } from "../opened";
import type { Comic } from "../types";
import { Covering } from "./covering";

export function MoreLike({ comic }: { comic: Comic }) {
  const { data, reload } = useLoad<Comic[]>(`comics/${encodeURIComponent(comic.id)}/like`);
  if (!data?.length) return null;
  return (
    <section class="alike" aria-label={t("More like this")}>
      <h2>{t("More like this")}</h2>
      <Covering comics={data} reload={reload}>
        <div class="alike-row" onClickCapture={() => listed(data.map((c) => c.id))}>{data.map((c) => <Card key={c.id} comic={c} text />)}</div>
      </Covering>
    </section>
  );
}
