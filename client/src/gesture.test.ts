import assert from "node:assert/strict";
import { afterEach, beforeEach, mock, test } from "node:test";
import { DOUBLE_MS, Gestures, HOLD_KEY_MS } from "./gesture.ts";

beforeEach(() => void mock.timers.enable({ apis: ["setTimeout"] }));
afterEach(() => void mock.timers.reset());

function key(...names: string[]) {
  const seen: string[] = [];
  const uses = { tap: names.includes("tap"), double: names.includes("double"), hold: names.includes("hold") };
  const gestures = new Gestures(() => uses, (how) => seen.push(how));
  const tap = () => (gestures.press(), gestures.release());
  return { seen, gestures, tap };
}

test("a simple key acts at once, however fast it is tapped", () => {
  const { seen, tap } = key("tap");
  tap(), tap(), tap();
  assert.deepEqual(seen, ["tap", "tap", "tap"]);
});

test("one tap, two taps and a hold are three different things", () => {
  const { seen, tap, gestures } = key("tap", "double", "hold");
  tap();
  assert.deepEqual(seen, []);
  mock.timers.tick(DOUBLE_MS);
  tap(), tap();
  gestures.press();
  mock.timers.tick(HOLD_KEY_MS);
  gestures.release();
  mock.timers.tick(1000);
  assert.deepEqual(seen, ["tap", "double", "hold"]);
});

test("sliding off cancels", () => {
  const { seen, gestures } = key("tap", "hold");
  gestures.press();
  gestures.cancel();
  gestures.release();
  mock.timers.tick(1000);
  assert.deepEqual(seen, []);
});
