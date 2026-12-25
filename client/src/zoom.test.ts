import assert from "node:assert/strict";
import { test } from "node:test";
import { AimSender, levelToZoom, pan, WHOLE, zoomTo, zoomToLevel } from "./zoom.ts";

test("zooming keeps the same spot in the middle", () => {
  const near = zoomTo({ zoom: 2, x: 0.2, y: 0.8 }, 3);
  const middle = (at: number, zoom: number) => at * (1 - 1 / zoom) + 0.5 / zoom;
  assert.ok(Math.abs(middle(near.x, 3) - (middle(0.2, 2))) < 1e-6);
  assert.ok(Math.abs(middle(near.y, 3) - (middle(0.8, 2))) < 1e-6);
  assert.deepEqual(zoomTo(near, 0.5), WHOLE);
  assert.equal(zoomTo(WHOLE, 9).zoom, 4);
});

test("the joystick moves only when zoomed in and really tilted, and stops at the edge", () => {
  assert.deepEqual(pan(WHOLE, 1, 0, 1), WHOLE);
  const aim = { zoom: 2, x: 0.5, y: 0.5 };
  assert.deepEqual(pan(aim, 0.05, 0.05, 1), aim);
  const moved = pan(aim, 1, -1, 0.1);
  assert.ok(moved.x > 0.5);
  assert.ok(moved.y < 0.5);
  assert.equal(pan(aim, 1, 0, 60).x, 1);
});

test("the slider and the zoom agree", () => {
  for (const zoom of [1, 1.5, 2, 4]) assert.ok(Math.abs(levelToZoom(zoomToLevel(zoom)) - (zoom)) < 1e-6);
});

test("only the newest move is sent, and a failure drops the rest", async () => {
  const sent: number[] = [];
  const errors: string[] = [];
  let answer: (error: string | null) => void = () => {};
  const sender = new AimSender(
    (aim) => {
      sent.push(aim.zoom);
      return new Promise((resolve) => (answer = resolve));
    },
    (error) => errors.push(error),
  );
  const settle = () => new Promise((resolve) => setTimeout(resolve));
  for (const zoom of [1.1, 1.2, 1.3]) sender.push({ ...WHOLE, zoom });
  answer(null);
  await settle();
  assert.deepEqual(sent, [1.1, 1.3]);
  sender.push({ ...WHOLE, zoom: 2 });
  answer("scene_changed");
  await settle();
  assert.deepEqual(sent, [1.1, 1.3]);
  assert.deepEqual(errors, ["scene_changed"]);
  assert.equal(sender.busy, false);
});
