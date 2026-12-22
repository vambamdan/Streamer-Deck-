import { useState, useSyncExternalStore } from "react";
import type { Connection } from "./connection.ts";

export function App({ connection }: { connection: Connection }) {
  const { online, latencyMs } = useSyncExternalStore(connection.subscribe, connection.getSnapshot);
  const [taps, setTaps] = useState(0);
  return (
    <main className="test-page">
      <h1>Streamer Deck</h1>
      <p>{online ? `Connected to the PC${latencyMs ? `, ${latencyMs} ms round trip` : ""}` : "Looking for the PC…"}</p>
      <button onClick={() => setTaps(taps + 1)}>Test tap: {taps}</button>
    </main>
  );
}
