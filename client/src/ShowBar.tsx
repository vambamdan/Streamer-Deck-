// The controls that stay on every page: mic, replay, recording and stream.

import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import { clockText, Hold } from "./hold.ts";
import type { Channel, DeckState, Output } from "./state.ts";
import type { Taps } from "./Mixer.tsx";

const SAVED_SHOWN_MS = 3000;

export function ShowBar({ state, online, taps }: { state?: DeckState; online: boolean; taps: Taps }) {
  const usable = online && state?.obs.status === "connected";
  return (
    <section className="showbar" aria-label="Show controls">
      <Mic channel={state?.channels.mic} online={online} taps={taps} />
      <Replay replay={(usable && state?.obs.replay) || null} taps={taps} />
      <OutputButton kind="record" output={(usable && state?.obs.record) || null} taps={taps} />
      <OutputButton kind="stream" output={(usable && state?.obs.stream) || null} taps={taps} />
    </section>
  );
}

function Mic({ channel, online, taps }: { channel?: Channel; online: boolean; taps: Taps }) {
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
      <Label title={muted === null ? "Mic" : muted ? "MIC MUTED" : "Mic on"} note={muted === null ? "Not available" : "Tap to change"} />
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
      <button className={`show${taps.mark("replay")}`} onClick={() => taps.tap("replay", "replay.save", {})}>
        <Label title="Save replay" note={saved ? "✓ Saved" : "Ready"} />
      </button>
    );
  }
  const off = replay?.state === "off";
  return (
    <button className={`show${taps.mark("replay")}`} disabled={!off} onClick={() => taps.tap("replay", "replay.start", {})}>
      <Label title={off ? "Start replay" : "Replay"} note={off ? "Replay is off" : replay ? "Turned off in OBS" : "Not available"} />
    </button>
  );
}

const WORDS = {
  stream: { off: "Go live", on: "LIVE", problem: { not_started: "Didn't start. Check OBS", ended: "Stream stopped by itself" } },
  record: { off: "Record", on: "Recording", problem: { not_started: "Didn't start. Check OBS", ended: "Stopped, not from here" } },
};

function OutputButton({ kind, output, taps }: { kind: "stream" | "record"; output: Output | null; taps: Taps }) {
  const ms = useRunningTime(output);
  const words = WORDS[kind];
  const className = `show output${taps.mark(kind)}`;
  const set = (on: boolean) => taps.tap(kind, `${kind}.set`, { on });

  if (output === null) {
    return <button className={className} disabled><Label title={kind === "stream" ? "Stream" : "Record"} note="Not available" /></button>;
  }
  if (output.state === "starting" || output.state === "stopping") {
    return <button className={`${className} busy`} disabled><Label title={output.state === "starting" ? "Starting…" : "Stopping…"} note={kind === "stream" ? "Stream" : "Recording"} /></button>;
  }
  if (output.state === "off") {
    const problem = output.problem && words.problem[output.problem];
    const style = `${className}${problem ? " problem" : ""}`;
    // Starting a recording is harmless, so only the stream needs a hold.
    return kind === "record" ? (
      <TapButton key="start" className={style} onTap={() => set(true)}>
        <Label title={words.off} note={problem || "Tap to start"} />
      </TapButton>
    ) : (
      <HoldButton key="start" className={style} onHeld={() => set(true)}>
        <Label title={words.off} note={problem || "Hold to start"} />
      </HoldButton>
    );
  }
  const title = output.state === "reconnecting" ? "Reconnecting" : output.state === "paused" ? "Paused" : words.on;
  return (
    // The key makes this a new button, so a press that began as "start" can never become "stop".
    <HoldButton key="stop" className={`${className} ${output.state === "on" ? "running" : "problem"}`} onHeld={() => set(false)}>
      <Label title={<><span className="state">{title}</span> <span className="time">{clockText(ms)}</span></>} note={kind === "stream" ? "Hold to end" : "Hold to stop"} />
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

function HoldButton({ className, onHeld, children }: { className: string; onHeld: () => void; children: ReactNode }) {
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

function MicIcon({ struck }: { struck: boolean }) {
  return (
    <svg viewBox="0 0 24 24" width="34" height="34" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <rect x="9" y="2" width="6" height="12" rx="3" fill="currentColor" />
      <path d="M5 11a7 7 0 0 0 14 0M12 18v4M8 22h8" />
      {struck && <path d="M3 3l18 18" strokeWidth="3" />}
    </svg>
  );
}
