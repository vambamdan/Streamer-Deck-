// The soundboard: tiles that play sounds on stream, with their own volume beside them.

import type { CSSProperties } from "react";
import type { Connection } from "./connection.ts";
import { Strip, type Taps } from "./Mixer.tsx";
import type { DeckState } from "./state.ts";

/** This channel's strip is shown here instead of on the Volume page. */
export const SOUNDS_CHANNEL = "sounds";

function columnsFor(count: number): number {
  if (window.innerWidth < 500) return 2;
  return Math.min(window.innerWidth > window.innerHeight ? 5 : 4, Math.max(3, Math.ceil(Math.sqrt(count))));
}

export function Sounds({ connection, state, online, taps }: {
  connection: Connection;
  state: DeckState;
  online: boolean;
  taps: Taps;
}) {
  const { list, playing, available } = state.sounds;
  const usable = online && available;
  const channel = state.channels[SOUNDS_CHANNEL];

  return (
    <div className={`sounds${online ? "" : " dim"}`}>
      {list.length === 0 ? (
        <p className="empty">No sounds yet. Put sound files in the "sounds" folder on the PC, and they appear here.</p>
      ) : (
        <div className="tiles" style={{ "--columns": columnsFor(list.length) } as CSSProperties}>
          {list.map(({ id, name }) => (
            <button
              key={id}
              className={`tile${usable && playing === id ? " playing" : ""}${taps.mark(`sound:${id}`)}`}
              disabled={!usable}
              onClick={() => taps.tap(`sound:${id}`, "sound.play", { id })}
            >
              <span className="name">{name}</span>
              <span className="note">{usable && playing === id ? "▶ Playing" : ""}</span>
            </button>
          ))}
        </div>
      )}
      {channel && (
        <Strip id={SOUNDS_CHANNEL} channel={channel} connection={connection} online={online}
          obsConnected={state.obs.status === "connected"} taps={taps} />
      )}
    </div>
  );
}

export function SoundControls({ state, online, taps }: { state: DeckState; online: boolean; taps: Taps }) {
  const { available, playing, heard } = state.sounds;
  const usable = online && available;
  return (
    <div className={`transitions${usable ? "" : " dim"}`}>
      <button className={`chip stop${usable && playing ? " active" : ""}${taps.mark("sound:stop")}`} disabled={!usable} onClick={() => taps.tap("sound:stop", "sound.stop", {})}>
        ■ Stop sound
      </button>
      <div className="choice" role="group" aria-label="Who hears the sounds">
        <span>Who hears it</span>
        {([[false, "Viewers only"], [true, "Viewers and me"]] as const).map(([on, label]) => (
          <button key={label} className={`chip${heard === on ? " chosen" : ""}${taps.mark(`heard:${on}`)}`} aria-pressed={heard === on} disabled={!usable}
            onClick={() => taps.tap(`heard:${on}`, "sound.heard", { on })}>
            {label}
          </button>
        ))}
      </div>
    </div>
  );
}
