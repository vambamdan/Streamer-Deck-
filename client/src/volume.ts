// Throttles the level changes of one fader, so dragging never floods the PC.

export interface Clock {
  now(): number;
  setTimeout(run: () => void, ms: number): unknown;
}

const realClock: Clock = {
  now: () => performance.now(),
  setTimeout: (run, ms) => setTimeout(run, ms),
};

export class LevelSender {
  /** Called when a send succeeds and nothing else is waiting to go. */
  onIdle: (() => void) | null = null;

  private send: (level: number) => Promise<string | null>;
  private onError: (error: string) => void;
  private minIntervalMs: number;
  private clock: Clock;
  private queued: number | null = null;
  private inFlight = false;
  private waiting = false;
  private sentAt = -Infinity;

  constructor(
    send: (level: number) => Promise<string | null>,
    onError: (error: string) => void,
    minIntervalMs = 33,
    clock: Clock = realClock,
  ) {
    this.send = send;
    this.onError = onError;
    this.minIntervalMs = minIntervalMs;
    this.clock = clock;
  }

  get busy() {
    return this.inFlight || this.queued !== null;
  }

  /** The newest level wins, and the last one pushed is always sent unless a send fails. */
  push(level: number) {
    this.queued = level;
    this.pump();
  }

  private pump() {
    if (this.inFlight || this.waiting || this.queued === null) return;
    const wait = this.sentAt + this.minIntervalMs - this.clock.now();
    if (wait > 0) {
      this.waiting = true;
      this.clock.setTimeout(() => {
        this.waiting = false;
        this.pump();
      }, wait);
      return;
    }
    const level = this.queued;
    this.queued = null;
    this.inFlight = true;
    this.sentAt = this.clock.now();
    void this.send(level).then((error) => {
      this.inFlight = false;
      if (error) {
        this.queued = null;
        this.onError(error);
      } else if (this.queued === null) {
        this.onIdle?.();
      } else {
        this.pump();
      }
    });
  }
}
