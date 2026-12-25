// The controls that never move, whatever page is open: a column at each edge of the screen, and the stream on top.

import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import { clockText, Hold } from "./hold.ts";
import type { Channel, DeckState, Output } from "./state.ts";
import type { Taps } from "./Mixer.tsx";
import { Died, Fire } from "./Bits.tsx";
import { Kill } from "./Sounds.tsx";

const SAVED_SHOWN_MS = 3000;

interface Props {
  state?: DeckState;
  online: boolean;
  taps: Taps;
}

const inObs = ({ state, online }: Props) => (online && state?.obs.status === "connected" ? state : undefined);

/** The left hand: your face and your voice in the corners, and what is kept of the show between them. */
export function LeftRail(props: Props) {
  const { state, online, taps } = props;
  const usable = inObs(props);
  return (
    <section className="rail left" aria-label="Camera, mark, replay and mic">
      <Webcam on={usable?.view.webcam ?? null} taps={taps} />
      <Mark state={usable} taps={taps} />
      <Replay replay={usable?.obs.replay ?? null} taps={taps} />
      <Mic channel={state?.channels.mic} live={isLive(usable?.obs.stream)} online={online} taps={taps} />
    </section>
  );
}

/** The right hand: the bits. */
export function RightRail({ state, online, taps }: Props) {
  return (
    <section className="rail right" aria-label="Fire, deaths and sounds off">
      {state && <Fire state={state} online={online} taps={taps} />}
      {state && <Died state={state} online={online} taps={taps} />}
      {state && <Kill state={state} online={online} taps={taps} />}
    </section>
  );
}

/** Used once per show, so away from where hands rest. */
export function Outputs(props: Props) {
  const usable = inObs(props);
  return (
    <>
      <OutputButton kind="stream" output={usable?.obs.stream ?? null} taps={props.taps} />
      <OutputButton kind="record" output={usable?.obs.record ?? null} taps={props.taps} />
    </>
  );
}

const isLive = (stream?: Output | null) => stream?.state === "on" || stream?.state === "reconnecting";

function Mic({ channel, live, online, taps }: { channel?: Channel; live: boolean; online: boolean; taps: Taps }) {
  const muted = online && channel?.status === "ready" ? channel.muted : null;
  const toggle = () => taps.tap("mute:mic", "volume.mute", { channel: "mic", muted: !muted });
  return (
    <button
      className={`show mic${muted ? " muted" : ""}${taps.mark("mute:mic")}`}
      aria-pressed={muted === true}
      aria-label={muted === null ? "Mic, state unknown" : muted ? "Mic is muted" : "Mic is on"}
      disabled={muted === null}
      // Reacts to the touch itself, like the mixer's mute buttons.
      onPointerDown={(event) => event.button === 0 && toggle()}
      onClick={(event) => event.detail === 0 && toggle()} // keyboard only
    >
      <MicIcon struck={muted !== false} />
      <Label title={muted === null ? "MIC ?" : muted ? "MIC MUTED" : "MIC ON"} note={muted === null ? "Not available" : !muted ? "Tap to mute" : live ? "Viewers can't hear you" : "Tap to unmute"} />
    </button>
  );
}

/** For emergencies: off at the first touch, but back on air only after a hold, so a stray tap can't do that. */
function Webcam({ on, taps }: { on: boolean | null; taps: Taps }) {
  const set = (wanted: boolean) => taps.tap("webcam", "webcam.set", { on: wanted });
  if (on === false) {
    return (
      <HoldButton key="back" className={`show webcam muted${taps.mark("webcam")}`} onHeld={() => set(true)}>
        <CameraIcon />
        <Label title="CAM OFF" note="Hold to bring back" />
      </HoldButton>
    );
  }
  return (
    <button
      key="cut"
      className={`show webcam${taps.mark("webcam")}`}
      aria-label={on ? "Camera is on. Cut it" : "Camera, state unknown"}
      disabled={on === null}
      onPointerDown={(event) => event.button === 0 && set(false)}
      onClick={(event) => event.detail === 0 && set(false)} // keyboard only
    >
      <CameraIcon />
      <Label title={on ? "CAM ON" : "CAM ?"} note={on ? "Tap to cut" : "Not available"} />
    </button>
  );
}

