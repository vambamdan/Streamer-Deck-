// Signature bits: one press sets off a short effect on stream.

import type { Taps } from "./Mixer.tsx";
import { HoldButton } from "./ShowBar.tsx";
import type { DeckState } from "./state.ts";

interface Props {
  state: DeckState;
  online: boolean;
  taps: Taps;
}

export function Fire({ state, online, taps }: Props) {
  const fire = online ? state.bits.fire : null;
  if (fire === "ready") {
    return (
      <HoldButton className={`bit${taps.mark("fire")}`} onHeld={() => taps.tap("fire", "fire.play", {})}>
        <span className="name">FIRE</span>
        <span className="note">Hold to terminate</span>
      </HoldButton>
    );
  }
  return (
    <button className={`bit${fire === "running" ? " running" : ""}`} disabled>
      <span className="name">{fire === "running" ? "TERMINATED" : "FIRE"}</span>
      <span className="note">{fire === "running" ? "Ends by itself" : "Not in OBS"}</span>
    </button>
  );
}

export function Died({ state, online, taps: { tap, mark } }: Props) {
  const stock = online ? state.bits.stock : null;
  return (
    <button className={`bit died${mark("died")}`} disabled={stock === null} onClick={() => tap("died", "stock.died", {})}>
      <span className="name">I DIED</span>
      {stock && <span className="price">▼ ${stock.price.toFixed(2)}</span>}
      <span className="note">{stock ? `Deaths: ${stock.deaths}` : "Not in OBS"}</span>
    </button>
  );
}

/** What you need before or after the show, away from the big button. */
export function SharePrice({ state, online, taps: { tap, mark } }: Props) {
  const stock = online ? state.bits.stock : null;
  const usable = stock !== null;
  return (
    <section className="card" aria-label="Share price">
      <h2>Share price</h2>
      <strong className="clock">{stock ? `$${stock.price.toFixed(2)}` : "Not in OBS"}</strong>
      <div className="row">
        <button className={`chip switch${stock?.shown ? " on" : ""}${mark("shown")}`} role="switch" aria-checked={stock?.shown ?? false} disabled={!usable}
          onClick={() => tap("shown", "stock.shown", { on: !stock?.shown })}>
          <span className="track" aria-hidden="true" />
          Always on screen
        </button>
        <button className={`chip${mark("undo")}`} disabled={!stock?.undo} onClick={() => tap("undo", "stock.undo", {})}>Undo last death</button>
        {usable ? (
          <HoldButton className={`chip${mark("reset")}`} onHeld={() => tap("reset", "stock.reset", {})}><span>Hold to reset</span></HoldButton>
        ) : (
          <button className="chip" disabled>Hold to reset</button>
        )}
      </div>
      <p>The big I DIED button is always on the right of the deck.</p>
    </section>
  );
}
