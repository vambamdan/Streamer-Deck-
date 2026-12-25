import { useEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent } from "react";
import type { Connection } from "./connection.ts";
import type { Channel, DeckState } from "./state.ts";
import { LevelSender } from "./volume.ts";

/** How long the fader keeps showing its own level after the last send settles. */
const HOLD_MS = 400;
const KEY_STEP = 0.02;
/** On short screens the finger still gets this much travel for the whole range. */
const MIN_TRAVEL_PX = 160;

const TYPES: Record<Channel["kind"], string> = { obs: "OBS mix", app: "Windows", master: "Whole PC" };

export interface Taps {
  tap: (key: string, action: string, args: Record<string, unknown>) => void;
  mark: (key: string) => string;
  fail: (key: string, error: string) => void;
}

const clamp = (level: number) => Math.min(1, Math.max(0, level));
const appName = (program: string) => program.replace(/\.exe$/i, "").replace(/^[a-z]/, (letter) => letter.toUpperCase());

/** Marks beside the fader. An OBS fader is a cube curve, so its dB marks are not evenly spaced. */
const dbMark = (db: number) => ({ at: 10 ** (db / 60), label: String(Math.abs(db)) });
const OBS_MARKS = [0, -10, -20, -40].map(dbMark);
const WINDOWS_MARKS = [100, 75, 50, 25].map((percent) => ({ at: percent / 100, label: String(percent) }));

export function Mixer({ connection, state, online, taps }: {
  connection: Connection;
  state: DeckState;
  online: boolean;
  taps: Taps;
}) {
  const [picking, setPicking] = useState<string | null>(null);
  const picked = picking === null ? undefined : state.channels[picking];

  useEffect(() => {
    if (!online) setPicking(null);
  }, [online]);

  return (
    <>
      <div className={`mixer${online ? "" : " dim"}`}>
        {Object.entries(state.channels).map(([id, channel]) => (
          <Strip
            // A new target starts a fresh strip, so a drag never carries over to it.
            key={`${id}:${channel.kind}:${channel.target}`}
            id={id}
            channel={channel}
            connection={connection}
            online={online}
            obsConnected={state.obs.status === "connected"}
            taps={taps}
            // The soundboard always controls its own sounds.
            onPick={id === "sounds" ? undefined : () => setPicking(id)}
          />
        ))}
      </div>
      {online && picked && (
        <Picker
          channel={picked}
          state={state}
          onClose={() => setPicking(null)}
          onChoose={(kind, target) => {
            taps.tap(`assign:${picking}`, "channel.assign", { channel: picking, kind, target });
            setPicking(null);
          }}
        />
      )}
    </>
  );
}