/** Notes the time of a funny moment, to find it back while editing. */
function Mark({ state, taps }: { state?: DeckState; taps: Taps }) {
  const running = [state?.obs.record, state?.obs.stream].some((output) => output && ["on", "paused", "reconnecting"].includes(output.state));
  const marks = (running && state?.pc.marks) || null;
  return (
    <button className={`show mark${taps.mark("chapter")}`} disabled={!running} onClick={() => taps.tap("chapter", "record.chapter", {})}>
      <FlagIcon />
      <Label title="MARK" note={marks ? `Noted. ${marks.count} at ${clockText(marks.ms)}` : running ? "For the record" : "Record first"} />
    </button>
  );
}

function Replay({ replay, taps }: { replay: DeckState["obs"]["replay"]; taps: Taps }) {
  const saves = replay?.saves ?? null;
  const before = useRef(saves);
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    const isNew = saves !== null && before.current !== null && saves > before.current;
    before.current = saves;
    if (saves === null) setSaved(false);
    if (!isNew) return;
    setSaved(true);
    const timer = window.setTimeout(() => setSaved(false), SAVED_SHOWN_MS);
    return () => window.clearTimeout(timer);
  }, [saves]);

  if (replay?.state === "on") {
    return (
      <button className={`show replay${taps.mark("replay")}`} onClick={() => taps.tap("replay", "replay.save", {})}>
        <ReplayIcon />
        <Label title="REPLAY" note={saved ? "✓ Saved" : "Tap to save"} />
      </button>
    );
  }
  const off = replay?.state === "off";
  return (
    <button className={`show replay${taps.mark("replay")}`} disabled={!off} onClick={() => taps.tap("replay", "replay.start", {})}>
      <ReplayIcon />
      <Label title="REPLAY" note={off ? "Off. Tap to start" : replay ? "Turned off in OBS" : "Not available"} />
    </button>
  );
}

const WORDS = {
  stream: { off: "GO LIVE", on: "LIVE", problem: { not_started: "Didn't start. Check OBS", ended: "Stream ended by itself" } },
  record: { off: "RECORD", on: "REC", problem: { not_started: "Didn't start. Check OBS", ended: "Stopped, not from here" } },
};

function OutputButton({ kind, output, taps }: { kind: "stream" | "record"; output: Output | null; taps: Taps }) {
  const ms = useRunningTime(output);
  const words = WORDS[kind];
  const className = `show ${kind}${taps.mark(kind)}`;
  const set = (on: boolean) => taps.tap(kind, `${kind}.set`, { on });

  if (output === null) {
    return <button className={className} disabled><OutputIcon kind={kind} /><Label title={kind === "stream" ? "STREAM ?" : "REC ?"} note="Not available" /></button>;
  }
  if (output.state === "starting" || output.state === "stopping") {
    return <button className={`${className} busy`} disabled><OutputIcon kind={kind} /><Label title={output.state === "starting" ? "Starting…" : "Stopping…"} note={kind === "stream" ? "Stream" : "Recording"} /></button>;
  }
  if (output.state === "off") {
    const problem = output.problem && words.problem[output.problem];
    const style = `${className}${problem ? " problem" : ""}`;
    // Starting a recording is harmless, so only the stream needs a hold.
    return kind === "record" ? (
      <TapButton key="start" className={style} onTap={() => set(true)}>
        <OutputIcon kind={kind} />
        <Label title={words.off} note={problem || "Tap to start"} />
      </TapButton>
    ) : (
      <HoldButton key="start" className={style} onHeld={() => set(true)}>
        <OutputIcon kind={kind} />
        <Label title={words.off} note={problem || "Hold to open the market"} />
      </HoldButton>
    );
  }
  const title = output.state === "reconnecting" ? "Reconnecting" : output.state === "paused" ? "Paused" : words.on;
  return (
    // The key makes this a new button, so a press that began as "start" can never become "stop".
    <HoldButton key="stop" className={`${className} ${output.state === "on" ? "running" : "problem"}`} onHeld={() => set(false)}>
      <OutputIcon kind={kind} />
      <Label title={<><span className="state">{title}</span> <span className="time">{clockText(ms)}</span></>} note={kind === "stream" ? "Hold to close the market" : "Hold to stop"} />
    </HoldButton>
  );
}

/**
 * Counts only presses that began on it. It appears under the finger that just held "stop",
 * and lifting that finger must not start a new recording.
 */
function TapButton({ className, onTap, children }: { className: string; onTap: () => void; children: ReactNode }) {
  const pressed = useRef(false);
  return (
    <button
      className={className}
      onPointerDown={() => (pressed.current = true)}
      onClick={(event) => {
        if (pressed.current || event.detail === 0) onTap(); // detail 0: keyboard
        pressed.current = false;
      }}
    >
      {children}
    </button>
  );
}

