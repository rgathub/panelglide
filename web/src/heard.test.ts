import { expect, test } from "vitest";
import { heard } from "./heard";
import { speak } from "./i18n";

const known = ["No such comic", "There is already a library named {{name}}", "{{name}} needs {{needs}} in the container's settings"];
test("what the server says is translated, with its names left as they are", () => {
  speak("de", { "No such comic": "Diesen Comic gibt es nicht", "There is already a library named {{name}}": "Es gibt schon eine Bibliothek namens {{name}}" });
  expect(heard("No such comic", known)).toBe("Diesen Comic gibt es nicht");
  expect(heard("There is already a library named No such comic (x)", known)).toBe("Es gibt schon eine Bibliothek namens No such comic (x)");
});
test("a text that is not known, or not translated, stays as the server said it", () => {
  speak("de", {});
  for (const text of ["Something new", "Metron needs a user in the container's settings"]) expect(heard(text, known)).toBe(text);
});
test("a reason inside a text is translated too, but not a name", () => {
  const some = ["no pages found", "Cannot read this comic: {{value}}", "There is already a library named {{name}}"];
  speak("de", { "no pages found": "keine Seiten gefunden", "Cannot read this comic: {{value}}": "Comic nicht lesbar: {{value}}", "There is already a library named {{name}}": "Es gibt schon {{name}}" });
  expect(heard("Cannot read this comic: no pages found", some)).toBe("Comic nicht lesbar: keine Seiten gefunden");
  expect(heard("There is already a library named no pages found", some)).toBe("Es gibt schon no pages found");
});