export function Strip({ id, channel, connection, online, obsConnected, taps, onPick }: {
  id: string;
  channel: Channel;
  connection: Connection;
  online: boolean;
  obsConnected: boolean;
  taps: Taps;
  /** Leave out for a strip whose target can't be changed. */
  onPick?: () => void;
}) {
  const { tap, mark, fail } = taps;
  const active = online && channel.status === "ready" && channel.level !== null;
  const { local, faderProps } = useFader(connection, id, active, channel.level ?? 0, fail);
  const level = active ? (local ?? channel.level!) : 0;
  const muted = active ? channel.muted : null;

  const toggleMute = () => tap(`mute:${id}`, "volume.mute", { channel: id, muted: !muted });

  let value: string;
  if (channel.kind === "obs" && !obsConnected) value = "OBS not connected";
  else if (channel.status === "missing") value = channel.kind === "obs" ? "Not in OBS" : "Not running";
  else if (!active) value = "";
  else if (channel.kind !== "obs") value = `${Math.round(level * 100)}%`;
  else {
    const db = local === null ? channel.db : local > 0 ? 60 * Math.log10(local) : null;
    // Adding 0 turns "-0.0" into "0.0".
    value = db === null ? "Silent" : `${(Math.round(db * 10) / 10 + 0).toFixed(1)} dB`;
  }

  const target = channel.kind === "app" ? appName(channel.target ?? "") : channel.target;

  if (channel.status === "unset") {
    return (
      <section className="strip unset" aria-label={channel.name}>
        <h2>{channel.name}</h2>
        <button className={`target${mark(`assign:${id}`)}`} disabled={!online} onClick={onPick}>
          <Plus />
          <span>Choose a sound</span>
        </button>
      </section>
    );
  }

  return (
    <section className="strip" aria-label={channel.name}>
      <h2>{channel.name}</h2>
      <span className="type">{channel.playing === undefined ? TYPES[channel.kind] : channel.playing ? `▶ ${appName(channel.playing)}` : "No game yet"}</span>
      {!onPick ? null : channel.kind === "master" ? (
        <span className="target plain">Windows</span>
      ) : (
        <button className={`target${mark(`assign:${id}`)}`} disabled={!online} onClick={onPick}>
          <span>{target}</span>
        </button>
      )}
      <div
        className={`fader${active ? "" : " dim"}${mark(`volume:${id}`)}`}
        style={{ "--level": level } as CSSProperties}
        role="slider"
        tabIndex={0}
        aria-label={`${channel.name} volume`}
        aria-orientation="vertical"
        aria-disabled={!active}
        aria-valuemin={0}
        aria-valuemax={1}
        aria-valuenow={Math.round(level * 100) / 100}
        aria-valuetext={value}
        {...faderProps}
      >
        {active && (
          <div className="marks" aria-hidden="true">
            {(channel.kind === "obs" ? OBS_MARKS : WINDOWS_MARKS).map(({ at, label }) => (
              <span key={label} style={{ "--at": at } as CSSProperties}>{label}</span>
            ))}
          </div>
        )}
        <div className="track">
          {active && <div className="fill" />}
          {active && <div className="handle" />}
        </div>
      </div>
      <span className="value">{value}</span>
      <button
        className={`mute${muted ? " muted" : ""}${mark(`mute:${id}`)}`}
        aria-pressed={muted === true}
        aria-label={`Mute ${channel.name}`}
        disabled={muted === null}
        // iPadOS may send no click while another finger holds a fader, so react to the touch itself.
        onPointerDown={(event) => event.button === 0 && toggleMute()}
        onClick={(event) => event.detail === 0 && toggleMute()} // keyboard only
      >
        {muted !== null && <Speaker struck={muted} />}
        <span>{muted === null ? "—" : muted ? "MUTED" : "On"}</span>
      </button>
    </section>
  );
}

