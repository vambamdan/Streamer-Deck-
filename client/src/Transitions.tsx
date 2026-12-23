// The transitions switch, and which transition is used while it is on.

import type { Taps } from "./Mixer.tsx";
import type { DeckState } from "./state.ts";

export function Transitions({ state, usable, taps }: { state: DeckState; usable: boolean; taps: Taps }) {
  const { tap, mark } = taps;
  const { transitions, transition } = state.obs;
  const current = transitions.find((t) => t.name === transition);
  if (!current) return null;
  const on = !current.cut;
  return (
    <div className={`transitions${usable ? "" : " dim"}`}>
      <button
        className={`chip switch${on ? " on" : ""}${mark("transitions")}`}
        role="switch"
        aria-checked={on}
        disabled={!usable}
        onClick={() => tap("transitions", "transition.enabled", { on: !on })}
      >
        <span className="track" aria-hidden="true" />
        Transitions {on ? "on" : "off"}
      </button>
      {!on && <div className="choice"><span>Scenes switch instantly</span></div>}
      {on && (
        <div className="choice" role="group" aria-label="Transition">
          {transitions.filter((t) => !t.cut).map(({ name }) => (
            <button
              key={name}
              className={`chip${name === transition ? " chosen" : ""}${mark(`transition:${name}`)}`}
              aria-pressed={name === transition}
              disabled={!usable}
              onClick={() => tap(`transition:${name}`, "transition.set", { transition: name })}
            >
              {name}
            </button>
          ))}
        </div>
      )}
      {on && !current.fixed && <Durations state={state} usable={usable} taps={taps} />}
    </div>
  );
}

function Durations({ state, usable, taps: { tap, mark } }: { state: DeckState; usable: boolean; taps: Taps }) {
  const current = state.obs.duration_ms;
  const choices = [...state.deck.durations_ms];
  // A duration typed in OBS itself still shows up as the chosen one.
  if (current !== null && !choices.includes(current)) choices.push(current);
  choices.sort((a, b) => a - b);
  return (
    <div className="choice" role="group" aria-label="Transition duration">
      {choices.map((ms) => (
        <button
          key={ms}
          className={`chip${ms === current ? " chosen" : ""}${mark(`duration:${ms}`)}`}
          aria-pressed={ms === current}
          disabled={!usable}
          onClick={() => tap(`duration:${ms}`, "transition.duration", { ms })}
        >
          {ms / 1000} s
        </button>
      ))}
    </div>
  );
}
