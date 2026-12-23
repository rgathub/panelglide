import { expect, test } from "vitest";
import { inside } from "./epub";

const CONTAINER = `<container><rootfiles><rootfile full-path="O/c.opf"/></rootfiles></container>`;

const bytes = (length: number, set: (v: DataView) => void) => { const v = new DataView(new ArrayBuffer(length)); set(v); return new Uint8Array(v.buffer); };

/** A ZIP of these files, packed unless `plain`. */
async function zip(files: Record<string, string>, plain = false) {
  const parts: Uint8Array<ArrayBuffer>[] = [], list: Uint8Array<ArrayBuffer>[] = [];
  let at = 0, long = 0;
  for (const [name, body] of Object.entries(files)) {
    const n = new TextEncoder().encode(name), raw = new Blob([body]);
    const data = new Uint8Array(await (plain ? raw : new Response(raw.stream().pipeThrough(new CompressionStream("deflate-raw")))).arrayBuffer());
    parts.push(bytes(30, (v) => { v.setUint32(0, 0x04034b50, true); v.setUint16(26, n.length, true); }), n, data);
    list.push(bytes(46, (v) => {
      v.setUint32(0, 0x02014b50, true);
      v.setUint16(10, plain ? 0 : 8, true);
      v.setUint32(20, data.length, true);
      v.setUint32(24, raw.size, true);
      v.setUint16(28, n.length, true);
      v.setUint32(42, at, true);
    }), n);
    at += 30 + n.length + data.length;
    long += 46 + n.length;
  }
  return new Blob([...parts, ...list, bytes(22, (v) => { v.setUint32(0, 0x06054b50, true); v.setUint32(12, long, true); v.setUint32(16, at, true); })]);
}
const package_ = { "META-INF/container.xml": CONTAINER, "O/c.opf": "<package/>" };
const pictures = (n: number, size: number) => Object.fromEntries(Array.from({ length: n }, (_, i) => [`O/${i}.jpg`, "x".repeat(size)]));

test("a book is told from a comic by what is in it", async () => {
  expect(await inside(await zip({ ...package_, "O/a.xhtml": "words ".repeat(900) }))).toEqual({ book: true, opf: "<package/>" });
  expect(await inside(await zip({ ...package_, "O/a.xhtml": "words", ...pictures(8, 900) }, true))).toEqual({ book: false, opf: "<package/>" });
  expect((await inside(await zip({ ...package_, "O/a.xhtml": "words", ...pictures(7, 900) }))).book).toBe(true);
  expect((await inside(await zip({ ...package_, "O/a.xhtml": "words ".repeat(900), ...pictures(20, 900) }))).book).toBe(true);
});
test("what cannot be read is a book without details", async () => {
  for (const bad of [new Blob([]), new Blob(["PK nothing"]), await zip({}), await zip({ "META-INF/container.xml": "<container/>" }), await zip({ ...package_, "O/c.opf": "x".repeat(6_000_000) })])
    expect(await inside(bad)).toEqual({ book: true, opf: "" });
});