/** Dragging and arrow keys for one fader. `local` is its own level while that outranks the PC's. */
function useFader(
  connection: Connection,
  id: string,
  active: boolean,
  serverLevel: number,
  fail: (key: string, error: string) => void,
) {
  const [local, setLocal] = useState<number | null>(null);
  const drag = useRef<{ pointer: number; y: number; level: number; travel: number; moved: number } | null>(null);
  const release = useRef<number | undefined>(undefined);
  const failRef = useRef(fail);
  failRef.current = fail;

  const [sender] = useState(
    () =>
      new LevelSender(
        (level) => connection.act("volume.set", { channel: id, level }),
        (error) => {
          drag.current = null;
          setLocal(null);
          failRef.current(`volume:${id}`, error);
        },
      ),
  );

  function releaseSoon() {
    window.clearTimeout(release.current);
    release.current = window.setTimeout(() => setLocal(null), HOLD_MS);
  }
  sender.onIdle = () => {
    if (!drag.current) releaseSoon();
  };

  function move(level: number) {
    window.clearTimeout(release.current);
    setLocal(level);
    sender.push(level);
  }

  useEffect(() => {
    if (active) return;
    drag.current = null;
    window.clearTimeout(release.current);
    setLocal(null);
  }, [active]);

  useEffect(() => () => window.clearTimeout(release.current), []);

  function end(event: PointerEvent) {
    if (drag.current?.pointer !== event.pointerId) return;
    drag.current = null;
    if (!sender.busy) releaseSoon();
  }

  const faderProps = {
    onPointerDown(event: PointerEvent<HTMLDivElement>) {
      // A second finger on the same fader is ignored.
      if (!active || drag.current || event.button !== 0) return;
      event.preventDefault();
      event.currentTarget.setPointerCapture(event.pointerId);
      window.clearTimeout(release.current);
      const level = local ?? serverLevel;
      const travel = Math.max(MIN_TRAVEL_PX, event.currentTarget.clientHeight);
      drag.current = { pointer: event.pointerId, y: event.clientY, level, travel, moved: level };
      setLocal(level);
    },
    onPointerMove(event: PointerEvent) {
      const current = drag.current;
      if (current?.pointer !== event.pointerId) return;
      // Relative to where the drag began, so touching the track never makes the volume jump.
      const level = clamp(current.level + (current.y - event.clientY) / current.travel);
      if (level === current.moved) return;
      current.moved = level;
      move(level);
    },
    onPointerUp: end,
    onPointerCancel: end,
    onLostPointerCapture: end,
    onKeyDown(event: KeyboardEvent) {
      const up = event.key === "ArrowUp" || event.key === "ArrowRight";
      const down = event.key === "ArrowDown" || event.key === "ArrowLeft";
      if (!active || (!up && !down)) return;
      event.preventDefault();
      move(clamp((local ?? serverLevel) + (up ? KEY_STEP : -KEY_STEP)));
    },
  };

  return { local, faderProps };
}

function Plus() {
  return (
    <svg viewBox="0 0 24 24" width="40" height="40" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
      <path d="M12 5v14M5 12h14" />
    </svg>
  );
}

function Speaker({ struck }: { struck: boolean }) {
  return (
    <svg viewBox="0 0 24 24" width="30" height="30" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M3 9h4l5-4v14l-5-4H3z" fill="currentColor" />
      {struck ? <path d="M3 3l18 18" strokeWidth="3" /> : <path d="M16 9a4 4 0 0 1 0 6M18.5 6a8 8 0 0 1 0 12" />}
    </svg>
  );
}

function Picker({ channel, state, onChoose, onClose }: {
  channel: Channel;
  state: DeckState;
  onChoose: (kind: "obs" | "app" | null, target: string | null) => void;
  onClose: () => void;
}) {
  const lists = [
    {
      kind: "obs" as const,
      title: "OBS mix",
      items: state.audio.inputs,
      empty: state.obs.status === "connected" ? "OBS has no sound sources." : "OBS isn't connected",
    },
    {
      kind: "app" as const,
      title: "Windows apps that are playing sound",
      items: state.audio.apps,
      empty: "No app is playing sound. Start it, then come back.",
    },
  ];
  const title = `What should ${channel.name} control?`;

  return (
    <div className="picker" role="dialog" aria-modal="true" aria-label={title}>
      <div className="panel">
        <h2>{title}</h2>
        <div className="lists">
          {lists.map(({ kind, title, items, empty }) => (
            <div key={kind} className="list">
              <h3>{title}</h3>
              {items.length === 0 && <p>{empty}</p>}
              {items.map((item) => {
                const current = channel.kind === kind && channel.target === item;
                return (
                  <button key={item} className={`chip pick${current ? " chosen" : ""}`} aria-pressed={current} onClick={() => onChoose(kind, item)}>
                    {current ? "✓ " : ""}
                    {kind === "app" ? appName(item) : item}
                  </button>
                );
              })}
            </div>
          ))}
        </div>
        <div className="actions">
          <button className={`chip${channel.target === null ? " chosen" : ""}`} aria-pressed={channel.target === null} onClick={() => onChoose(null, null)}>
            {channel.target === null ? "✓ " : ""}Nothing
          </button>
          <button className="chip" onClick={onClose}>Close</button>
        </div>
      </div>
    </div>
  );
}
