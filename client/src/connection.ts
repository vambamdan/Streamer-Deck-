// Keeps one WebSocket to the deck server alive and mirrors its state.

import { applyPatch, type Synced } from "./state.ts";

const PING_EVERY_MS = 2000;
const DEAD_AFTER_MS = 5000;
const RETRY_AFTER_MS = 500;
/** Short, because an attempt that began while the Wi-Fi was down holds up the next one. */
const CONNECT_TIMEOUT_MS = 1500;
const CHECK_EVERY_MS = 500;
const RESULT_TIMEOUT_MS = 4000;
const PAIR_TIMEOUT_MS = 5000;
const CLOSE_NOT_PAIRED = 4401;
const TOKEN_KEY = "deck-token";

export interface Snapshot {
  online: boolean;
  synced: Synced | null;
  latencyMs: number | null;
  paired: boolean;
}

/** Resolves to null on success, or an error code. */
type Finish = (error: string | null) => void;

export class Connection {
  private socket: WebSocket | null = null;
  private token = localStorage.getItem(TOKEN_KEY);
  private snapshot: Snapshot = { online: false, synced: null, latencyMs: null, paired: this.token !== null };
  private listeners = new Set<() => void>();
  private pending = new Map<string, Finish>();
  private nextId = 1;
  private lastHeard = 0;
  private openedAt = 0;
  private lastPing = 0;
  private retryTimer: number | undefined;

  start() {
    this.open();
    window.setInterval(() => this.tick(), CHECK_EVERY_MS);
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

  /** Swaps the code shown on the PC for a token. Resolves to null on success, or an error code. */
  async pair(code: string, name: string): Promise<string | null> {
    const abort = new AbortController();
    const timer = window.setTimeout(() => abort.abort(), PAIR_TIMEOUT_MS);
    try {
      const response = await fetch("/api/pair", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code, name }),
        signal: abort.signal,
      });
      const body = await response.json();
      if (!response.ok) return typeof body.error === "string" ? body.error : "bad_arguments";
      this.setToken(body.token);
      this.open();
      return null;
    } catch {
      return "deck_offline";
    } finally {
      window.clearTimeout(timer);
    }
  }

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

  private setToken(token: string | null) {
    this.token = token;
    if (token === null) localStorage.removeItem(TOKEN_KEY);
    else localStorage.setItem(TOKEN_KEY, token);
    this.update({ paired: token !== null });
  }

  private send(message: Record<string, unknown>) {
    this.socket?.send(JSON.stringify({ ...message, t: Math.round(performance.now()) }));
  }

  private open() {
    this.drop();
    if (this.token === null) return;
    const socket = new WebSocket(`ws://${location.host}/ws`);
    this.socket = socket;
    this.openedAt = performance.now();
    socket.onopen = () => this.send({ type: "hello", token: this.token });
    socket.onmessage = (event) => this.receive(JSON.parse(event.data));
    socket.onclose = (event) => {
      this.drop();
      if (event.code === CLOSE_NOT_PAIRED) this.setToken(null);
      else this.retryLater();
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
    else if (this.snapshot.online && now - this.lastPing >= PING_EVERY_MS) {
      this.lastPing = now;
      this.send({ type: "ping" });
    }
  }

  private receive(message: any) {
    this.lastHeard = performance.now();
    switch (message.type) {
      case "state": {
        // The deck was updated while this page was open, so load the new version.
        const build = this.snapshot.synced?.state.deck.build;
        if (build !== undefined && build !== message.state.deck.build) return location.reload();
        this.update({ online: true, synced: { rev: message.rev, state: message.state } });
        break;
      }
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
