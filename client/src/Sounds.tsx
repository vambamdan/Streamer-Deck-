// The soundboard: pads that play sounds the moment a finger lands, and a switch that kills them all.

import { useRef, type CSSProperties, type PointerEvent, type ReactNode } from "react";
import type { Taps } from "./Mixer.tsx";
import type { DeckState } from "./state.ts";

type Sound = DeckState["sounds"]["list"][number];
interface Props {
  state: DeckState;
  online: boolean;
  taps: Taps;
}

/** Every sound there is, in five fixed columns. */
export function Sounds(props: Props) {
  const { list } = props.state.sounds;
  if (list.length === 0) return <p className="empty">No sounds yet. Put sound files in the "sounds" folder on the PC, and they appear here.</p>;
  return <SoundPads {...props} places={list} columns={window.innerWidth < 500 ? 3 : window.innerWidth < window.innerHeight ? 4 : 5} />;
}

/** An empty place stays empty, so the other pads never move. */
export function SoundPads({ state, online, taps, places, columns }: Props & { places: (Sound | null)[]; columns: number }) {
  const { playing, available } = state.sounds;
  const usable = online && available;
  const grid = useRef<HTMLDivElement>(null);
  const scrolls = () => grid.current !== null && grid.current.scrollHeight > grid.current.clientHeight + 1;
  return (
    <div className="tiles" ref={grid} style={{ "--columns": columns } as CSSProperties}>
      {places.map((sound, place) => sound === null ? <span key={`empty ${place}`} /> : (
        <Pad
          key={sound.id}
          className={`tile${usable && playing.includes(sound.id) ? " playing" : ""}${taps.mark(`sound:${sound.id}`) === " failed" ? " failed" : ""}`}
          disabled={!usable}
          scrolls={scrolls}
          onHit={() => taps.tap(`sound:${sound.id}`, "sound.play", { id: sound.id })}
        >
          <span className="name">{sound.name}</span>
        </Pad>
      ))}
    </div>
  );
}

export function Kill({ state, online, taps }: Props) {
  const usable = online && state.sounds.available;
  const playing = usable && state.sounds.playing.length > 0;
  return (
    <Pad className={`kill${playing ? " active" : ""}`} disabled={!usable} onHit={() => taps.tap("sound:stop", "sound.stop", {})}>
      <span className="square" aria-hidden="true" />
      <span className="name">KILL SOUNDS</span>
      <span className="note">{playing ? "Tap to silence" : usable ? "Nothing playing" : "Not available"}</span>
    </Pad>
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

export function SoundControls({ state, online, taps }: Props) {
  const { available, heard } = state.sounds;
  const usable = online && available;
  return (
    <div className={`transitions${usable ? "" : " dim"}`}>
      <div className="choice" role="group" aria-label="Who hears the soundboard">
        <span>Who hears the soundboard</span>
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
