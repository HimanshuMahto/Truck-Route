import { useEffect, useRef, useState } from "react";
import { ApiError, parseTrip, type ConvoTurn } from "../api";
import { BROWSER_TZ, fmtTime } from "../format";
import type { ParsedTrip, Place, PlanRequest } from "../types";
import Icon from "./Icon";

export type TripBasics = Pick<PlanRequest, "origin" | "destination" | "departure" | "load_lb"> & { interval_mi?: 10 | 25 | 50 };

interface Props {
  view: "starter" | "chat";
  onOpenChat: () => void;
  onEditForm: () => void;
  onFill: (values: Partial<PlanRequest>) => void;
  onReady: (values: TripBasics) => void;
  planning: boolean;
}

type Which = "origin" | "destination";

interface Msg {
  role: "user" | "assistant";
  text: string;
  offTopic?: boolean;
  notes?: string[];
}

function values(p: ParsedTrip, origin: Place | null, destination: Place | null): Partial<PlanRequest> {
  return {
    ...(origin ? { origin } : {}),
    ...(destination ? { destination } : {}),
    ...(p.departure ? { departure: p.departure } : {}),
    ...(p.load_lb ? { load_lb: p.load_lb } : {}),
    ...(p.interval_mi ? { interval_mi: p.interval_mi } : {}),
  };
}

function complete(p: ParsedTrip, origin: Place | null, destination: Place | null): TripBasics | null {
  if (!origin || !destination || !p.departure || !p.load_lb) return null;
  return { origin, destination, departure: p.departure, load_lb: p.load_lb, ...(p.interval_mi ? { interval_mi: p.interval_mi } : {}) };
}

function shortLabel(label: string): string {
  const parts = label.split(",").map((s) => s.trim());
  if (parts.length <= 3) return parts.join(", ");
  return [parts[0], parts[parts.length - 2], parts[parts.length - 1]].join(", ");
}

function PlaceRow({ label, place, options, onPick, disabled }: {
  label: string;
  place: Place | null;
  options: Place[];
  onPick: (p: Place) => void;
  disabled: boolean;
}) {
  const [open, setOpen] = useState(false);
  const seen = new Set<string>([place?.label ?? ""]);
  const choices = options
    .filter((p) => {
      if (seen.has(p.label) || (place && p.label.endsWith(`, ${place.label}`))) return false;
      seen.add(p.label);
      return true;
    })
    .slice(0, 3);
  return (
    <li className={place ? "done" : ""}>
      <span className="so-far-mark" aria-hidden="true">
        {place ? <Icon name="check" size={13} /> : null}
      </span>
      <span className="so-far-key">{label}</span>
      <span className="so-far-value">
        {place ? shortLabel(place.label) : <em>Needed</em>}
        {place && choices.length > 0 && (
          <button type="button" className="link small" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
            {open ? "Keep this" : "Change"}
          </button>
        )}
        {open && (
          <span className="so-far-options">
            {choices.map((c) => (
              <button
                key={`${c.lat},${c.lon}`}
                type="button"
                className="chip"
                disabled={disabled}
                onClick={() => {
                  setOpen(false);
                  onPick(c);
                }}
              >
                {shortLabel(c.label)}
              </button>
            ))}
          </span>
        )}
      </span>
    </li>
  );
}

