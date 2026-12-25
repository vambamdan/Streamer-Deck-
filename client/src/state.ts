// The deck's copy of the server's state, and how updates are applied to it.

export interface Channel {
  name: string;
  /** "obs" changes a source in the OBS mix; "app" and "master" change Windows volume. */
  kind: "obs" | "app" | "master";
  /** The OBS input or the program ("Discord.exe") this controls. Always null for master. */
  target: string | null;
  /** unset: nothing chosen yet. missing: chosen, but not running or not in OBS right now. */
  status: "ready" | "unset" | "missing";
  /** Slider position from 0 to 1, or null unless ready. */
  level: number | null;
  /** Only for "obs" channels that are ready; null also when fully silent. */
  db: number | null;
  muted: boolean | null;
  /** Only for the game channel: the game OBS is listening to, or null when there is none. */
  playing?: string | null;
}

/** The stream or the recording. */
export interface Output {
  state: "off" | "starting" | "on" | "reconnecting" | "paused" | "stopping";
  /** How long it has been running. */
  ms: number;
  /** Set when it failed to start, or stopped without being asked to. */
  problem: "not_started" | "ended" | null;
}

export interface DeckState {
  deck: { fake: boolean; build: string; durations_ms: number[] };
  obs: {
    status: "offline" | "connected" | "auth_failed";
    scenes: string[];
    scene: string | null;
    transitions: { name: string; fixed: boolean; cut: boolean }[];
    transition: string | null;
    duration_ms: number | null;
    /** These three are null whenever the PC doesn't know, so an old state is never shown. */
    stream: (Output & { dropped: number; dropping: boolean }) | null;
    record: Output | null;
    replay: { state: "unavailable" | "off" | "on"; saves: number } | null;
    /** Studio mode, and the scene that waits in its preview. */
    studio: boolean | null;
    preview: string | null;
    /** The virtual camera, or null when OBS has none. */
    camera: boolean | null;
  };
  /** Keyed by channel id, in display order. */
  channels: Record<string, Channel>;
  /** What a channel can be pointed at. */
  audio: { apps: string[]; inputs: string[] };
  sounds: {
    /** False when OBS is closed or has no soundboard source. */
    available: boolean;
    list: { id: string; name: string }[];
    /** The ids of the sounds viewers hear now. */
    playing: string[];
    /** Whether the user hears the sounds too, or null when unknown. */
    heard: boolean | null;
  };
  /** Null when the bit is not set up in OBS, or OBS is gone. */
  bits: {
    fire: "ready" | "running" | null;
    stock: { price: number; deaths: number; shown: boolean; undo: boolean } | null;
  };
  /** The sources in the scene on screen. */
  view: {
    items: { name: string; visible: boolean; zoomable: boolean }[];
    filters: { source: string; name: string; on: boolean }[];
    /** Only the sources that are zoomed in, by name. */
    zooms: Record<string, Aim>;
    /** Whether viewers can see the webcam. False: the emergency button cut it. Null: unknown, or not in OBS. */
    webcam: boolean | null;
  };
  keys: {
    pages: KeyPage[];
    /** The ids of keys that are still working through their steps. */
    running: string[];
    /** What config.yaml on the PC lets a key open or type. */
    shortcuts: { id: string; name: string }[];
    /** The last step that failed; `n` goes up each time. */
    problem: { key: string; error: string; n: number } | null;
  };
  pc: {
    stats: { cpu: number; ram: number; fps: number | null; obs_cpu: number | null; disk_gb: number | null } | null;
    timer: { kind: "down" | "up"; state: "running" | "paused" | "done"; ms: number } | null;
    /** The moments marked in the running recording or stream, and the time of the last one. */
    marks: { count: number; ms: number } | null;
  };
  /** The voice in the host's headphones. */
  ear: {
    on: boolean;
    output: string | null;
    outputs: string[];
    /** From 0 to 100. */
    loudness: number;
    /** An error code while it has to stay silent. */
    problem: string | null;
  };
  /** The places on the Show page. Null means nothing was chosen, so the first ones there are fill it. */
  show: { scenes: (string | null)[] | null; sounds: (string | null)[] | null };
}

/** Which part of a source's picture is shown: x and y run from 0 (left, top) to 1. */
export interface Aim {
  zoom: number;
  x: number;
  y: number;
}

export type Gesture = "tap" | "double" | "hold";
export interface KeyStep {
  action: string;
  args: Record<string, string | number | boolean | null>;
  /** Pause before this step. */
  wait_ms: number;
}
export interface Press {
  order: "all" | "random" | "turns";
  steps: KeyStep[];
}
export type KeyColor = "plain" | "gold" | "red" | "green" | "blue" | "purple";
export interface DeckKey extends Record<Gesture, Press | null> {
  id: string | null;
  name: string;
  icon: string;
  color: KeyColor;
}
export interface KeyPage {
  id: string;
  name: string;
  keys: DeckKey[];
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
