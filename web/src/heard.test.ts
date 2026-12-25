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
