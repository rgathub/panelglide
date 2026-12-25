/** Languages, which are kept as codes, by name. */
import { locale } from "./i18n";
const CODES = ("aa ab ae af ak am an ar as av ay az ba be bg bi bm bn bo br bs ca ce ch co cr cs cu cv cy da de dv dz ee el en eo es et eu fa ff fi fj fo fr fy ga gd gl gn gu gv ha he hi ho hr ht hu hy hz "
  + "ia id ie ig ii ik io is it iu ja jv ka kg ki kj kk kl km kn ko kr ks ku kv kw ky la lb lg li ln lo lt lu lv mg mh mi mk ml mn mr ms mt my na nb nd ne ng nl nn no nr nv ny oc oj om or os pa pi pl ps pt qu rm rn ro ru rw "
  + "sa sc sd se sg si sk sl sm sn so sq sr ss st su sv sw ta te tg th ti tk tl tn to tr ts tt tw ty ug uk ur uz ve vi vo wa wo xh yi yo za zh zu").split(" ");
/** Those that Chrome has no names for, in any language. */
const UNNAMED = new Map(Object.entries({
  aa: "Afar", ab: "Abkhazian", ae: "Avestan", av: "Avaric", ba: "Bashkir", bi: "Bislama", bo: "Tibetan", ce: "Chechen", ch: "Chamorro", cr: "Cree",
  cu: "Church Slavic", cv: "Chuvash", dz: "Dzongkha", ff: "Fula", fj: "Fijian", gv: "Manx", ho: "Hiri Motu", hz: "Herero", ie: "Interlingue",
  ii: "Sichuan Yi", ik: "Inupiaq", io: "Ido", iu: "Inuktitut", kg: "Kongo", ki: "Kikuyu", kj: "Kuanyama", kl: "Kalaallisut", kr: "Kanuri",
  ks: "Kashmiri", kv: "Komi", kw: "Cornish", li: "Limburgish", lu: "Luba-Katanga", mh: "Marshallese", na: "Nauru", nd: "North Ndebele", ng: "Ndonga",
  nr: "South Ndebele", nv: "Navajo", oj: "Ojibwa", os: "Ossetic", pi: "Pali", rn: "Rundi", sc: "Sardinian", se: "Northern Sami", sg: "Sango",
  ss: "Swati", ty: "Tahitian", ve: "Venda", vo: "Volapük", za: "Zhuang",
}));
function nameOf(code: string, names: () => Intl.DisplayNames) {
  let name: string | undefined;
  try {
    name = names().of(code);
  } catch { /* not a code */ }
  return name && name !== code ? name : UNNAMED.get(code) ?? code;
}
const names = new Intl.DisplayNames([locale()], { type: "language" });

export const named = (code: string) => nameOf(code, () => names);
/** The name of a language in another one, or in itself. */
export const nameIn = (language: string, code: string) => nameOf(code, () => new Intl.DisplayNames([language], { type: "language" }));
/** All to choose from, by name, with those that are in use. */
export const languages = (used: string[]): [string, string][] =>
  [...new Set([...CODES, ...used.filter(Boolean)])].map((code): [string, string] => [code, named(code)]).sort((a, b) => a[1].localeCompare(b[1], locale()));
