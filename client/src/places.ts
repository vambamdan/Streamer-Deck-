// Which scene or sound sits in which place on the Show page.

export const SCENE_PLACES = 6;
export const SOUND_PLACES = 8;

/** What to show: the user's choice, or the first ones there are. Something that no longer exists leaves its place empty. */
export function fill(chosen: (string | null)[] | null, existing: string[], size: number): (string | null)[] {
  if (chosen === null) return existing.slice(0, size);
  return chosen.map((item) => (item !== null && existing.includes(item) ? item : null));
}

/** Puts an item in a place. If it already sat somewhere else, the two trade places. */
export function put(places: (string | null)[], place: number, item: string | null, size: number): (string | null)[] {
  const next = Array.from({ length: size }, (_, i) => places[i] ?? null);
  const from = item === null ? -1 : next.indexOf(item);
  if (from >= 0) next[from] = next[place];
  next[place] = item;
  while (next.length > 0 && next[next.length - 1] === null) next.pop();
  return next;
}