export default function DescribeTrip({ view, onOpenChat, onEditForm, onFill, onReady, planning }: Props) {
  const [messages, setMessages] = useState<Msg[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [parsed, setParsed] = useState<ParsedTrip | null>(null);
  const [origin, setOrigin] = useState<Place | null>(null);
  const [destination, setDestination] = useState<Place | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    if (view === "chat") endRef.current?.scrollIntoView({ block: "end" });
  }, [messages, busy, view]);

  useEffect(() => {
    if (view === "chat" && !busy) inputRef.current?.focus();
  }, [view, busy]);

  const apply = (p: ParsedTrip, o: Place | null, d: Place | null) => {
    const ready = p.status === "ready" ? complete(p, o, d) : null;
    if (ready) onReady(ready);
    else onFill(values(p, o, d));
  };

  const send = async () => {
    const text = draft.trim();
    if (!text || busy) return;
    if (view === "starter") onOpenChat();
    const history: ConvoTurn[] = messages.filter((m) => !m.offTopic).map(({ role, text: t }) => ({ role, text: t }));
    const turn: Msg = { role: "user", text };
    setMessages((m) => [...m, turn]);
    setDraft("");
    setBusy(true);
    setError(null);
    try {
      const result = await parseTrip([...history, { role: "user", text }], BROWSER_TZ);
      const offTopic = result.status === "off_topic";
      setMessages((m) => [...m.slice(0, -1), { ...turn, offTopic }, { role: "assistant", text: result.reply, offTopic, notes: offTopic ? [] : result.notes ?? [] }]);
      if (offTopic) return;
      const o = result.origin?.match ?? null;
      const d = result.destination?.match ?? null;
      setParsed(result);
      setOrigin(o);
      setDestination(d);
      apply(result, o, d);
    } catch (e) {
      const err = e as ApiError;
      setMessages((m) => m.slice(0, -1));
      setDraft(text);
      setError(err.retryable === false ? err.message : "Couldn't read that right now. Try again, or fill in the form yourself.");
    } finally {
      setBusy(false);
    }
  };

  const pick = (which: Which, place: Place) => {
    if (!parsed) return;
    const o = which === "origin" ? place : origin;
    const d = which === "destination" ? place : destination;
    setOrigin(o);
    setDestination(d);
    apply(parsed, o, d);
  };

  const reset = () => {
    setMessages([]);
    setParsed(null);
    setOrigin(null);
    setDestination(null);
    setError(null);
    setDraft("");
  };

  const composer = (
    <div className="describe-row">
      <textarea
        id={view === "chat" ? "describe-chat" : "describe-text"}
        ref={view === "chat" ? inputRef : undefined}
        rows={1}
        maxLength={500}
        value={draft}
        placeholder={messages.length ? "Type your answer" : "Delhi to Patna, 6 am, 38 t"}
        aria-label="Describe your trip"
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            void send();
          }
        }}
        disabled={busy}
      />
      <button type="button" className="secondary" onClick={send} disabled={busy || !draft.trim()}>
        {messages.length ? "Send" : "Start"}
      </button>
    </div>
  );

  if (view === "starter") {
    return (
      <section className="describe">
        <label htmlFor="describe-text" className="describe-label">
          Describe your trip
        </label>
        {messages.length > 0 ? (
          <p className="hint">
            You have a conversation going.{" "}
            <button type="button" className="link" onClick={onOpenChat}>
              Continue it
            </button>
          </p>
        ) : (
          <>
            {composer}
            <p className="hint">Say it in your own words. I'll ask for anything missing, then check the routes.</p>
          </>
        )}
      </section>
    );
  }

  const ready = parsed?.status === "ready" && origin && destination;
  return (
    <section className="chat-view">
      <div className="so-far">
        <div className="so-far-head">
          <strong>Trip so far</strong>
          {messages.length > 0 && (
            <button type="button" className="link small" onClick={reset} disabled={busy}>
              Start over
            </button>
          )}
        </div>
        <ul>
          <PlaceRow label="From" place={origin} options={parsed?.origin?.options ?? []} onPick={(p) => pick("origin", p)} disabled={planning || busy} />
          <PlaceRow label="To" place={destination} options={parsed?.destination?.options ?? []} onPick={(p) => pick("destination", p)} disabled={planning || busy} />
          <li className={parsed?.departure ? "done" : ""}>
            <span className="so-far-mark" aria-hidden="true">
              {parsed?.departure ? <Icon name="check" size={13} /> : null}
            </span>
            <span className="so-far-key">Leaving</span>
            <span className="so-far-value">{parsed?.departure ? fmtTime(parsed.departure) : <em>Needed</em>}</span>
          </li>
          <li className={parsed?.load_lb ? "done" : ""}>
            <span className="so-far-mark" aria-hidden="true">
              {parsed?.load_lb ? <Icon name="check" size={13} /> : null}
            </span>
            <span className="so-far-key">Load</span>
            <span className="so-far-value">{parsed?.load_lb ? `${parsed.load_lb.toLocaleString()} lb` : <em>Needed</em>}</span>
          </li>
        </ul>
        <p className="so-far-foot">
          {ready && planning ? "Checking routes…" : "Breaks, risk rules and truck details come from the form."}{" "}
          <button type="button" className="link small" onClick={onEditForm}>
            Open the form
          </button>
        </p>
      </div>

      {messages.length === 0 ? (
        <p className="hint chat-empty">Tell me where you're driving from and to, when you're leaving and how heavy the load is.</p>
      ) : (
        <ol className="convo" aria-live="polite">
          {messages.map((m, i) => (
            <li key={i} className={`${m.role}${m.offTopic ? " off" : ""}`}>
              <p>{m.text}</p>
              {m.notes?.map((n) => (
                <p key={n} className="convo-note">
                  {n}
                </p>
              ))}
            </li>
          ))}
          {busy && (
            <li className="assistant waiting">
              <p>Reading…</p>
            </li>
          )}
        </ol>
      )}
      <div ref={endRef} />

      <div className="composer">
        {error && <p className="field-error">{error}</p>}
        {composer}
        <p className="note">Only trip details are used. Anything else gets a short reply.</p>
      </div>
    </section>
  );
}
