import { useCallback, useEffect, useState } from "react";
import { ApiError, getAiStats, type AiStats } from "../api";
import { fmtTime } from "../format";
import Icon from "./Icon";

const KEY_STORE = "ai-stats-key";
const FEATURES: Record<string, string> = { trip_entry: "Trip entry", chat: "Chat", briefing: "Briefing" };
const PROVIDERS: Record<string, string> = { gemini: "Gemini", groq: "Groq", openrouter: "OpenRouter" };
const RANGES = [1, 7, 30];

type Load = { status: "loading" } | { status: "ready"; data: AiStats } | { status: "locked"; message: string } | { status: "error"; message: string };

function readKey(): string {
  const fromUrl = new URLSearchParams(window.location.search).get("key");
  if (fromUrl) return fromUrl;
  try {
    return window.localStorage.getItem(KEY_STORE) ?? "";
  } catch {
    return "";
  }
}

function storeKey(key: string) {
  try {
    window.localStorage.setItem(KEY_STORE, key);
  } catch {
    return;
  }
}

const pct = (v: number | null) => (v === null ? "–" : `${(v * 100).toFixed(v >= 0.995 || v === 0 ? 0 : 1)}%`);
const secs = (v: number | null) => (v === null ? "–" : `${v < 10 ? v.toFixed(1) : Math.round(v)} s`);
const num = (v: number | null) => (v === null ? "–" : v.toLocaleString());
const shortDay = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" });

function Tile({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="tile">
      <span className="tile-label">{label}</span>
      <strong className="tile-value">{value}</strong>
      {sub && <span className="tile-sub">{sub}</span>}
    </div>
  );
}

function niceMax(n: number): number {
  if (n <= 4) return 4;
  const step = Math.pow(10, Math.floor(Math.log10(n)));
  for (const m of [1, 2, 2.5, 5, 10]) {
    if (m * step >= n) return m * step;
  }
  return 10 * step;
}

