import { useSyncExternalStore } from "react";
import type { Connection } from "./connection.ts";
import { Deck } from "./Deck.tsx";
import { Pairing } from "./Pairing.tsx";

export function App({ connection }: { connection: Connection }) {
  const snapshot = useSyncExternalStore(connection.subscribe, connection.getSnapshot);
  if (!snapshot.paired) return <Pairing connection={connection} />;
  return <Deck connection={connection} snapshot={snapshot} />;
}
