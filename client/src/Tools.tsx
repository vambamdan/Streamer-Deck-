// Everything else the deck can do: OBS extras, media keys, shortcuts, a timer and the PC's health.

import { useState, type ReactNode } from "react";
import { Switch } from "./Camera.tsx";
import { clockText } from "./hold.ts";
import type { Taps } from "./Mixer.tsx";
import type { DeckState } from "./state.ts";

const MINUTES = [1, 5, 10, 15, 30, 60];
const MEDIA = [["previous", "⏮\uFE0E", "Previous"], ["play", "⏯\uFE0E", "Play or pause"], ["next", "⏭\uFE0E", "Next"]] as const;

export function Tools({ state, online, taps }: { state: DeckState; online: boolean; taps: Taps }) {
  const usable = online && state.obs.status === "connected";
  const { tap, mark } = taps;
  const { studio, camera, record } = state.obs;
  const recording = usable && (record?.state === "on" || record?.state === "paused");
  const paused = record?.state === "paused";
  const [shot, setShot] = useState(false);
  const button = (key: string, label: string, action: string, args: Record<string, unknown> = {}, enabled = usable) => (
    <button className={`chip${mark(key)}`} disabled={!enabled} onClick={() => tap(key, action, args)}>{label}</button>
  );

  return (
    <div className={`tools-page${online ? "" : " dim"}`}>
      <Card title="OBS">
        <Switch on={studio === true} className={mark("studio")} disabled={!usable || studio === null} label="Studio mode"
          onFlip={() => tap("studio", "studio.set", { on: !studio })} />
        <p>Prepare a scene first, then put it on screen with Take.</p>
        <Switch on={camera === true} className={mark("camera")} disabled={!usable || camera === null} label="Virtual camera"
          onFlip={() => tap("camera", "camera.set", { on: !camera })} />
        <p>{usable && camera === null ? "OBS has no virtual camera installed." : "Use your OBS picture as a webcam in Discord."}</p>
      </Card>
      <Card title="Recording">
        <button className={`chip${mark("shot")}`} disabled={!usable} onClick={() => { tap("shot", "screen.shot", {}); setShot(true); }}>Screenshot</button>
        {button("pause", paused ? "Resume recording" : "Pause recording", "record.pause", { on: !paused }, recording)}
        {button("chapter", "Mark this moment", "record.chapter", {}, recording && !paused)}
        <p>{shot ? "Screenshots are in the screenshots folder on the PC." : recording ? "Marks become chapters in the video file." : "Pause and marks work while recording."}</p>
      </Card>
      <Card title="Music and videos">
        <div className="row">
          {MEDIA.map(([key, icon, label]) => (
            <button key={key} className={`chip media${mark(`media:${key}`)}`} aria-label={label} disabled={!online} onClick={() => tap(`media:${key}`, "media.press", { key })}>{icon}</button>
          ))}
        </div>
        <p>Controls what Windows is playing, such as Spotify or YouTube.</p>
      </Card>
      <TimerCard state={state} online={online} taps={taps} />
      <Card title="Shortcuts">
        {state.keys.shortcuts.length === 0 && <p>None yet. Add programs, websites, key combinations or texts under "shortcuts" in config.yaml on the PC.</p>}
        <div className="row">
          {state.keys.shortcuts.map(({ id, name }) => (
            <button key={id} className={`chip${mark(`shortcut:${id}`)}`} disabled={!online} onClick={() => tap(`shortcut:${id}`, "shortcut.run", { id })}>{name}</button>
          ))}
        </div>
      </Card>
      <Health state={state} online={online} />
    </div>
  );
}

function Card({ title, children }: { title: string; children: ReactNode }) {
  return <section className="card" aria-label={title}><h2>{title}</h2>{children}</section>;
}

function TimerCard({ state, online, taps: { tap, mark } }: { state: DeckState; online: boolean; taps: Taps }) {
  const timer = state.pc.timer;
  if (!timer) {
    return (
      <Card title="Timer">
        <div className="row">
          {MINUTES.map((minutes) => (
            <button key={minutes} className={`chip${mark(`timer:${minutes}`)}`} disabled={!online} onClick={() => tap(`timer:${minutes}`, "timer.start", { seconds: minutes * 60 })}>{minutes} min</button>
          ))}
          <button className={`chip${mark("timer:0")}`} disabled={!online} onClick={() => tap("timer:0", "timer.start", { seconds: 0 })}>Stopwatch</button>
        </div>
      </Card>
    );
  }
  return (
    <Card title={timer.kind === "down" ? "Timer" : "Stopwatch"}>
      <strong className={`clock${timer.state === "done" ? " done" : ""}`}>{timer.state === "done" ? "Time's up" : clockText(timer.ms)}</strong>
      <div className="row">
        {timer.state !== "done" && (
          <button className={`chip${mark("timer:pause")}`} disabled={!online} onClick={() => tap("timer:pause", "timer.pause", { on: timer.state === "running" })}>
            {timer.state === "paused" ? "Continue" : "Pause"}
          </button>
        )}
        <button className={`chip${mark("timer:stop")}`} disabled={!online} onClick={() => tap("timer:stop", "timer.stop", {})}>Clear</button>
      </div>
    </Card>
  );
}

function Health({ state, online }: { state: DeckState; online: boolean }) {
  const stats = online ? state.pc.stats : null;
  const rows: [string, string, boolean][] = stats
    ? [
        ["Processor", `${stats.cpu}%`, stats.cpu >= 90],
        ["Memory", `${stats.ram}%`, stats.ram >= 90],
        ...(stats.fps === null ? [] : [["OBS frames per second", String(stats.fps), false] as [string, string, boolean]]),
        ...(stats.disk_gb === null ? [] : [["Room for recordings", `${stats.disk_gb} GB`, stats.disk_gb < 20] as [string, string, boolean]]),
      ]
    : [];
  return (
    <Card title="PC health">
      {rows.length === 0 && <p>Not known right now.</p>}
      <dl>
        {rows.map(([label, value, bad]) => (
          <div key={label} className={bad ? "bad" : ""}><dt>{label}</dt><dd>{bad ? "⚠ " : ""}{value}</dd></div>
        ))}
      </dl>
    </Card>
  );
}
