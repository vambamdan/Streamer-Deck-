// Everything that is for before or after the show, out of the way of the live controls.

import { useEffect, useState } from "react";
import { SharePrice } from "./Bits.tsx";
import { Switch } from "./Camera.tsx";
import { explain } from "./errors.ts";
import { Keys } from "./Keys.tsx";
import type { Taps } from "./Mixer.tsx";
import { fill, put, SCENE_PLACES, SOUND_PLACES } from "./places.ts";
import { SceneGrid, Take } from "./Scenes.tsx";
import type { DeckState } from "./state.ts";
import { Tools } from "./Tools.tsx";
import { Transitions } from "./Transitions.tsx";

const PARTS = ["All scenes", "Keys", "Tools", "Shares", "Show page", "Earpiece"] as const;
type Part = (typeof PARTS)[number];
const PART_KEY = "deck-more";
const LOUDNESS = [[30, "Quiet"], [55, "Medium"], [80, "Loud"], [100, "Loudest"]] as const;

interface Props {
  state: DeckState;
  online: boolean;
  usable: boolean;
  taps: Taps;
}

export function More(props: Props) {
  const { state, online, usable, taps } = props;
  const [part, setPart] = useState<Part>(() => PARTS.find((name) => name === sessionStorage.getItem(PART_KEY)) ?? "All scenes");
  useEffect(() => sessionStorage.setItem(PART_KEY, part), [part]);
  const count = state.obs.scenes.length;
  const tall = window.innerWidth < window.innerHeight;
  return (
    <div className="more">
      <div className="subs" role="group" aria-label="Part">
        {PARTS.map((name) => (
          <button key={name} className={`chip sub${part === name ? " chosen" : ""}`} aria-pressed={part === name} onClick={() => setPart(name)}>{name}</button>
        ))}
      </div>
      <div className="part">
        {part === "All scenes" && (
          <div className="showpage">
            <SceneGrid state={state} usable={usable} taps={taps} places={state.obs.scenes} columns={tall ? 2 : count > 9 ? 4 : 3} className={count > 6 ? "many" : "rows"} />
            <Take state={state} usable={usable} taps={taps} />
            <Transitions state={state} usable={usable} taps={taps} />
          </div>
        )}
        {part === "Keys" && <Keys state={state} online={online} taps={taps} />}
        {part === "Tools" && <Tools state={state} online={online} taps={taps} />}
        {part === "Shares" && <div className="tools-page"><SharePrice state={state} online={online} taps={taps} /></div>}
        {part === "Show page" && <Places {...props} />}
        {part === "Earpiece" && <Earpiece {...props} />}
      </div>
    </div>
  );
}

/** Chooses what sits where on the Show page. */
function Places({ state, online, taps: { tap, mark } }: Props) {
  const [picking, setPicking] = useState<{ kind: "scenes" | "sounds"; place: number } | null>(null);
  const kinds = {
    scenes: { title: "Scenes", size: SCENE_PLACES, columns: 3, items: state.obs.scenes.map((name) => ({ id: name, name })) },
    sounds: { title: "Sounds", size: SOUND_PLACES, columns: 4, items: state.sounds.list },
  };
  const placesOf = (kind: "scenes" | "sounds") => fill(state.show[kind], kinds[kind].items.map((item) => item.id), kinds[kind].size);
  const choose = (item: string | null) => {
    if (!picking) return;
    const { kind, place } = picking;
    tap(`show:${kind}`, `show.${kind}`, { places: put(placesOf(kind), place, item, kinds[kind].size) });
    setPicking(null);
  };
  return (
    <div className="tools-page single">
      <p>Tap a place to choose what goes there. Up to three scenes become tall pillars.</p>
      {(["scenes", "sounds"] as const).map((kind) => {
        const { title, size, columns, items } = kinds[kind];
        const places = placesOf(kind);
        return (
          <section key={kind} className="card" aria-label={title}>
            <div className="row between">
              <h2>{title}</h2>
              <button className={`chip${mark(`show:${kind}`)}`} disabled={!online || state.show[kind] === null} onClick={() => tap(`show:${kind}`, `show.${kind}`, { places: null })}>
                Use the first ones
              </button>
            </div>
            <div className="places" style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` }}>
              {Array.from({ length: size }, (_, place) => {
                const name = items.find((item) => item.id === places[place])?.name;
                return (
                  <button key={place} className={`chip place${name ? "" : " vacant"}`} disabled={!online} onClick={() => setPicking({ kind, place })}>
                    {name ?? "Empty"}
                  </button>
                );
              })}
            </div>
          </section>
        );
      })}
      {picking && online && (
        <div className="picker" role="dialog" aria-modal="true" aria-label="Choose for this place">
          <div className="panel">
            <h2>{kinds[picking.kind].title}, place {picking.place + 1}</h2>
            <div className="lists">
              <div className="list wide">
                {kinds[picking.kind].items.map(({ id, name }) => (
                  <button key={id} className={`chip pick${placesOf(picking.kind)[picking.place] === id ? " chosen" : ""}`} onClick={() => choose(id)}>{name}</button>
                ))}
              </div>
            </div>
            <div className="actions">
              <button className="chip" onClick={() => choose(null)}>Leave empty</button>
              <button className="chip" onClick={() => setPicking(null)}>Close</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function Earpiece({ state: { ear }, online, taps: { tap, mark } }: Props) {
  return (
    <div className="tools-page single">
      <section className="card" aria-label="Earpiece">
        <h2>Your producer</h2>
        <p>A voice in your headphones tells you what just happened: the scene, muted or not, live, marked, or that a tap didn't work. Viewers don't hear it.</p>
        <Switch on={ear.on} className={mark("ear")} disabled={!online} label={ear.on ? "Voice on" : "Voice off"} onFlip={() => tap("ear", "ear.set", { on: !ear.on })} />
        {ear.problem && <p className="warning">{explain(ear.problem)}</p>}
        <h2>Your headphones</h2>
        <p>Choose headphones, not speakers: your mic would pick up the voice. It says hello when you tap the right one.</p>
        <div className="stack">
          {ear.outputs.length === 0 && <p>The PC has no sound output right now.</p>}
          {ear.outputs.map((output) => (
            <button key={output} className={`chip pick${ear.output === output ? " chosen" : ""}${mark(`ear:${output}`)}`} aria-pressed={ear.output === output} disabled={!online}
              onClick={() => tap(`ear:${output}`, "ear.output", { output })}>
              {ear.output === output ? "✓ " : ""}{output}
            </button>
          ))}
        </div>
        <h2>How loud</h2>
        <div className="row">
          {LOUDNESS.map(([loudness, label]) => (
            <button key={loudness} className={`chip${ear.loudness === loudness ? " chosen" : ""}${mark(`loud:${loudness}`)}`} aria-pressed={ear.loudness === loudness} disabled={!online || !ear.on}
              onClick={() => tap(`loud:${loudness}`, "ear.loudness", { loudness })}>
              {label}
            </button>
          ))}
        </div>
      </section>
    </div>
  );
}
