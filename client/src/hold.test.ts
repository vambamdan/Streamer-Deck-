import assert from "node:assert/strict";
import { test } from "node:test";
import { clockText, Hold, HOLD_MS } from "./hold.ts";

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

function watched() {
  const seen: string[] = [];
  return { seen, hold: new Hold((on) => seen.push(on ? "down" : "up"), () => seen.push("held")) };
}

test("a full hold counts exactly once", async () => {
  const { seen, hold } = watched();
  hold.press();
  hold.press();
  await wait(HOLD_MS + 100);
  hold.release();
  assert.deepEqual(seen, ["down", "up", "held"]);
});

test("letting go early does nothing", async () => {
  const { seen, hold } = watched();
  hold.press();
  await wait(HOLD_MS - 300);
  hold.release();
  await wait(500);
  assert.deepEqual(seen, ["down", "up"]);
});

test("a hold that finishes late because the page froze does not count", async () => {
  const { seen, hold } = watched();
  hold.press();
  const until = performance.now() + HOLD_MS + 700;
  while (performance.now() < until); // freeze
  await wait(50);
  assert.deepEqual(seen, ["down", "up"]);
});

test("shows running time as hours, minutes and seconds", () => {
  assert.equal(clockText(0), "0:00:00");
  assert.equal(clockText(3_725_999), "1:02:05");
  assert.equal(clockText(36_000_000), "10:00:00");
});
