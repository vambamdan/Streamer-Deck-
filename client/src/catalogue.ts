// Everything a key can be told to do, in plain words, made from what the PC has right now.

import type { DeckState, KeyStep } from "./state.ts";

export interface Option {
  label: string;
  action: string;
  args: KeyStep["args"];
}
export interface Group {
  title: string;
  options: Option[];
}

const LEVELS = [0, 0.25, 0.5, 0.75, 1];
const MINUTES = [1, 5, 10, 15, 30];

export function catalogue(state: DeckState): Group[] {
  const { obs, channels, sounds, view, keys } = state;
  const option = (label: string, action: string, args: KeyStep["args"] = {}): Option => ({ label, action, args });
  const groups: Group[] = [
    { title: "Scenes", options: obs.scenes.map((scene) => option(`Scene: ${scene}`, "scene.switch", { scene })) },
    { title: "Sounds", options: [...sounds.list.map(({ id, name }) => option(`Play: ${name}`, "sound.play", { id })), option("Stop all sounds", "sound.stop")] },
    {
      title: "Volume",
      options: Object.entries(channels).flatMap(([channel, { name }]) => [
        option(`Mute ${name}`, "volume.mute", { channel, muted: true }),
        option(`Unmute ${name}`, "volume.mute", { channel, muted: false }),
        ...LEVELS.map((level) => option(`${name} volume ${level * 100}%`, "volume.set", { channel, level })),
      ]),
    },
    { title: "Bits", options: [option("Fire someone", "fire.play"), option("I died", "stock.died"), option("Share price on screen", "stock.shown", { on: true }), option("Share price only on a death", "stock.shown", { on: false })] },
    {
      title: "Zoom (scene on screen)",
      options: view.items.filter((item) => item.zoomable).flatMap(({ name: source }) => {
        const now = view.zooms[source];
        return [
          ...(now ? [option(`Zoom ${source} exactly as it is now (${now.zoom.toFixed(1)}×)`, "zoom.aim", { source, ...now })] : []),
          ...[1.5, 2, 3].map((zoom) => option(`Zoom ${source} ${zoom}×`, "zoom.aim", { source, zoom, x: 0.5, y: 0.5 })),
          option(`Zoom ${source} back to normal`, "zoom.aim", { source, zoom: 1, x: 0.5, y: 0.5 }),
        ];
      }),
    },
    {
      title: "Sources (scene on screen)",
      options: view.items.flatMap(({ name: source }) => [option(`Show ${source}`, "source.visible", { source, on: true }), option(`Hide ${source}`, "source.visible", { source, on: false })]),
    },
    {
      title: "Filters",
      options: view.filters.flatMap(({ source, name: filter }) => [
        option(`${source}: ${filter} on`, "filter.set", { source, filter, on: true }),
        option(`${source}: ${filter} off`, "filter.set", { source, filter, on: false }),
      ]),
    },
    {
      title: "Transitions",
      options: [
        option("Transitions on", "transition.enabled", { on: true }),
        option("Transitions off", "transition.enabled", { on: false }),
        ...obs.transitions.map(({ name: transition }) => option(`Transition: ${transition}`, "transition.set", { transition })),
      ],
    },
    {
      title: "Recording",
      options: [
        option("Start recording", "record.set", { on: true }),
        option("Pause recording", "record.pause", { on: true }),
        option("Resume recording", "record.pause", { on: false }),
        option("Mark this moment", "record.chapter"),
        option("Screenshot", "screen.shot"),
        option("Start replay", "replay.start"),
        option("Save replay", "replay.save"),
      ],
    },
    {
      title: "OBS",
      options: [
        option("Studio mode on", "studio.set", { on: true }),
        option("Studio mode off", "studio.set", { on: false }),
        option("Take (preview on screen)", "studio.take"),
        option("Virtual camera on", "camera.set", { on: true }),
        option("Virtual camera off", "camera.set", { on: false }),
      ],
    },
    {
      title: "PC",
      options: [
        option("Play or pause music", "media.press", { key: "play" }),
        option("Next track", "media.press", { key: "next" }),
        option("Previous track", "media.press", { key: "previous" }),
        ...keys.shortcuts.map(({ id, name }) => option(`Shortcut: ${name}`, "shortcut.run", { id })),
      ],
    },
    {
      title: "Timer",
      options: [...MINUTES.map((n) => option(`Timer: ${n} min`, "timer.start", { seconds: n * 60 })), option("Stopwatch", "timer.start", { seconds: 0 }), option("Clear the timer", "timer.stop")],
    },
  ];
  return groups.filter((group) => group.options.length > 0);
}

const same = (a: KeyStep["args"], b: KeyStep["args"]) =>
  Object.keys(a).length === Object.keys(b).length && Object.entries(a).every(([name, value]) => b[name] === value);

/** What a step does. Sources of another scene are not in the catalogue, so those are described from the step itself. */
export function describe(step: KeyStep, groups: Group[]): string {
  for (const group of groups) {
    const found = group.options.find((option) => option.action === step.action && same(option.args, step.args));
    if (found) return found.label;
  }
  const { args } = step;
  switch (step.action) {
    case "zoom.aim":
      return args.zoom === 1 ? `Zoom ${args.source} back to normal` : `Zoom ${args.source} ${Number(args.zoom).toFixed(1)}×`;
    case "source.visible":
      return `${args.on ? "Show" : "Hide"} ${args.source}`;
    case "filter.set":
      return `${args.source}: ${args.filter} ${args.on ? "on" : "off"}`;
    case "scene.switch":
      return `Scene: ${args.scene} (not in OBS now)`;
    case "sound.play":
      return "A sound that is gone";
    default:
      return "Not available now";
  }
}
