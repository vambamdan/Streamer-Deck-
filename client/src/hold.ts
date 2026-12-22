// Decides when a press has been held long enough to count.

export const HOLD_MS = 1000;
/** iPadOS can freeze the page mid-press. A timer that fires this late proves nothing about the finger. */
const LATEST_MS = 1500;

export class Hold {
  private timer: ReturnType<typeof setTimeout> | undefined;
  private onChange: (holding: boolean) => void;
  private onHeld: () => void;

  constructor(onChange: (holding: boolean) => void, onHeld: () => void) {
    this.onChange = onChange;
    this.onHeld = onHeld;
  }

  press() {
    if (this.timer !== undefined) return;
    const began = performance.now();
    this.onChange(true);
    this.timer = setTimeout(() => {
      this.release();
      if (performance.now() - began <= LATEST_MS) this.onHeld();
    }, HOLD_MS);
  }

  release() {
    if (this.timer === undefined) return;
    clearTimeout(this.timer);
    this.timer = undefined;
    this.onChange(false);
  }
}

/** 3725000 becomes "1:02:05". */
export function clockText(ms: number): string {
  const seconds = Math.floor(ms / 1000);
  const two = (n: number) => String(n).padStart(2, "0");
  return `${Math.floor(seconds / 3600)}:${two(Math.floor(seconds / 60) % 60)}:${two(seconds % 60)}`;
}
