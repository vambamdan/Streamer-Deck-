// Keeps one WebSocket to the deck server alive and mirrors its state.

import { applyPatch, type Synced } from "./state.ts";

const PING_EVERY_MS = 2000;
const DEAD_AFTER_MS = 5000;
const RETRY_AFTER_MS = 1000;
const CONNECT_TIMEOUT_MS = 2500;
const RESULT_TIMEOUT_MS = 4000;

export interface Snapshot {
  online: boolean;
  synced: Synced | null;
  latencyMs: number | null;
}

/** Resolves to null on success, or an error code. */
type Finish = (error: string | null) => void;

export class Connection {
  private socket: WebSocket | null = null;
  private snapshot: Snapshot = { online: false, synced: null, latencyMs: null };
  private listeners = new Set<() => void>();
  private pending = new Map<string, Finish>();
  private nextId = 1;
  private lastHeard = 0;
  private openedAt = 0;
  private retryTimer: number | undefined;

  start() {
    this.open();
    window.setInterval(() => this.tick(), PING_EVERY_MS / 2);
    // iPadOS freezes hidden pages, so never trust a socket from before the page was hidden.
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible") this.open();
      else this.drop();
    });
    window.addEventListener("online", () => this.open());
  }

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  getSnapshot = () => this.snapshot;

  /** Sends one action. Taps while offline fail at once; they are never saved for later. */
  act(action: string, args: Record<string, unknown>): Promise<string | null> {
    if (!this.snapshot.online) return Promise.resolve("deck_offline");
    const id = String(this.nextId++);
    return new Promise((resolve) => {
      const timer = window.setTimeout(() => finish("timeout"), RESULT_TIMEOUT_MS);
      const finish: Finish = (error) => {
        window.clearTimeout(timer);
        this.pending.delete(id);
        resolve(error);
      };
      this.pending.set(id, finish);
      this.send({ type: "action", id, action, args });
    });
  }

  private update(change: Partial<Snapshot>) {
    this.snapshot = { ...this.snapshot, ...change };
    this.listeners.forEach((listener) => listener());
  }

  private send(message: Record<string, unknown>) {
    this.socket?.send(JSON.stringify({ ...message, t: Math.round(performance.now()) }));
  }

  private open() {
    this.drop();
    const socket = new WebSocket(`ws://${location.host}/ws`);
    this.socket = socket;
    this.openedAt = performance.now();
    socket.onopen = () => this.send({ type: "hello" });
    socket.onmessage = (event) => this.receive(JSON.parse(event.data));
    socket.onclose = () => {
      this.drop();
      this.retryLater();
    };
  }

  /** Forgets the current socket and fails every tap still waiting on it. */
  private drop() {
    window.clearTimeout(this.retryTimer);
    if (this.socket) {
      this.socket.onopen = this.socket.onmessage = this.socket.onclose = null;
      this.socket.close();
      this.socket = null;
    }
    if (this.snapshot.online) this.update({ online: false, latencyMs: null });
    [...this.pending.values()].forEach((finish) => finish("deck_offline"));
  }

  private retryLater() {
    this.retryTimer = window.setTimeout(() => this.open(), RETRY_AFTER_MS);
  }

  private tick() {
    if (!this.socket) return;
    const now = performance.now();
    const dead = this.snapshot.online ? now - this.lastHeard > DEAD_AFTER_MS : now - this.openedAt > CONNECT_TIMEOUT_MS;
    if (dead) this.open();
    else if (this.snapshot.online) this.send({ type: "ping" });
  }

  private receive(message: any) {
    this.lastHeard = performance.now();
    switch (message.type) {
      case "state":
        this.update({ online: true, synced: { rev: message.rev, state: message.state } });
        break;
      case "patch": {
        if (!this.snapshot.synced) return;
        const synced = applyPatch(this.snapshot.synced, message.rev, message.changes);
        if (synced) this.update({ synced });
        else this.send({ type: "sync" });
        break;
      }
      case "pong":
        this.update({ latencyMs: Math.max(1, Math.round(performance.now() - message.t)) });
        break;
      case "result":
        this.pending.get(message.id)?.(message.ok ? null : message.error);
        break;
    }
  }
}
