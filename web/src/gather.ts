/** Sorts chosen or dropped files into comics, each with the cover and metadata.opf from its folder. */
import { t } from "./i18n";
import { namesAs, namesIn } from "./grid";

/** A file and the folders it was in, such as "Alan Moore/Lost Girls (12)/". Empty for a single file. */
export type Found = { folder: string; file: File };
export type Group = { file: File; folder: string; cover: File | null; opf: File | null };
/** As typed. */
export type Fields = { title: string; authors: string; series: string; series_index: string };
/** What the server gets for the folder and details of a comic. */
export type Sent = { title: string; authors: string[]; series: string; series_index: number | null; guessed: (keyof Fields)[] };
/** What the files say, with the authors told apart: a name can have a comma in it. */
export type Known = { title: string; authors: string[]; series: string; series_index: number | null };

export const isEpub = (file: File) => /\.epub$/i.test(file.name);

const KINDS = { comic: /\.(cbz|cbr|epub)$/i, picture: /\.(jpe?g|png|webp)$/i, opf: /\.opf$/i };
/** Files that systems leave in folders, not worth a word. */
const SYSTEM = /(^|\/)(\.|__MACOSX\/|@eaDir\/|thumbs\.db$|desktop\.ini$)/i;

/** The one with this name, or the only one. */
const pick = (files: File[], kind: RegExp, name: RegExp) => {
  const some = files.filter((f) => kind.test(f.name));
  return some.find((f) => name.test(f.name)) ?? (some.length === 1 ? some[0]! : null);
};
const besideOf = (files: File[]) => ({ cover: pick(files, KINDS.picture, /^cover\./i), opf: pick(files, KINDS.opf, /^metadata\.opf$/i) });

/** A folder with one comic gives it the files beside it. With several, nobody can tell whose they are. */
export function gather(found: Found[]): { groups: Group[]; unused: Found[] } {
  const folders = new Map<string, File[]>(), groups: Group[] = [], unused: Found[] = [];
  for (const { folder, file } of found) {
    if (!SYSTEM.test(folder + file.name)) folders.set(folder, [...(folders.get(folder) ?? []), file]);
  }
  for (const [folder, files] of folders) {
    const comics = files.filter((f) => KINDS.comic.test(f.name));
    const { cover, opf } = comics.length === 1 ? besideOf(files) : { cover: null, opf: null };
    for (const file of comics) groups.push({ file, folder, cover, opf });
    unused.push(...files.filter((f) => !comics.includes(f) && f !== cover && f !== opf).map((file) => ({ folder, file })));
  }
  return { groups, unused };
}

/** A picture that can be a cover. */
export const isPicture = (file: File) => KINDS.picture.test(file.name) || /^image\/(jpeg|png|webp)$/.test(file.type);

/** The cover and metadata.opf among files without a comic, for the only comic there is. */
export const beside = (files: File[]) => besideOf(files);

const clean = (s: string) => s.replace(/_/g, " ").replace(/\s+/g, " ").trim();

/** What the names tell, as the server reads them. Calibre's folders are "Author/Title (12)/Title - Author.cbz". */
export function fromNames(folder: string, name: string): Known {
  const parts = folder.split("/").filter(Boolean), calibre = /^(.+) \(\d+\)$/.exec(parts.at(-1) ?? ""), above = clean(parts.at(-2) ?? "");
  let title = clean(name.replace(KINDS.comic, "")), author = "";
  if (calibre && above && title.endsWith(` - ${above}`)) {       // not "Batman (2016)/Batman 001.cbz"
    author = above;
    title = clean(calibre[1]!);
  }
  const number = /^(.+?)[\s,:-]+(?:v|vol\.?|volume|#)\s*(\d+(?:\.\d+)?)\b/i.exec(title);
  return { title, authors: author ? [author] : [], series: number?.[1]!.trim() ?? "", series_index: number ? Number(number[2]) : null };
}

/** "Saga v02 - Some One" names its author, when that is one of these. Else it can be the title of the volume. */
export function credited(k: Known, authors: Iterable<string>): Known {
  const end = /^(.+\d) - ([^-]+)$/.exec(k.title), who = end && !k.authors.length && [...authors].find((a) => a.toLowerCase() === end[2]!.toLowerCase());
  return who ? { ...k, title: end[1]!, authors: [who] } : k;
}

const cut = (s: string, most: number) => [...s].slice(0, most).join("");
/** Not more than the server takes: what a file says about itself can be any length. */
export function fitting(k: Partial<Known>): Partial<Known> {
  return { ...k, ...(k.title && { title: cut(k.title, 500) }), ...(k.series && { series: cut(k.series, 500) }), ...(k.authors && { authors: k.authors.slice(0, 100).map((a) => cut(a, 200)) }) };
}

const DC = "http://purl.org/dc/elements/1.1/", OPF = "http://www.idpf.org/2007/opf";
/** What a metadata.opf says, only the fields it has. */
export function fromOpf(text: string): Partial<Known> {
  const doc = new DOMParser().parseFromString(text, "application/xml"), found: Partial<Known> = {};
  if (doc.querySelector("parsererror")) return found;
  const texts = (tag: string) => [...doc.getElementsByTagNameNS(DC, tag)].map((e) => e.textContent!.trim()).filter(Boolean);
  const meta = (name: string) => [...doc.getElementsByTagNameNS(OPF, "meta")].find((e) => e.getAttribute("name") === name)?.getAttribute("content")?.trim();
  const [title] = texts("title"), authors = texts("creator").filter((c) => c !== "Unknown"), series = meta("calibre:series");
  if (title) found.title = title;
  if (authors.length) found.authors = authors;
  // EPUB 3 has its own way to say it
  const all = [...doc.getElementsByTagNameNS(OPF, "meta")], of = all.find((e) => e.getAttribute("property") === "belongs-to-collection" && e.textContent!.trim());
  if (series || of) {
    const n = parseFloat((series ? meta("calibre:series_index")
      : all.find((e) => e.getAttribute("property") === "group-position" && e.getAttribute("refines") === `#${of!.id}`)?.textContent) ?? "");
    Object.assign(found, { series: series || of!.textContent!.trim(), series_index: Number.isFinite(n) ? n : null });
  }
  return fitting(found);
}

export const typed = (k: Known): Fields => ({ ...k, authors: namesAs(k.authors), series_index: k.series_index === null ? "" : String(k.series_index) });

/** What is wrong with the fields, if anything. */
export function wrong(f: Fields): string {
  if (!f.title.trim()) return t("The title cannot be empty");
  const n = Number(f.series_index);
  return f.series_index.trim() && !(n >= 0 && n <= 100_000) ? t("The number must be between 0 and 100000") : "";
}

/** For the server: what differs from what the files say was typed, the rest is guessed. */
export function toSend(known: Known, now: Fields): Sent {
  const was = typed(known), keys = Object.keys(was) as (keyof Fields)[], guessed = keys.filter((k) => now[k] === was[k]);
  return {
    title: now.title.trim(), series: now.series.trim(), series_index: now.series_index.trim() ? Number(now.series_index) : null,
    authors: guessed.includes("authors") ? known.authors : namesIn(now.authors), guessed,
  };
}

const part = (s: string) => s.replace(/[<>:"|?*\\/]/g, "_").replace(/^[\s.]+|[\s.]+$/g, "");
/** The folder a comic will get, as the server names it. */
export const place = (f: Fields) => [part(namesIn(f.authors).join(", ")), part(f.series), part(f.title) || "Comic"].filter(Boolean).join("/") + "/";
