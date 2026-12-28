import { expect, test } from "vitest";
import { current, within } from "./me";
import type { Me } from "./types";

const me = (...ids: string[]): Me => ({ id: "x", name: "X", admin: false, fix: false, edit: false, whole_page: false, near_end: true, upload: false, download: false, share: false, watch: false, must_change: false, version: "1.1.0", update: null, settings: null, looks: [], libraries: ids.map((id) => ({ id, name: id, upload: false })) });

test("the chosen library, or the first when this user does not have it", () => {
  expect(current(me("a", "b"), "b")).toBe("b");
  expect(current(me("a", "b"), "gone")).toBe("a");
  expect(current(me(), "a")).toBe("");
  expect([within("comics", "a"), within("comics", "")]).toEqual(["comics?library=a", "comics"]);
});
