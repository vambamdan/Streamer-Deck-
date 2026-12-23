// Signature bits: one press sets off a short effect on stream.

import type { Taps } from "./Mixer.tsx";
import { HoldButton } from "./ShowBar.tsx";
import type { DeckState } from "./state.ts";

interface Props {
  state: DeckState;
  online: boolean;
  taps: Taps;
}

export function Bits(props: Props) {
  return (
    <div className="bits">
      <Fire {...props} />
      <SharePrice {...props} />
    </div>
  );
}

function Fire({ state, online, taps }: Props) {
  const fire = online ? state.bits.fire : null;
  if (fire === "ready") {
    return (
      <HoldButton className={`bit${taps.mark("fire")}`} onHeld={() => taps.tap("fire", "fire.play", {})}>
        <span className="name">FIRE</span>
        <span className="note">Hold to terminate someone</span>
      </HoldButton>
    );
  }
  return (
    <button className={`bit${fire === "running" ? " running" : ""}`} disabled>
      <span className="name">{fire === "running" ? "TERMINATED" : "FIRE"}</span>
      <span className="note">{fire === "running" ? "Ends by itself" : "Not available in OBS"}</span>
    </button>
  );
}

function SharePrice({ state, online, taps: { tap, mark } }: Props) {
  const stock = online ? state.bits.stock : null;
  const usable = stock !== null;
  return (
    <section className="stock" aria-label="Share price">
      <button className={`bit died${mark("died")}`} disabled={!usable} onClick={() => tap("died", "stock.died", {})}>
        <span className="name">I DIED</span>
        <span className="price">{stock ? `$${stock.price.toFixed(2)}` : ""}</span>
        <span className="note">{stock ? `Deaths: ${stock.deaths}` : "Not available in OBS"}</span>
      </button>
      <div className="tools">
        <button className={`chip switch${stock?.shown ? " on" : ""}${mark("shown")}`} role="switch" aria-checked={stock?.shown ?? false} disabled={!usable}
          onClick={() => tap("shown", "stock.shown", { on: !stock?.shown })}>
          <span className="track" aria-hidden="true" />
          Always on screen
        </button>
        <button className={`chip${mark("undo")}`} disabled={!stock?.undo} onClick={() => tap("undo", "stock.undo", {})}>Undo</button>
        {usable ? (
          <HoldButton className={`chip${mark("reset")}`} onHeld={() => tap("reset", "stock.reset", {})}><span>Hold to reset</span></HoldButton>
        ) : (
          <button className="chip" disabled>Hold to reset</button>
        )}
      </div>
    </section>
  );
}
