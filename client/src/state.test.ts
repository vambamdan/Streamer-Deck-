import assert from "node:assert/strict";
import { test } from "node:test";
import { applyPatch, type Synced } from "./state.ts";

const start: Synced = {
  rev: 4,
  state: {
    deck: { fake: true, build: "a", durations_ms: [300] },
    obs: { status: "connected", scenes: ["A", "B"], scene: "A", transitions: [], transition: null, duration_ms: null, stream: null, record: null, replay: null },
    channels: {},
    audio: { apps: [], inputs: [] },
  },
};

test("applies the next patch without changing the old state", () => {
  const next = applyPatch(start, 5, { "obs.scene": "B" });
  assert.equal(next?.rev, 5);
  assert.equal(next?.state.obs.scene, "B");
  assert.deepEqual(next?.state.obs.scenes, ["A", "B"]);
  assert.equal(start.state.obs.scene, "A");
});

test("reports a missed update", () => {
  assert.equal(applyPatch(start, 6, { "obs.scene": "B" }), null);
});
