/** Writes tongues/en.json, the list of all texts: npm run texts. Then says what each language lacks. */
import { readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { collect } from "./collect.mjs";

const folder = join(import.meta.dirname, "..", "src", "tongues"), file = join(folder, "en.json");
const { made, singular } = collect(JSON.parse(readFileSync(file, "utf8")));
writeFileSync(file, JSON.stringify(made, null, 2) + "\n");
console.log(`${Object.keys(made).length} texts`);
for (const text of singular) console.log(`Write the text for one in en.json: ${text}_one`);
for (const name of readdirSync(folder).filter((f) => f.endsWith(".json") && !["en.json", "server.json"].includes(f))) {
  const texts = JSON.parse(readFileSync(join(folder, name), "utf8"));
  console.log(`${name}: ${Object.keys(made).filter((k) => !texts[k]).length} not translated`);
}
process.exitCode = singular.length ? 1 : 0;
