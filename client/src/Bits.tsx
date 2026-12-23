// Signature bits: one press sets off a short effect on stream, which then undoes itself.

import type { Taps } from "./Mixer.tsx";
import { HoldButton } from "./ShowBar.tsx";
import type { DeckState } from "./state.ts";

export function Bits({ state, online, taps }: { state: DeckState; online: boolean; taps: Taps }) {
  const fire = online ? state.bits.fire : null;
  return (
    <div className="bits">
      {fire === "ready" ? (
        <HoldButton className={`bit${taps.mark("fire")}`} onHeld={() => taps.tap("fire", "fire.play", {})}>
          <span className="name">FIRE</span>
          <span className="note">Hold to terminate someone</span>
        </HoldButton>
      ) : (
        <button className={`bit${fire === "running" ? " running" : ""}`} disabled>
          <span className="name">{fire === "running" ? "TERMINATED" : "FIRE"}</span>
          <span className="note">{fire === "running" ? "Ends by itself" : "Not available in OBS"}</span>
        </button>
      )}
    </div>
  );
}
