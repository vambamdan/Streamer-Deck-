// Tells a tap, a double tap and a hold apart on one key.

import type { Gesture } from "./state.ts";

export const HOLD_KEY_MS = 500;
export const DOUBLE_MS = 260;

export class Gestures {
  private uses: () => Record<Gesture, boolean>;
  private onGesture: (how: Gesture) => void;
  private holdTimer: ReturnType<typeof setTimeout> | undefined;
  private tapTimer: ReturnType<typeof setTimeout> | undefined;
  private down = false;

  constructor(uses: () => Record<Gesture, boolean>, onGesture: (how: Gesture) => void) {
    this.uses = uses;
    this.onGesture = onGesture;
  }

  press() {
    this.down = true;
    if (!this.uses().hold) return;
    this.holdTimer = setTimeout(() => {
      this.cancel();
      this.onGesture("hold");
    }, HOLD_KEY_MS);
  }

  release() {
    if (!this.down) return; // it already counted as a hold, or slid off
    this.down = false;
    clearTimeout(this.holdTimer);
    if (!this.uses().double) return this.onGesture("tap");
    if (this.tapTimer !== undefined) {
      clearTimeout(this.tapTimer);
      this.tapTimer = undefined;
      return this.onGesture("double");
    }
    // Only a key with a double tap has to wait to know what a single tap meant.
    this.tapTimer = setTimeout(() => {
      this.tapTimer = undefined;
      if (this.uses().tap) this.onGesture("tap");
    }, DOUBLE_MS);
  }

  /** The finger slid away, or the page scrolled. */
  cancel() {
    this.down = false;
    clearTimeout(this.holdTimer);
  }

  dispose() {
    this.cancel();
    clearTimeout(this.tapTimer);
  }
}
