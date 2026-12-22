import { useState, type FormEvent } from "react";
import type { Connection } from "./connection.ts";
import { explain } from "./errors.ts";

export function Pairing({ connection }: { connection: Connection }) {
  const [code, setCode] = useState("");
  const [name, setName] = useState(/iPhone/.test(navigator.userAgent) ? "iPhone" : "iPad");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    const failure = await connection.pair(code.replace(/\D/g, ""), name.trim());
    setBusy(false);
    setError(failure);
    if (failure) setCode("");
  }

  return (
    <form className="pairing" onSubmit={submit}>
      <h1>Pair this device</h1>
      <p>Enter the 6-digit code shown in the deck window on your PC. You only do this once.</p>
      <label>
        Pairing code
        <input className="code" value={code} onChange={(e) => setCode(e.target.value)} inputMode="numeric" autoComplete="off" maxLength={7} />
      </label>
      <label>
        Device name
        <input value={name} onChange={(e) => setName(e.target.value)} autoComplete="off" maxLength={40} />
      </label>
      <button disabled={busy}>{busy ? "Pairing…" : "Pair"}</button>
      {error && <p className="notice" role="alert">{explain(error)}</p>}
    </form>
  );
}
