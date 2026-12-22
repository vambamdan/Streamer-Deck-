// The deck's copy of the server's state, and how updates are applied to it.

export interface DeckState {
  deck: { fake: boolean; durations_ms: number[] };
  obs: {
    status: "offline" | "connected" | "auth_failed";
    scenes: string[];
    scene: string | null;
    transitions: { name: string; fixed: boolean }[];
    transition: string | null;
    duration_ms: number | null;
  };
}

export interface Synced {
  rev: number;
  state: DeckState;
}

/** Applies a patch, or returns null when an update was missed and a full sync is needed. */
export function applyPatch(current: Synced, rev: number, changes: Record<string, unknown>): Synced | null {
  if (rev !== current.rev + 1) return null;
  const state = { ...current.state } as Record<string, Record<string, unknown>>;
  for (const [path, value] of Object.entries(changes)) {
    const [section, key] = path.split(".");
    state[section] = { ...state[section], [key]: value };
  }
  return { rev, state: state as unknown as DeckState };
}
