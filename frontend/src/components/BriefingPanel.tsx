import type { BriefingState } from "../types";

export default function BriefingPanel({ state, onRetry }: { state: BriefingState; onRetry: () => void }) {
  if (state.status === "off") return null;
  return (
    <section className="briefing" aria-live="polite" aria-busy={state.status === "loading"}>
      <h3 className="section-title">Trip briefing</h3>
      {state.status === "loading" && <p className="briefing-wait">Writing a briefing from these results. This can take up to half a minute.</p>}
      {state.status === "ready" && (
        <>
          <p className="briefing-text">{state.text}</p>
          <p className="note">Written by AI (Gemini) from the route results above. The risk levels come from the rules, not the AI.</p>
        </>
      )}
      {state.status === "error" && (
        <p className="briefing-error">
          {state.retryable ? "The briefing is unavailable right now." : state.message}{" "}
          {state.retryable && (
            <button type="button" className="link" onClick={onRetry}>
              Try again
            </button>
          )}
        </p>
      )}
    </section>
  );
}
