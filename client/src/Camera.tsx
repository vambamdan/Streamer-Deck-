// The zoom joystick, and switches for what the scene on screen shows.

import { useEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent } from "react";
import type { Connection } from "./connection.ts";
import type { Taps } from "./Mixer.tsx";
import type { Aim, DeckState } from "./state.ts";
import { AimSender, levelToZoom, MAX_ZOOM, pan, WHOLE, zoomTo, zoomToLevel } from "./zoom.ts";

const PRESETS = [1, 1.5, 2, 3];
/** How long the page keeps showing its own aim after the last move settles. */
const HOLD_MS = 400;

export function Camera({ connection, state, online, taps }: {
  connection: Connection;
  state: DeckState;
  online: boolean;
  taps: Taps;
}) {
  const usable = online && state.obs.status === "connected";
  const studio = usable && state.obs.studio === true;
  const { items, zooms } = state.view;
  const choices = items.filter((item) => item.zoomable || zooms[item.name]);
  const [chosen, setChosen] = useState<string | null>(null);
  // What is already zoomed comes first: that is the one to steer or undo.
  const source = choices.find((item) => item.name === chosen)?.name ?? choices.find((item) => zooms[item.name])?.name ?? choices[0]?.name;
  return (
    <div className={`camera${usable ? "" : " dim"}`}>
      <section className="zoomer" aria-label="Zoom">
        <div className="choice" role="group" aria-label="What to zoom">
          <span>Zoom</span>
          {choices.map(({ name }) => (
            <button key={name} className={`chip${name === source ? " chosen" : ""}`} aria-pressed={name === source} onClick={() => setChosen(name)}>
              {name}
            </button>
          ))}
        </div>
        {studio ? (
          <p className="empty">Studio mode is on. OBS then shows viewers a copy of the scene, so zooming and hiding would not reach them. Turn studio mode off under More, Tools, to use these.</p>
        ) : source && usable ? (
          // A new source or scene starts fresh, so a drag never carries over to it.
          <Joystick key={`${state.obs.scene}:${source}`} source={source} scene={state.obs.scene!} aim={zooms[source] ?? WHOLE} connection={connection} fail={taps.fail} />
        ) : (
          <p className="empty">{usable ? "This scene has no picture to zoom right now." : "OBS isn't connected."}</p>
        )}
      </section>
      <Switches state={state} usable={usable} taps={taps} />
    </div>
  );
}

function Joystick({ source, scene, aim: known, connection, fail }: {
  source: string;
  scene: string;
  aim: Aim;
  connection: Connection;
  fail: Taps["fail"];
}) {
  const [local, setLocal] = useState<Aim | null>(null);
  const [tilt, setTilt] = useState<{ x: number; y: number } | null>(null);
  const aim = local ?? known;
  const live = useRef({ aim, tilt });
  live.current.aim = aim;
  const holder = useRef<number | undefined>(undefined);
  const pointer = useRef<number | null>(null);
  const failRef = useRef(fail);
  failRef.current = fail;

  const [sender] = useState(() => new AimSender(
    (next) => connection.act("zoom.aim", { source, scene, ...next }),
    (error) => {
      stop();
      setLocal(null);
      failRef.current("zoom", error);
    },
  ));
  function settle() {
    window.clearTimeout(holder.current);
    holder.current = window.setTimeout(() => setLocal(null), HOLD_MS);
  }
  sender.onIdle = () => {
    if (!live.current.tilt) settle();
  };

  function move(next: Aim) {
    window.clearTimeout(holder.current);
    live.current.aim = next;
    setLocal(next);
    sender.push(next);
  }

  function lean(next: { x: number; y: number } | null) {
    live.current.tilt = next;
    setTilt(next);
  }

  function stop() {
    pointer.current = null;
    lean(null);
    if (!sender.busy) settle();
  }

  // While the stick is tilted, the picture keeps moving.
  const tilted = tilt !== null;
  useEffect(() => {
    if (!tilted) return;
    let frame = 0;
    let before = performance.now();
    const turn = (now: number) => {
      const { aim, tilt } = live.current;
      const next = tilt ? pan(aim, tilt.x, tilt.y, Math.min(0.1, (now - before) / 1000)) : aim;
      before = now;
      if (next.x !== aim.x || next.y !== aim.y) move(next);
      frame = requestAnimationFrame(turn);
    };
    frame = requestAnimationFrame(turn);
    return () => cancelAnimationFrame(frame);
  }, [tilted]);

  useEffect(() => () => {
    window.clearTimeout(holder.current);
    sender.clear();
  }, [sender]);

  function follow(event: PointerEvent<HTMLDivElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    const reach = Math.min(box.width, box.height) / 2;
    const x = (event.clientX - box.left - box.width / 2) / reach;
    const y = (event.clientY - box.top - box.height / 2) / reach;
    const far = Math.max(1, Math.hypot(x, y));
    lean({ x: x / far, y: y / far });
  }
  const end = (event: PointerEvent) => {
    if (event.pointerId === pointer.current) stop();
  };
  function onKeyDown(event: KeyboardEvent) {
    const step = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[event.key];
    if (!step) return;
    event.preventDefault();
    move(pan(live.current.aim, step[0], step[1], 0.08));
  }

  const zoomed = aim.zoom > 1.005;
  const share = 1 / aim.zoom;
  return (
    <div className="steer">
      <div
        className={`stick${zoomed ? "" : " idle"}`}
        role="application"
        tabIndex={0}
        aria-label={`Move the zoom on ${source}`}
        onPointerDown={(event) => {
          if (event.button !== 0 || pointer.current !== null) return;
          pointer.current = event.pointerId;
          event.currentTarget.setPointerCapture(event.pointerId);
          follow(event);
        }}
        onPointerMove={(event) => event.pointerId === pointer.current && follow(event)}
        onPointerUp={end}
        onPointerCancel={end}
        onLostPointerCapture={end}
        onKeyDown={onKeyDown}
      >
        <span className="arrow up" /><span className="arrow down" /><span className="arrow left" /><span className="arrow right" />
        <span className="knob" style={{ "--x": tilt?.x ?? 0, "--y": tilt?.y ?? 0 } as CSSProperties} />
      </div>
      <ZoomSlider zoom={aim.zoom} onZoom={(zoom) => move(zoomTo(live.current.aim, zoom))} />
      <div className="aim">
        {/* The whole picture, and the part of it viewers see. */}
        <div className="map" aria-hidden="true">
          <span style={{ width: `${share * 100}%`, height: `${share * 100}%`, left: `${aim.x * (1 - share) * 100}%`, top: `${aim.y * (1 - share) * 100}%` }} />
        </div>
        <strong>{aim.zoom.toFixed(1)}×</strong>
        <div className="presets">
          {PRESETS.map((zoom) => (
            <button key={zoom} className={`chip${Math.abs(aim.zoom - zoom) < 0.01 ? " chosen" : ""}`} onClick={() => move(zoomTo(live.current.aim, zoom))}>
              {zoom === 1 ? "Reset" : `${zoom}×`}
            </button>
          ))}
        </div>
        <p>{zoomed ? "Push the stick to look around." : "Zoom in first, then steer with the stick."}</p>
      </div>
    </div>
  );
}

