// The soundboard: pads that play sounds the moment a finger lands, and a switch that kills them all.

import { useRef, type CSSProperties, type PointerEvent, type ReactNode } from "react";
import type { Connection } from "./connection.ts";
import { Strip, type Taps } from "./Mixer.tsx";
import type { DeckState } from "./state.ts";

/** This channel's strip is shown here instead of on the Volume page. */
export const SOUNDS_CHANNEL = "sounds";

function columnsFor(count: number): number {
  if (window.innerWidth < 500) return 2;
  const wide = window.innerWidth > window.innerHeight;
  const most = wide ? (count > 20 ? 6 : 5) : 4;
  return Math.min(most, Math.max(3, Math.ceil(Math.sqrt(count))));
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
  const grid = useRef<HTMLDivElement>(null);
  const scrolls = () => grid.current !== null && grid.current.scrollHeight > grid.current.clientHeight + 1;

  return (
    <div className={`sounds${online ? "" : " dim"}`}>
      {list.length === 0 ? (
        <p className="empty">No sounds yet. Put sound files in the "sounds" folder on the PC, and they appear here.</p>
      ) : (
        <div className="tiles" ref={grid} style={{ "--columns": columnsFor(list.length) } as CSSProperties}>
          {list.map(({ id, name }) => {
            const on = usable && playing.includes(id);
            return (
              <Pad
                key={id}
                className={`tile${on ? " playing" : ""}${taps.mark(`sound:${id}`) === " failed" ? " failed" : ""}`}
                disabled={!usable}
                scrolls={scrolls}
                onHit={() => taps.tap(`sound:${id}`, "sound.play", { id })}
              >
                <span className="name">{name}</span>
              </Pad>
            );
          })}
        </div>
      )}
      <div className="side">
        <Pad
          className={`kill${usable && playing.length > 0 ? " active" : ""}`}
          disabled={!usable}
          onHit={() => taps.tap("sound:stop", "sound.stop", {})}
        >
          <span className="name">■ KILL</span>
          <span className="note">all sounds</span>
        </Pad>
        {channel && (
          <Strip id={SOUNDS_CHANNEL} channel={channel} connection={connection} online={online}
            obsConnected={state.obs.status === "connected"} taps={taps} />
        )}
      </div>
    </div>
  );
}

/** Acts when touched, not when released, and works with several fingers at once. */
function Pad({ className, disabled, scrolls, onHit, children }: {
  className: string;
  disabled: boolean;
  /** While the pads scroll, a touch may be the start of a swipe, so only a finished tap counts. */
  scrolls?: () => boolean;
  onHit: () => void;
  children: ReactNode;
}) {
  const handled = useRef(false);
  function hit(button: HTMLButtonElement) {
    onHit();
    // Every hit flashes, also when the pad is already lit.
    button.animate?.([{ filter: "brightness(1.9)" }, { filter: "none" }], 160);
  }
  return (
    <button
      className={className}
      disabled={disabled}
      onPointerDown={(event: PointerEvent<HTMLButtonElement>) => {
        handled.current = event.button === 0 && !scrolls?.();
        if (handled.current) hit(event.currentTarget);
      }}
      onClick={(event) => {
        if (!handled.current || event.detail === 0) hit(event.currentTarget); // detail 0: keyboard
        handled.current = false;
      }}
    >
      {children}
    </button>
  );
}

export function SoundControls({ state, online, taps }: { state: DeckState; online: boolean; taps: Taps }) {
  const { available, heard } = state.sounds;
  const usable = online && available;
  return (
    <div className={`transitions${usable ? "" : " dim"}`}>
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
