/** Languages, which are kept as codes, by name. */
import { tongue } from "./i18n";
const CODES = ("aa ab ae af ak am an ar as av ay az ba be bg bi bm bn bo br bs ca ce ch co cr cs cu cv cy da de dv dz ee el en eo es et eu fa ff fi fj fo fr fy ga gd gl gn gu gv ha he hi ho hr ht hu hy hz "
  + "ia id ie ig ii ik io is it iu ja jv ka kg ki kj kk kl km kn ko kr ks ku kv kw ky la lb lg li ln lo lt lu lv mg mh mi mk ml mn mr ms mt my na nb nd ne ng nl nn no nr nv ny oc oj om or os pa pi pl ps pt qu rm rn ro ru rw "
  + "sa sc sd se sg si sk sl sm sn so sq sr ss st su sv sw ta te tg th ti tk tl tn to tr ts tt tw ty ug uk ur uz ve vi vo wa wo xh yi yo za zh zu").split(" ");
const names = new Intl.DisplayNames([tongue()], { type: "language" });

export const named = (code: string) => {
  try {
    return names.of(code) ?? code;
  } catch {
    return code;
  }
};
/** All to choose from, by name, with those that are in use. */
export const languages = (used: string[]): [string, string][] =>
  [...new Set([...CODES, ...used.filter(Boolean)])].map((code): [string, string] => [code, named(code)]).sort((a, b) => a[1].localeCompare(b[1], tongue()));
