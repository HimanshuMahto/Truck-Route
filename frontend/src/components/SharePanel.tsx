import { useState } from "react";
import { saveTrip } from "../api";

type Status = { kind: "idle" } | { kind: "saving" } | { kind: "saved"; copied: boolean } | { kind: "error"; message: string };

export function tripUrl(tripId: string): string {
  return `${window.location.origin}/trip/${tripId}`;
}

async function copy(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

export default function SharePanel({ tripId, alreadySaved, onSaved }: { tripId: string | null; alreadySaved: boolean; onSaved: (id: string) => void }) {
  const [status, setStatus] = useState<Status>(alreadySaved ? { kind: "saved", copied: false } : { kind: "idle" });

  if (!tripId) {
    return <p className="note">Saving trips is unavailable right now.</p>;
  }
  const url = tripUrl(tripId);

  const save = async () => {
    setStatus({ kind: "saving" });
    try {
      await saveTrip(tripId);
      onSaved(tripId);
      setStatus({ kind: "saved", copied: await copy(url) });
    } catch (e) {
      setStatus({ kind: "error", message: (e as Error).message });
    }
  };

  if (status.kind === "saved") {
    return (
      <div className="share">
        <label htmlFor="share-url" className="share-label">
          {status.copied ? "Saved. Link copied:" : "Saved. Share this link:"}
        </label>
        <div className="share-row">
          <input id="share-url" readOnly value={url} onFocus={(e) => e.currentTarget.select()} />
          <button type="button" className="secondary" onClick={async () => setStatus({ kind: "saved", copied: await copy(url) })}>
            Copy
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="share">
      <button type="button" className="secondary wide" onClick={save} disabled={status.kind === "saving"}>
        {status.kind === "saving" ? "Saving…" : "Save and copy link"}
      </button>
      {status.kind === "error" && <p className="field-error">{status.message}</p>}
    </div>
  );
}
