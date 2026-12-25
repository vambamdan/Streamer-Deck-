import { useEffect, useRef, useState } from "react";
import type { Connection, Snapshot } from "./connection.ts";
import { Camera } from "./Camera.tsx";
import { explain } from "./errors.ts";
import { clockText } from "./hold.ts";
import { Mixer } from "./Mixer.tsx";
import { More } from "./More.tsx";
import { fill, SCENE_PLACES } from "./places.ts";
import { Show } from "./Show.tsx";
import { LeftRail, Outputs, RightRail } from "./ShowBar.tsx";
import { SoundControls, Sounds } from "./Sounds.tsx";
import type { DeckState } from "./state.ts";

const FAILURE_SHOWN_MS = 3000;
const PAGE_KEY = "deck-page";
const PAGES = ["Show", "Sounds", "Camera", "Volume", "More"] as const;
type Page = (typeof PAGES)[number];

interface Failure {
  key: string;
  error: string;
}

/** Sends taps and tracks which button is waiting and which one just failed. */
function useTaps(connection: Connection) {
  const [pending, setPending] = useState<string | null>(null);
  const [failure, setFailure] = useState<Failure | null>(null);
  const latest = useRef(0);

  useEffect(() => {
    if (!failure) return;
    const timer = window.setTimeout(() => setFailure(null), FAILURE_SHOWN_MS);
    return () => window.clearTimeout(timer);
  }, [failure]);

  async function tap(key: string, action: string, args: Record<string, unknown>) {
    const id = ++latest.current;
    setPending(key);
    setFailure(null);
    const error = await connection.act(action, args);
    if (error) setFailure({ key, error });
    if (id === latest.current) setPending(null);
  }

  const mark = (key: string) => (pending === key ? " pending" : failure?.key === key ? " failed" : "");
  const fail = (key: string, error: string) => setFailure({ key, error });
  return { tap, mark, fail, failure };
}

function useWindowSize() {
  const [, refresh] = useState(0);
  useEffect(() => {
    const onResize = () => refresh((n) => n + 1);
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);
}

export function Deck({ connection, snapshot }: { connection: Connection; snapshot: Snapshot }) {
  const { tap, mark, fail, failure } = useTaps(connection);
  const [page, setPage] = useState<Page>(() => PAGES.find((name) => name === sessionStorage.getItem(PAGE_KEY)) ?? "Show");
  // The deck reloads itself after an update, and should come back where it was.
  useEffect(() => sessionStorage.setItem(PAGE_KEY, page), [page]);
  useWindowSize();
  const { online, synced } = snapshot;
  const state = synced?.state;
  const usable = online && state?.obs.status === "connected";
  const taps = { tap, mark, fail };
  const mic = state?.channels.mic;
  const muted = online && mic?.status === "ready" && mic.muted === true;

  return (
    <div className="deck">
      <LeftRail state={state} online={online} taps={taps} />
      <header className="top">
        <Outputs state={state} online={online} taps={taps} />
        <Status snapshot={snapshot} />
      </header>

      <main className="stage" aria-label={page}>
        {state && page === "Show" && <Show state={state} online={online} usable={usable} taps={taps} />}
        {state && page === "Sounds" && <Sounds state={state} online={online} taps={taps} />}
        {state && page === "Camera" && <Camera connection={connection} state={state} online={online} taps={taps} />}
        {state && page === "Volume" && (
          <div className="volume">
            <Mixer connection={connection} state={state} online={online} taps={taps} />
            <SoundControls state={state} online={online} taps={taps} />
          </div>
        )}
        {state && page === "More" && <More state={state} online={online} usable={usable} taps={taps} />}
        {(!online || (page === "Show" && !usable)) && <Trouble online={online} status={state?.obs.status} />}
      </main>

      <nav className="tabs" aria-label="Page">
        {PAGES.map((name) => (
          <button key={name} className={`tab${page === name ? " chosen" : ""}`} aria-pressed={page === name} onClick={() => setPage(name)}>
            {name}
          </button>
        ))}
        {failure && <p className="notice" role="alert">{explain(failure.error)}</p>}
      </nav>
      <RightRail state={state} online={online} taps={taps} />
      {/* A frame around the whole screen always means one thing: nobody hears you. */}
      {muted && <div className="muteframe" aria-hidden="true" />}
    </div>
  );
}

/** One place that only speaks up when something is wrong or running. */
function Status({ snapshot: { online, synced } }: { snapshot: Snapshot }) {
  const state = synced?.state;
  const [text, bad] = statusOf(online, state);
  return <p className={`status${bad ? " bad" : ""}`} role="status">{text}</p>;
}

function statusOf(online: boolean, state?: DeckState): [string, boolean] {
  if (!online || !state) return ["PC not connected", true];
  const { obs, pc, ear, deck, show } = state;
  if (obs.status !== "connected") return ["OBS not connected", true];
  if (obs.stream?.dropping) return [`Dropping frames: ${obs.stream.dropped}`, true];
  if (pc.timer?.state === "done") return ["Time's up", true];
  if (ear.problem) return ["Voice is silent", true];
  if (pc.timer) return [clockText(pc.timer.ms), false];
  if (obs.scene && !fill(show.scenes, obs.scenes, SCENE_PLACES).includes(obs.scene)) return [`On: ${obs.scene}`, false];
  return [deck.fake ? "Pretend OBS" : "All in order", false];
}

function Trouble({ online, status }: { online: boolean; status?: DeckState["obs"]["status"] }) {
  const [title, help] = !online
    ? ["Can't reach the PC", "Check that the deck window is open on the PC and this device is on your home Wi-Fi."]
    : status === "auth_failed"
      ? ["OBS rejected the password", "Copy the password from OBS into the .env file on the PC, then restart the deck."]
      : ["OBS isn't connected", "Open OBS on the PC. The deck connects by itself."];
  return (
    <div className="trouble" role="status">
      <h2>{title}</h2>
      <p>{help}</p>
    </div>
  );
}
