/** What an EPUB chosen for an upload is, read here before it is sent: a book or a comic, and its package document. */

/** The same quick look as the server's `is_comic`, which has the last word. */
const PICTURES = 8, TIMES = 5, PICTURE = /\.(jpe?g|png|gif|webp)$/i, TEXT = /\.(xhtml|html?|xml)$/i;
const MOST_LIST = 20_000_000, MOST_XML = 5_000_000;

type Member = { name: string; method: number; packed: number; size: number; at: number };

const view = async (file: Blob, from: number, to: number) => new DataView(await file.slice(from, to).arrayBuffer());

/** The files in a ZIP, from the list at its end. */
async function members(file: Blob): Promise<Member[]> {
  const from = Math.max(0, file.size - 65_557), tail = await view(file, from, file.size);
  let end = tail.byteLength - 22;
  while (end >= 0 && tail.getUint32(end, true) !== 0x06054b50) end--;
  if (end < 0) throw new Error("not a ZIP");
  const size = tail.getUint32(end + 12, true), start = tail.getUint32(end + 16, true), found: Member[] = [];
  if (size > MOST_LIST || start + size > file.size) throw new Error("not a list that can be read here");
  const list = await view(file, start, start + size), names = new TextDecoder();
  for (let at = 0; at + 46 <= list.byteLength && list.getUint32(at, true) === 0x02014b50;) {
    const long = list.getUint16(at + 28, true);
    found.push({ name: names.decode(new Uint8Array(list.buffer, at + 46, Math.min(long, list.byteLength - at - 46))), method: list.getUint16(at + 10, true),
      packed: list.getUint32(at + 20, true), size: list.getUint32(at + 24, true), at: list.getUint32(at + 42, true) });
    at += 46 + long + list.getUint16(at + 30, true) + list.getUint16(at + 32, true);
  }
  return found;
}

async function text(file: Blob, m: Member | undefined): Promise<string> {
  if (!m || m.packed > MOST_XML) throw new Error("not there, or too large");
  const head = await view(file, m.at, m.at + 30), start = m.at + 30 + head.getUint16(26, true) + head.getUint16(28, true);
  const packed = file.slice(start, start + m.packed);
  if (m.method === 0) return packed.text();
  if (m.method !== 8) throw new Error("packed in another way");
  // A small file can unpack to an endless one, so it is counted
  const reader = packed.stream().pipeThrough(new DecompressionStream("deflate-raw")).getReader(), parts: BlobPart[] = [];
  for (let got = 0; ;) {
    const { done, value } = await reader.read();
    if (done) return new Blob(parts).text();
    parts.push(value as BlobPart);
    if ((got += value.byteLength) > MOST_XML) {
      void reader.cancel().catch(() => {});
      throw new Error("too large");
    }
  }
}

/** Nearly all EPUBs are books, so one that cannot be read here counts as one. */
export async function inside(file: Blob): Promise<{ book: boolean; opf: string }> {
  let book = true, opf = "";
  try {
    const all = await members(file), total = (kind: RegExp) => all.filter((m) => kind.test(m.name)).reduce((sum, m) => sum + m.size, 0);
    book = all.filter((m) => PICTURE.test(m.name)).length < PICTURES || total(PICTURE) < TIMES * total(TEXT);
    const named = (name: string) => all.find((m) => m.name === name);
    const root = /full-path\s*=\s*["']([^"']+)["']/.exec(await text(file, named("META-INF/container.xml")))?.[1];
    opf = await text(file, named(root ?? ""));
  } catch { /* what its name says has to do */ }
  return { book, opf };
}
