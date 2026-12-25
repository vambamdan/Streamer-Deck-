import assert from "node:assert/strict";
import { test } from "node:test";
import { fill, put } from "./places.ts";

test("without a choice the first ones fill the page", () => {
  assert.deepEqual(fill(null, ["a", "b", "c"], 2), ["a", "b"]);
});

test("something that is gone leaves its place empty, so nothing moves", () => {
  assert.deepEqual(fill(["a", "gone", null, "b"], ["b", "a"], 6), ["a", null, null, "b"]);
});

test("choosing fills one place, trades places, and drops empty places at the end", () => {
  assert.deepEqual(put(["a"], 2, "b", 6), ["a", null, "b"]);
  assert.deepEqual(put(["a", "b", "c"], 0, "c", 6), ["c", "b", "a"]);
  assert.deepEqual(put(["a", null, "c"], 2, null, 6), ["a"]);
});
