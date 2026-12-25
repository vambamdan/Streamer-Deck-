// The page for 90% of the show: scenes above, favourite sounds below, each always in the same place.

import type { Taps } from "./Mixer.tsx";
import { fill, SCENE_PLACES, SOUND_PLACES } from "./places.ts";
import { SceneGrid, Take } from "./Scenes.tsx";
import { SoundPads } from "./Sounds.tsx";
import type { DeckState } from "./state.ts";

export function Show({ state, online, usable, taps }: { state: DeckState; online: boolean; usable: boolean; taps: Taps }) {
  const scenes = fill(state.show.scenes, state.obs.scenes, SCENE_PLACES);
  const { list } = state.sounds;
  const sounds = fill(state.show.sounds, list.map((sound) => sound.id), SOUND_PLACES);
  return (
    <div className="showpage">
      <SceneGrid state={state} usable={usable} taps={taps} places={scenes} columns={3} className={scenes.length <= 3 ? "pillars" : "rows"} />
      <Take state={state} usable={usable} taps={taps} />
      {sounds.length > 0 && <SoundPads state={state} online={online} taps={taps} places={sounds.map((id) => list.find((sound) => sound.id === id) ?? null)} columns={4} />}
    </div>
  );
}