function ZoomSlider({ zoom, onZoom }: { zoom: number; onZoom: (zoom: number) => void }) {
  const drag = useRef<{ pointer: number; y: number; level: number } | null>(null);
  const level = zoomToLevel(zoom);
  const end = (event: PointerEvent) => {
    if (drag.current?.pointer === event.pointerId) drag.current = null;
  };
  return (
    <div
      className="fader zoom"
      style={{ "--level": level } as CSSProperties}
      role="slider"
      tabIndex={0}
      aria-label="Zoom"
      aria-orientation="vertical"
      aria-valuemin={1}
      aria-valuemax={MAX_ZOOM}
      aria-valuenow={Math.round(zoom * 10) / 10}
      onPointerDown={(event) => {
        if (event.button !== 0 || drag.current) return;
        event.currentTarget.setPointerCapture(event.pointerId);
        drag.current = { pointer: event.pointerId, y: event.clientY, level };
      }}
      onPointerMove={(event) => {
        const current = drag.current;
        if (current?.pointer !== event.pointerId) return;
        // Relative to where the drag began, so touching the slider never makes the picture jump.
        onZoom(levelToZoom(current.level + (current.y - event.clientY) / Math.max(160, event.currentTarget.clientHeight)));
      }}
      onPointerUp={end}
      onPointerCancel={end}
      onLostPointerCapture={end}
      onKeyDown={(event) => {
        const step = event.key === "ArrowUp" ? 0.05 : event.key === "ArrowDown" ? -0.05 : 0;
        if (!step) return;
        event.preventDefault();
        onZoom(levelToZoom(level + step));
      }}
    >
      <div className="track"><div className="fill" /><div className="handle" /></div>
    </div>
  );
}

function Switches({ state, usable, taps: { tap, mark } }: { state: DeckState; usable: boolean; taps: Taps }) {
  const { items, filters } = state.view;
  return (
    <section className="switches" aria-label="Sources and filters">
      <h2>Show or hide</h2>
      {items.length === 0 && <p>Nothing to switch in this scene.</p>}
      {items.map(({ name, visible }) => (
        <Switch key={name} on={visible} className={mark(`see:${name}`)} disabled={!usable || state.obs.studio === true} label={name}
          onFlip={() => tap(`see:${name}`, "source.visible", { source: name, on: !visible, scene: state.obs.scene })} />
      ))}
      <h2>Filters</h2>
      {filters.length === 0 && <p>No filters. Add them in OBS: right-click a source, then Filters.</p>}
      {filters.map(({ source, name, on }) => (
        <Switch key={`${source}:${name}`} on={on} className={mark(`filter:${source}:${name}`)} disabled={!usable} label={`${source}: ${name}`}
          onFlip={() => tap(`filter:${source}:${name}`, "filter.set", { source, filter: name, on: !on })} />
      ))}
    </section>
  );
}

export function Switch({ on, className = "", disabled, label, onFlip }: {
  on: boolean;
  className?: string;
  disabled: boolean;
  label: string;
  onFlip: () => void;
}) {
  return (
    <button className={`chip switch${on ? " on" : ""}${className}`} role="switch" aria-checked={on} disabled={disabled} onClick={onFlip}>
      <span className="track" aria-hidden="true" />
      <span className="text">{label}</span>
    </button>
  );
}
