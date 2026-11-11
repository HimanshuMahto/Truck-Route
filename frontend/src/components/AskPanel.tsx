import { useEffect, useRef, useState } from "react";
import { ApiError, askTrip, getMessages } from "../api";
import type { ChatMessage } from "../types";

interface Props {
  tripId: string;
  onShowPlan: (tripId: string) => void;
}

const STARTERS = ["Is it safer to leave later?", "What's the worst stretch, and when do I hit it?", "What if my load is lighter?"];

export default function AskPanel({ tripId, onShowPlan }: Props) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState<string | null>(null);
  const [error, setError] = useState<{ message: string; retryable: boolean } | null>(null);
  const inflight = useRef<AbortController | null>(null);
  const logRef = useRef<HTMLOListElement | null>(null);

  useEffect(() => {
    const ctrl = new AbortController();
    setError(null);
    getMessages(tripId, ctrl.signal)
      .then(setMessages)
      .catch(() => undefined);
    return () => {
      ctrl.abort();
      inflight.current?.abort();
    };
  }, [tripId]);

  useEffect(() => {
    const el = logRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages, pending]);

  const send = async (text: string) => {
    const question = text.trim();
    if (!question || pending) return;
    const ctrl = new AbortController();
    inflight.current = ctrl;
    setPending(question);
    setError(null);
    setDraft("");
    try {
      const added = await askTrip(tripId, question, ctrl.signal);
      setMessages((m) => [...m, ...added]);
    } catch (e) {
      if ((e as Error).name === "AbortError") return;
      const err = e as ApiError;
      setDraft(question);
      setError({
        message: err.retryable === false ? err.message : "The assistant is unavailable right now. Your question is still in the box; try again.",
        retryable: err.retryable !== false,
      });
    } finally {
      if (inflight.current === ctrl) setPending(null);
    }
  };

  return (
    <section className="ask">

      {messages.length === 0 && !pending && (
        <div className="ask-starters">
          {STARTERS.map((q) => (
            <button key={q} type="button" className="starter" onClick={() => send(q)}>
              {q}
            </button>
          ))}
        </div>
      )}

      {(messages.length > 0 || pending) && (
        <ol className="ask-log" ref={logRef} aria-live="polite">
          {messages.map((m) => (
            <li key={m.id} className={`msg ${m.role}`}>
              <span className="who">{m.role === "user" ? "You" : "Assistant"}</span>
              <p>{m.text}</p>
              {m.tools.length > 0 && (
                <ul className="msg-tools" aria-label="What the assistant checked">
                  {m.tools.map((t, i) => (
                    <li key={i}>
                      {t.label}
                      {t.trip_id && t.trip_id !== tripId && (
                        <button type="button" className="link" onClick={() => onShowPlan(t.trip_id!)}>
                          Show this plan
                        </button>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </li>
          ))}
          {pending && (
            <>
              <li className="msg user">
                <span className="who">You</span>
                <p>{pending}</p>
              </li>
              <li className="msg assistant waiting">
                <span className="who">Assistant</span>
                <p>Checking the trip data. This can take up to a minute.</p>
              </li>
            </>
          )}
        </ol>
      )}

      {error && <p className="briefing-error">{error.message}</p>}

      <form
        className="ask-form"
        onSubmit={(e) => {
          e.preventDefault();
          void send(draft);
        }}
      >
        <label htmlFor="ask-input" className="visually-hidden">
          Your question
        </label>
        <textarea
          id="ask-input"
          rows={1}
          maxLength={1000}
          value={draft}
          placeholder="Ask about this trip"
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              void send(draft);
            }
          }}
          disabled={pending !== null}
        />
        <button type="submit" className="secondary" disabled={pending !== null || !draft.trim()}>
          Ask
        </button>
      </form>
      <p className="note">Answers are written by AI (Gemini) from this trip's results. Your questions are only visible in this browser.</p>
    </section>
  );
}
