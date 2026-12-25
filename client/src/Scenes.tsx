// The scenes: up to six in fixed places on the Show page, and all of them under More.

import type { CSSProperties } from "react";
import type { Taps } from "./Mixer.tsx";
import type { DeckState } from "./state.ts";

interface Props {
  state: DeckState;
  usable: boolean;
  taps: Taps;
}

/** An empty place stays empty, so the other scenes never move. */
export function SceneGrid({ state: { obs }, usable, taps: { tap, mark }, places, columns, className = "" }: Props & {
  places: (string | null)[];
  columns: number;
  className?: string;
}) {
  const studio = usable && obs.studio === true;
  return (
    <div className={`scenes ${className}${usable ? "" : " dim"}`} style={{ "--columns": columns } as CSSProperties}>
      {places.map((scene, place) => {
        if (scene === null) return <span key={`empty ${place}`} />;
        const live = usable && scene === obs.scene;
        const next = studio && !live && scene === obs.preview;
        const key = `scene:${scene}`;
        return (
          <button
            key={scene}
            className={`scene${live ? " live" : next ? " next" : ""}${mark(key)}`}
            aria-pressed={live}
            disabled={!usable}
            onClick={() => tap(key, studio ? "studio.preview" : "scene.switch", { scene })}
          >
            <span className="numeral" aria-hidden="true">{place + 1}</span>
            <span className="note">{mark(key) === " failed" ? "Didn't switch" : live ? "On screen" : next ? "Ready to take" : ""}</span>
            <span className="plate"><span className="name">{scene}</span></span>
          </button>
        );
      })}
    </div>
  );
}

/** Only in studio mode: puts the prepared scene on screen. */
export function Take({ state: { obs }, usable, taps: { tap, mark } }: Props) {
  if (!usable || obs.studio !== true) return null;
  const ready = obs.preview !== null && obs.preview !== obs.scene;
  return (
    <button className={`chip main take${mark("take")}`} disabled={!ready} onClick={() => tap("take", "studio.take", {})}>
      TAKE{ready ? `: ${obs.preview}` : ""}
    </button>
  );
}