export function HoldButton({ className, onHeld, children }: { className: string; onHeld: () => void; children: ReactNode }) {
  const [holding, setHolding] = useState(false);
  const heldRef = useRef(onHeld);
  heldRef.current = onHeld;
  const [hold] = useState(() => new Hold(setHolding, () => heldRef.current()));
  const pointer = useRef<number | null>(null);
  useEffect(() => () => hold.release(), [hold]);

  function end(event: PointerEvent) {
    if (event.pointerId !== pointer.current) return;
    pointer.current = null;
    hold.release();
  }
  const isPress = (event: KeyboardEvent) => event.key === " " || event.key === "Enter";

  return (
    <button
      className={`${className} hold${holding ? " holding" : ""}`}
      onPointerDown={(event) => {
        if (event.button !== 0 || pointer.current !== null) return;
        pointer.current = event.pointerId;
        event.currentTarget.setPointerCapture(event.pointerId);
        hold.press();
      }}
      onPointerMove={(event) => {
        // Sliding off the button cancels.
        const box = event.currentTarget.getBoundingClientRect();
        const inside = event.clientX >= box.left && event.clientX <= box.right && event.clientY >= box.top && event.clientY <= box.bottom;
        if (!inside) end(event);
      }}
      onPointerUp={end}
      onPointerCancel={end}
      onLostPointerCapture={end}
      onContextMenu={(event) => event.preventDefault()}
      onKeyDown={(event) => {
        if (!isPress(event)) return;
        event.preventDefault();
        if (!event.repeat) hold.press();
      }}
      onKeyUp={(event) => isPress(event) && hold.release()}
      onBlur={() => hold.release()}
    >
      {children}
    </button>
  );
}

/** Counts on between the PC's updates, which arrive about once a second. */
function useRunningTime(output: Output | null): number {
  const [now, setNow] = useState(() => performance.now());
  const received = useRef({ output, at: now });
  if (received.current.output !== output) received.current = { output, at: performance.now() };
  const running = output?.state === "on" || output?.state === "reconnecting";
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => setNow(performance.now()), 250);
    return () => window.clearInterval(timer);
  }, [running]);
  if (!output) return 0;
  return output.ms + (running ? Math.max(0, now - received.current.at) : 0);
}

function Label({ title, note }: { title: ReactNode; note: string }) {
  return (
    <span className="label">
      <span className="title">{title}</span>
      <span className="note">{note}</span>
    </span>
  );
}

/** A circle to record and broadcast waves for the stream, so the two never look alike. */
function OutputIcon({ kind }: { kind: "stream" | "record" }) {
  return (
    <svg className="extra" viewBox="0 0 24 24" width="28" height="28" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
      {kind === "record" ? (
        <><circle cx="12" cy="12" r="9" /><circle className="dot" cx="12" cy="12" r="5" fill="currentColor" stroke="none" /></>
      ) : (
        <><circle cx="12" cy="12" r="3" fill="currentColor" stroke="none" /><path d="M7.8 7.8a6 6 0 0 0 0 8.4M16.2 7.8a6 6 0 0 1 0 8.4M4.9 4.9a10 10 0 0 0 0 14.2M19.1 4.9a10 10 0 0 1 0 14.2" /></>
      )}
    </svg>
  );
}

function FlagIcon() {
  return (
    <svg className="extra" viewBox="0 0 24 24" width="56" height="56" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M5 21V4" /><path d="M5 4h13l-3 4.5 3 4.5H5z" fill="currentColor" />
    </svg>
  );
}

function CameraIcon() {
  return (
    <svg className="extra" viewBox="0 0 24 24" width="72" height="72" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <rect x="2" y="6" width="13" height="12" rx="2" fill="currentColor" /><path d="M17 11l5-3.5v9L17 13z" fill="currentColor" />
    </svg>
  );
}

function ReplayIcon() {
  return (
    <svg className="extra" viewBox="0 0 24 24" width="56" height="56" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M4 4v5h5M4.6 9A8.5 8.5 0 1 1 3.5 13" />
      <path d="M10 9.5v6l5-3z" fill="currentColor" />
    </svg>
  );
}

function MicIcon({ struck }: { struck: boolean }) {
  return (
    <svg viewBox="0 0 24 24" width="88" height="88" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <rect x="9" y="2" width="6" height="12" rx="3" fill="currentColor" />
      <path d="M5 11a7 7 0 0 0 14 0M12 18v4M8 22h8" />
      {struck && <path d="M3 3l18 18" strokeWidth="3" />}
    </svg>
  );
}
