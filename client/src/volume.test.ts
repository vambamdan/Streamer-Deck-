import assert from "node:assert/strict";
import { test } from "node:test";
import { LevelSender, type Clock } from "./volume.ts";

/** A clock and a PC that only move when the test says so. */
function rig() {
  let now = 1000;
  let timers: { at: number; run: () => void }[] = [];
  const clock: Clock = {
    now: () => now,
    setTimeout: (run, ms) => timers.push({ at: now + ms, run }),
  };
  const sent: { level: number; at: number }[] = [];
  const answers: ((error: string | null) => void)[] = [];
  const errors: string[] = [];
  const sender = new LevelSender(
    (level) => {
      sent.push({ level, at: now });
      return new Promise((resolve) => answers.push(resolve));
    },
    (error) => errors.push(error),
    33,
    clock,
  );
  const settle = () => new Promise<void>((resolve) => setImmediate(resolve));
  return {
    sender,
    sent,
    errors,
    levels: () => sent.map((s) => s.level),
    async answer(error: string | null = null) {
      answers.shift()!(error);
      await settle();
    },
    advance(ms: number) {
      now += ms;
      const due = timers.filter((t) => t.at <= now);
      timers = timers.filter((t) => t.at > now);
      due.forEach((t) => t.run());
    },
  };
}

test("sends at once when idle", () => {
  const r = rig();
  r.sender.push(0.5);
  assert.deepEqual(r.levels(), [0.5]);
});

test("coalesces pushes while a request is in flight, newest wins", async () => {
  const r = rig();
  r.sender.push(0.1);
  r.sender.push(0.2);
  r.sender.push(0.3);
  r.advance(100);
  assert.deepEqual(r.levels(), [0.1]);
  await r.answer();
  assert.deepEqual(r.levels(), [0.1, 0.3]);
});

test("keeps the interval between sends and still sends the final value", async () => {
  const r = rig();
  r.sender.push(0.1);
  await r.answer();
  r.sender.push(0.2);
  r.advance(10);
  r.sender.push(0.9);
  r.advance(22);
  assert.deepEqual(r.levels(), [0.1]);
  r.advance(1);
  assert.deepEqual(r.levels(), [0.1, 0.9]);
  assert.equal(r.sent[1].at - r.sent[0].at, 33);
});

test("reports idle only when nothing is left to send", async () => {
  const r = rig();
  let idle = 0;
  r.sender.onIdle = () => idle++;
  r.sender.push(0.1);
  r.sender.push(0.2);
  r.advance(50);
  await r.answer();
  assert.equal(idle, 0);
  assert.equal(r.sender.busy, true);
  await r.answer();
  assert.equal(idle, 1);
  assert.equal(r.sender.busy, false);
});

test("an error drops the queued value and is reported; later pushes work", async () => {
  const r = rig();
  r.sender.push(0.1);
  r.sender.push(0.2);
  await r.answer("obs_offline");
  r.advance(100);
  assert.deepEqual(r.levels(), [0.1]);
  assert.deepEqual(r.errors, ["obs_offline"]);
  assert.equal(r.sender.busy, false);
  r.sender.push(0.4);
  assert.deepEqual(r.levels(), [0.1, 0.4]);
});
