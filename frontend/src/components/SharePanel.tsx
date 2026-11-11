import { useState } from "react";
import { saveTrip } from "../api";
import Icon from "./Icon";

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

  if (!tripId) return null;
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
        <label htmlFor="share-url" className="visually-hidden">
          Share link
        </label>
        <input id="share-url" readOnly value={url} onFocus={(e) => e.currentTarget.select()} />
        <button type="button" className="tool" onClick={async () => setStatus({ kind: "saved", copied: await copy(url) })}>
          <Icon name={status.copied ? "check" : "link"} size={16} />
          <span>{status.copied ? "Copied" : "Copy link"}</span>
        </button>
      </div>
    );
  }

  return (
    <div className="share">
      <button type="button" className="tool" onClick={save} disabled={status.kind === "saving"} title={status.kind === "error" ? status.message : undefined}>
        <Icon name="share" size={16} />
        <span>{status.kind === "saving" ? "Saving…" : status.kind === "error" ? "Couldn't save, try again" : "Save and share"}</span>
      </button>
    </div>
  );
}