function DailyChart({ daily }: { daily: AiStats["daily"] }) {
  const [hover, setHover] = useState<number | null>(null);
  const max = niceMax(Math.max(...daily.map((d) => d.requests), 0));
  const ticks = [0, max / 4, max / 2, (3 * max) / 4, max];
  const labelEvery = daily.length > 14 ? 5 : daily.length > 7 ? 2 : 1;
  const series = (d: AiStats["daily"][number]) => [
    { key: "first", label: "Answered first try", value: d.requests - d.failed - d.fell_back },
    { key: "fallback", label: "Answered after fallback", value: d.fell_back },
    { key: "failed", label: "Failed", value: d.failed },
  ];
  return (
    <div className="daily">
      <div className="chart-legend" aria-hidden="true">
        <span><i className="st-first" />Answered first try</span>
        <span><i className="st-fallback" />Answered after fallback</span>
        <span><i className="st-failed" />Failed</span>
      </div>
      <div className="chart" role="img" aria-label="AI requests per day, split by outcome. The same numbers are in the tables below.">
        <div className="chart-grid">
          {ticks.map((t) => (
            <div key={t} className="gridline" style={{ bottom: `${(t / max) * 100}%` }}>
              <span>{t.toLocaleString()}</span>
            </div>
          ))}
        </div>
        <div className="columns">
          {daily.map((d, i) => (
            <div
              key={d.date}
              className={`col${hover === i ? " hot" : ""}`}
              onMouseEnter={() => setHover(i)}
              onMouseLeave={() => setHover(null)}
              onFocus={() => setHover(i)}
              onBlur={() => setHover(null)}
              tabIndex={0}
              aria-label={`${shortDay(d.date)}: ${d.requests} requests, ${d.fell_back} after fallback, ${d.failed} failed`}
            >
              <div className="stack" style={{ height: `${(d.requests / max) * 100}%` }}>
                {series(d)
                  .filter((s) => s.value > 0)
                  .map((s) => (
                    <span key={s.key} className={`seg st-${s.key}`} style={{ flexGrow: s.value }} />
                  ))}
              </div>
              {hover === i && (
                <div className="tip" role="tooltip">
                  <strong>{shortDay(d.date)}</strong>
                  <span>{d.requests} requests</span>
                  {series(d).map((s) => (
                    <span key={s.key} className="tip-row">
                      <i className={`st-${s.key}`} />
                      {s.label}: {s.value}
                    </span>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      </div>
      <div className="axis-x" aria-hidden="true">
        {daily.map((d, i) => (
          <span key={d.date}>{i % labelEvery === 0 || i === daily.length - 1 ? shortDay(d.date) : ""}</span>
        ))}
      </div>
    </div>
  );
}

export default function StatsPage() {
  const [days, setDays] = useState(7);
  const [key, setKey] = useState(readKey);
  const [draftKey, setDraftKey] = useState("");
  const [load, setLoad] = useState<Load>({ status: "loading" });
  const [tick, setTick] = useState(0);

  const fetchStats = useCallback(
    (signal: AbortSignal) => {
      setLoad((l) => (l.status === "ready" ? l : { status: "loading" }));
      getAiStats(days, key, signal)
        .then((data) => setLoad({ status: "ready", data }))
        .catch((e) => {
          if ((e as Error).name === "AbortError") return;
          const err = e as ApiError;
          if (err.status === 403) setLoad({ status: "locked", message: key ? "That key didn't work." : err.message });
          else setLoad({ status: "error", message: err.message });
        });
    },
    [days, key],
  );

  useEffect(() => {
    const ctrl = new AbortController();
    fetchStats(ctrl.signal);
    return () => ctrl.abort();
  }, [fetchStats, tick]);

  const data = load.status === "ready" ? load.data : null;
  const t = data?.totals;

  return (
    <div className="stats-app">
      <header className="topbar">
        <a href="/" className="brand" aria-label="Route weather check, home">
          <span className="brand-mark" aria-hidden="true">
            <Icon name="truck" size={17} />
          </span>
          <span className="brand-name">Route weather check</span>
        </a>
        <span className="crumb">
          <span className="crumb-sep" aria-hidden="true">
            /
          </span>
          <span className="crumb-title">AI usage</span>
        </span>
        <div className="topbar-right">
          <a className="tool" href="/" aria-label="Back to the app">
            <Icon name="route" size={16} />
            <span>Back to the app</span>
          </a>
        </div>
      </header>

      <main className="stats-main">
        <div className="stats-head">
          <div>
            <h1>AI usage</h1>
            <p>Every briefing, trip entry and chat answer: which AI answered, how often it had to fall back, and how fast.</p>
          </div>
          <div className="toolbar">
            <div className="segmented" role="radiogroup" aria-label="Time range">
              {RANGES.map((d) => (
                <button key={d} type="button" role="radio" aria-checked={days === d} className={days === d ? "on" : ""} onClick={() => setDays(d)}>
                  {d === 1 ? "24 h" : `${d} days`}
                </button>
              ))}
            </div>
            <button type="button" className="tool" onClick={() => setTick((n) => n + 1)}>
              <Icon name="refresh" size={16} />
              <span>Refresh</span>
            </button>
          </div>
        </div>

        {load.status === "loading" && <p className="note">Loading AI usage…</p>}
        {load.status === "error" && (
          <div className="callout danger" role="alert">
            <Icon name="alert" size={18} />
            <p>{load.message}</p>
          </div>
        )}
        {load.status === "locked" && (
          <form
            className="key-form"
            onSubmit={(e) => {
              e.preventDefault();
              storeKey(draftKey.trim());
              setKey(draftKey.trim());
            }}
          >
            <label htmlFor="stats-key">Stats key</label>
            <p className="note">{load.message} It's the AI_STATS_KEY value set on the server.</p>
            <div className="share-row">
              <input id="stats-key" type="password" value={draftKey} onChange={(e) => setDraftKey(e.target.value)} autoComplete="off" />
              <button className="secondary" type="submit" disabled={!draftKey.trim()}>
                Show stats
              </button>
            </div>
          </form>
        )}

        {data && t && (
          <>
            {t.requests === 0 ? (
              <div className="callout">
                <Icon name="spark" size={18} />
                <p>No AI requests in this period yet. Use trip entry, a briefing or the chat, then press Refresh.</p>
              </div>
            ) : null}

            <section className="tiles" aria-label="Summary">
              <Tile label="AI requests" value={num(t.requests)} sub={`${num(t.model_calls)} model calls`} />
              <Tile
                label="Answered"
                value={pct(t.success_rate)}
                sub={t.failed + t.quota === 0 ? "No failures" : `${t.failed + t.quota} failed${t.quota ? `, ${t.quota} of them daily limits` : ""}`}
              />
              <Tile label="Needed a fallback" value={pct(t.fallback_rate)} sub={t.fell_back ? `${t.fell_back} answered by a backup AI` : "Main AI answered everything"} />
              <Tile label="Typical answer time" value={secs(t.p50_seconds)} sub={`Slowest 5%: ${secs(t.p95_seconds)}`} />
              <Tile label="Tokens" value={num(t.input_tokens + t.output_tokens)} sub={`${num(t.input_tokens)} in, ${num(t.output_tokens)} out`} />
            </section>

            <section className="panel-card">
              <h2>Requests per day</h2>
              <DailyChart daily={data.daily} />
            </section>

            <section className="panel-card">
              <h2>By feature</h2>
              <div className="table-wrap">
                <table className="cp-table stats-table">
                  <thead>
                    <tr>
                      <th scope="col">Feature</th>
                      <th scope="col">Requests</th>
                      <th scope="col">Answered</th>
                      <th scope="col">Fell back</th>
                      <th scope="col">Failed</th>
                      <th scope="col">Typical</th>
                      <th scope="col">Slowest 5%</th>
                      <th scope="col">Tokens per request</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.by_feature.map((f) => (
                      <tr key={f.feature}>
                        <th scope="row">{FEATURES[f.feature] ?? f.feature}</th>
                        <td>{num(f.requests)}</td>
                        <td>{pct(f.success_rate)}</td>
                        <td>{pct(f.fallback_rate)}</td>
                        <td>{f.failed + f.quota}</td>
                        <td>{secs(f.p50_seconds)}</td>
                        <td>{secs(f.p95_seconds)}</td>
                        <td>{num(f.avg_tokens)}</td>
                      </tr>
                    ))}
                    {data.by_feature.length === 0 && (
                      <tr>
                        <td colSpan={8} className="empty-row">
                          No requests yet.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </section>

            <section className="panel-card">
              <h2>By AI provider</h2>
              <p className="note">Every attempt counts, including ones that failed and handed over to the next provider.</p>
              <div className="table-wrap">
                <table className="cp-table stats-table">
                  <thead>
                    <tr>
                      <th scope="col">Provider and model</th>
                      <th scope="col">Tried</th>
                      <th scope="col">Answered</th>
                      <th scope="col">Errors</th>
                      <th scope="col">Daily limit hit</th>
                      <th scope="col">Success</th>
                      <th scope="col">Typical</th>
                      <th scope="col">Slowest 5%</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.by_provider.map((p) => (
                      <tr key={`${p.provider}-${p.model}`}>
                        <th scope="row">
                          {PROVIDERS[p.provider] ?? p.provider} <span className="model-name">{p.model}</span>
                        </th>
                        <td>{num(p.tried)}</td>
                        <td>{num(p.answered)}</td>
                        <td>{p.failed}</td>
                        <td>{p.quota}</td>
                        <td>{pct(p.success_rate)}</td>
                        <td>{secs(p.p50_seconds)}</td>
                        <td>{secs(p.p95_seconds)}</td>
                      </tr>
                    ))}
                    {data.by_provider.length === 0 && (
                      <tr>
                        <td colSpan={8} className="empty-row">
                          No requests yet.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </section>

            <section className="panel-card">
              <h2>Recent problems</h2>
              {data.recent_problems.length === 0 ? (
                <p className="note">No failures or fallbacks in this period.</p>
              ) : (
                <ul className="problems">
                  {data.recent_problems.map((p) => (
                    <li key={p.at}>
                      <span className={`problem-status ${p.status === "ok" ? "recovered" : "failed"}`}>
                        {p.status === "ok" ? `Recovered by ${PROVIDERS[p.answered_by ?? ""] ?? p.answered_by}` : p.status === "quota" ? "Daily limit" : "Failed"}
                      </span>
                      <span className="problem-when">
                        {FEATURES[p.feature] ?? p.feature}, {fmtTime(p.at)}
                      </span>
                      {p.problems.map((x) => (
                        <code key={x}>{x}</code>
                      ))}
                    </li>
                  ))}
                </ul>
              )}
            </section>
            <p className="note">Updated {fmtTime(data.generated_at)}. Requests are kept for 30 days.</p>
          </>
        )}
      </main>
    </div>
  );
}
