import { useEffect, useRef, useState, type CSSProperties } from "react";
import type { Connection, Snapshot } from "./connection.ts";
import { explain } from "./errors.ts";
import { Mixer } from "./Mixer.tsx";
import { Bits } from "./Bits.tsx";
import { Camera } from "./Camera.tsx";
import { clockText } from "./hold.ts";
import { Keys } from "./Keys.tsx";
import { ShowBar } from "./ShowBar.tsx";
import { SoundControls, Sounds } from "./Sounds.tsx";
import type { DeckState } from "./state.ts";
import { Tools } from "./Tools.tsx";
import { Transitions } from "./Transitions.tsx";

const FAILURE_SHOWN_MS = 3000;
const PAGE_KEY = "deck-page";
const PAGES = ["Scenes", "Volume", "Sounds", "Keys", "Camera", "Bits", "Tools"] as const;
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

function columnsFor(count: number): number {
  const wide = window.innerWidth > window.innerHeight;
  if (window.innerWidth < 500) return 2;
  if (wide && count === 3) return 3;
  return Math.min(wide ? 5 : 3, Math.max(2, Math.ceil(Math.sqrt(count))));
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
  const [page, setPage] = useState<Page>(() => PAGES.find((name) => name === sessionStorage.getItem(PAGE_KEY)) ?? "Scenes");
  // The deck reloads itself after an update, and should come back where it was.
  useEffect(() => sessionStorage.setItem(PAGE_KEY, page), [page]);
  useWindowSize();
  const { online, synced, latencyMs } = snapshot;
  const state = synced?.state;
  const obs = state?.obs;
  const usable = online && obs?.status === "connected";
  const studio = usable && obs.studio === true;

  return (
    <div className="deck">
      <header className="status">
        <h1>{usable ? `On screen: ${obs.scene}` : "Streamer Deck"}</h1>
        {usable && obs.stream && obs.stream.state !== "off" && (
          <span className={`link${obs.stream.dropping ? " bad" : ""}`}>
            {obs.stream.dropping ? "Dropping frames: " : "Dropped frames: "}{obs.stream.dropped}
          </span>
        )}
        {online && state?.pc.timer && (
          <span className={`link${state.pc.timer.state === "done" ? " bad" : ""}`}>{state.pc.timer.state === "done" ? "Time's up" : clockText(state.pc.timer.ms)}</span>
        )}
        {state?.deck.fake && <span className="link">Fake OBS</span>}
        <span className={`link${usable ? "" : " bad"}`}>{usable ? "OBS connected" : "OBS not connected"}</span>
        <span className={`link${online ? "" : " bad"}`}>
          {online ? `PC connected${latencyMs ? `, ${latencyMs} ms` : ""}` : "PC not connected"}
        </span>
      </header>

      {failure && <p className="notice" role="alert">{explain(failure.error)}</p>}

      {page === "Scenes" ? (
        <section className="stage" aria-label="Scenes">
          {obs && (
            <div className={`scenes${obs.scenes.length <= 6 ? " few" : obs.scenes.length > 12 ? " many" : ""}${usable ? "" : " dim"}`} style={{ "--columns": columnsFor(obs.scenes.length) } as CSSProperties}>
              {obs.scenes.map((scene) => {
                const live = usable && scene === obs.scene;
                const next = studio && !live && scene === obs.preview;
                const key = `scene:${scene}`;
                return (
                  <button
                    key={scene}
                    className={`scene${live ? " live" : next ? " next" : ""}${mark(key)}`}
                    aria-pressed={live}
                    disabled={!usable}
                    onClick={() => tap(key, studio ? "studio.preview" : "scene.switch", { scene })}
                  >
                    <span className="name">{scene}</span>
                    <span className="note">{mark(key) === " failed" ? "Didn't switch" : live ? "▶ On screen" : next ? "Ready to take" : ""}</span>
                  </button>
                );
              })}
            </div>
          )}
          {!usable && <Trouble online={online} status={obs?.status} />}
        </section>
      ) : (
        <section className="stage" aria-label={page}>
          {state && page === "Volume" && <Mixer connection={connection} state={state} online={online} taps={{ tap, mark, fail }} />}
          {state && page === "Sounds" && <Sounds connection={connection} state={state} online={online} taps={{ tap, mark, fail }} />}
          {state && page === "Keys" && <Keys state={state} online={online} taps={{ tap, mark, fail }} />}
          {state && page === "Camera" && <Camera connection={connection} state={state} online={online} taps={{ tap, mark, fail }} />}
          {state && page === "Tools" && <Tools state={state} online={online} taps={{ tap, mark, fail }} />}
          {state && page === "Bits" && <Bits state={state} online={online} taps={{ tap, mark, fail }} />}
          {!online && <Trouble online={online} />}
        </section>
      )}

      <ShowBar state={state} online={online} taps={{ tap, mark, fail }} />

      <footer className="dock">
        <div className="choice pages" role="group" aria-label="Page">
          {PAGES.map((name) => (
            <button key={name} className={`chip tab${page === name ? " chosen" : ""}`} aria-pressed={page === name} onClick={() => setPage(name)}>
              {name}
            </button>
          ))}
        </div>
        {page === "Scenes" && studio && (
          <button className={`chip main take${mark("take")}`} disabled={obs.preview === null || obs.preview === obs.scene} onClick={() => tap("take", "studio.take", {})}>
            TAKE{obs.preview !== null && obs.preview !== obs.scene ? `: ${obs.preview}` : ""}
          </button>
        )}
        {page === "Sounds" && state && <SoundControls state={state} online={online} taps={{ tap, mark, fail }} />}
        {page === "Scenes" && state && <Transitions state={state} usable={usable} taps={{ tap, mark, fail }} />}
      </footer>
    </div>
  );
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
