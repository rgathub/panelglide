import { expect, test } from "vitest";
import { speak } from "./i18n";
import { parts } from "./say";

test("a sentence with a link in it comes in parts, in the order of the language", () => {
  speak("en", {});
  expect(parts("Open <a>Settings</a> to add {{name}}.", { name: "one" })).toEqual(["Open ", { mark: "a", text: "Settings" }, " to add one."]);
  speak("de", { "Open <a>Settings</a> to add {{name}}.": "Um {{name}} hinzuzufügen, <a>Einstellungen</a> öffnen." });
  expect(parts("Open <a>Settings</a> to add {{name}}.", { name: "one" })).toEqual(["Um one hinzuzufügen, ", { mark: "a", text: "Einstellungen" }, " öffnen."]);
});
test("a value never counts as a mark", () => {
  speak("en", {});
  expect(parts("Delete <b>{{name}}</b>?", { name: "</b><a>x</a>" })).toEqual(["Delete ", { mark: "b", text: "</b><a>x</a>" }, "?"]);
});
test("marks that are not closed are text", () => expect(parts("1 <a> 2")).toEqual(["1 <a> 2"]));
