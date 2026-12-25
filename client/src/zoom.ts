// The arithmetic behind the zoom joystick, and how its moves are sent to the PC.

import type { Aim } from "./state.ts";

export const MAX_ZOOM = 4;
export const WHOLE: Aim = { zoom: 1, x: 0.5, y: 0.5 };
/** Picture widths per second at full tilt and zoom 1; slower when zoomed in, so it looks equally fast. */
const PAN_SPEED = 0.8;
/** A tilt smaller than this is a resting thumb. */
const DEAD_ZONE = 0.12;

const clamp = (value: number, low = 0, high = 1) => Math.min(high, Math.max(low, value));

/** Changes the zoom while the same spot stays in the middle, as far as the picture's edges allow. */
export function zoomTo(aim: Aim, zoom: number): Aim {
  const next = clamp(zoom, 1, MAX_ZOOM);
  const move = (at: number) => {
    const middle = at * (1 - 1 / aim.zoom) + 0.5 / aim.zoom;
    return next === 1 ? 0.5 : clamp((middle - 0.5 / next) / (1 - 1 / next));
  };
  return { zoom: next, x: move(aim.x), y: move(aim.y) };
}

/** Moves the zoomed part for a joystick tilt of -1 to 1 in each direction, held for `seconds`. */
export function pan(aim: Aim, tiltX: number, tiltY: number, seconds: number): Aim {
  const tilt = Math.hypot(tiltX, tiltY);
  if (tilt < DEAD_ZONE || aim.zoom <= 1) return aim;
  // Gentle near the middle, for small corrections.
  const force = (Math.min(1, tilt) * PAN_SPEED * seconds) / Math.max(0.35, aim.zoom - 1);
  return { zoom: aim.zoom, x: clamp(aim.x + tiltX * force), y: clamp(aim.y + tiltY * force) };
}

/** The slider is even in feel: each doubling of the zoom takes the same distance. */
export const zoomToLevel = (zoom: number) => Math.log(zoom) / Math.log(MAX_ZOOM);
export const levelToZoom = (level: number) => MAX_ZOOM ** clamp(level);

/** Sends only the newest aim, one at a time, so a slow moment never builds up a queue of old moves. */
export class AimSender {
  onIdle: () => void = () => {};
  private send: (aim: Aim) => Promise<string | null>;
  private onError: (error: string) => void;
  private next: Aim | null = null;
  private sending = false;

  constructor(send: (aim: Aim) => Promise<string | null>, onError: (error: string) => void) {
    this.send = send;
    this.onError = onError;
  }

  get busy() {
    return this.sending;
  }

  push(aim: Aim) {
    this.next = aim;
    if (!this.sending) void this.run();
  }

  /** Forgets a move that was not sent yet. */
  clear() {
    this.next = null;
  }

  private async run() {
    this.sending = true;
    while (this.next) {
      const aim = this.next;
      this.next = null;
      const error = await this.send(aim);
      if (error) {
        this.next = null;
        this.onError(error);
      }
    }
    this.sending = false;
    this.onIdle();
  }
}
