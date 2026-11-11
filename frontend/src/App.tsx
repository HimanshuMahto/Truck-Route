import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, fetchBriefing, getTrip, getTripSnapshot, planTrip, serverFeatures } from "./api";
import AskPanel from "./components/AskPanel";
import BriefingPanel from "./components/BriefingPanel";
import CheckpointTable from "./components/CheckpointTable";
import DepartureStrip from "./components/DepartureStrip";
import DescribeTrip, { type TripBasics } from "./components/DescribeTrip";
import ForecastControls from "./components/ForecastControls";
import Icon, { type IconName } from "./components/Icon";
import MapView, { type MapFocus } from "./components/MapView";
import RouteList, { GuideSign } from "./components/RouteList";
import RulesPanel from "./components/RulesPanel";
import SharePanel from "./components/SharePanel";
import Shield from "./components/Shield";
import StopsPanel from "./components/StopsPanel";
import TripForm from "./components/TripForm";
import { BROWSER_TZ, fmtTime, nextHour } from "./format";
import { LEVELS } from "./risk";
import { DEFAULT_RULES, DEFAULT_TRUCK, defaultBreaks } from "./trucking";
import type { BriefingState, PlanRequest, PlanResponse, SavedTrip } from "./types";

const TRIP_PATH = /^\/trip\/([a-z0-9]+)\/?$/;

type Section = "plan" | "describe" | "results" | "stops" | "ask" | "rules";
type DockTab = "checkpoints" | "leave";

const SECTIONS: { id: Section; label: string; short: string; icon: IconName; blurb: string }[] = [
  { id: "plan", label: "Plan a trip", short: "Plan", icon: "route", blurb: "Where, when, what you carry and how you drive." },
  { id: "describe", label: "Describe your trip", short: "Describe", icon: "spark", blurb: "Say the trip in your own words. I'll ask for anything missing, then check the routes." },
  { id: "results", label: "Results", short: "Results", icon: "map", blurb: "The recommended route, why it won, and the other options." },
  { id: "stops", label: "Stops and alerts", short: "Stops", icon: "stops", blurb: "Rest breaks, overnight stops and official alerts on the selected route." },
  { id: "ask", label: "Ask about this trip", short: "Ask", icon: "chat", blurb: "Questions answered from this trip's results." },
  { id: "rules", label: "How risk works", short: "Rules", icon: "rules", blurb: "What each level means and how routes are ranked." },
];

function tripIdFromPath(): string | null {
  return TRIP_PATH.exec(window.location.pathname)?.[1] ?? null;
}

function setPath(path: string) {
  if (window.location.pathname !== path) window.history.replaceState(null, "", path);
}

const short = (label: string) => label.split(",")[0].trim();

const BREAK_NAMES: Record<string, string> = { india: "India breaks", us: "US breaks", custom: "custom breaks", none: "no breaks" };

function tripMeta(plan: PlanResponse, request: PlanRequest | null): string {
  const parts = [];
  if (request) parts.push(`Leaving ${fmtTime(request.departure)}`);
  parts.push(`${Math.round(plan.load_lb).toLocaleString()} lb`);
  if (plan.breaks) parts.push(BREAK_NAMES[plan.breaks.preset]);
  if (plan.rules) parts.push(plan.rules === "extended" ? "extended rules" : "brief-only rules");
  return parts.join(", ");
}

function StatusPill({ on, label }: { on: boolean; label: string }) {
  return (
    <span className={`pill${on ? " on" : ""}`} title={`${label} ${on ? "is on" : "is off on this server"}`}>
      <i />
      <span>{label}</span>
    </span>
  );
}

const isNarrow = () => window.matchMedia("(max-width: 900px)").matches;

export default function App() {
  const [plan, setPlan] = useState<PlanResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [hour, setHour] = useState(0);
  const [showHeat, setShowHeat] = useState(true);
  const [lastRequest, setLastRequest] = useState<PlanRequest | null>(null);
  const [form, setForm] = useState<{ key: number; initial: Partial<PlanRequest> | null }>({ key: 0, initial: null });
  const [ai, setAi] = useState(false);
  const [truckRouting, setTruckRouting] = useState(false);
  const [describeKey, setDescribeKey] = useState(0);
  const [briefing, setBriefing] = useState<BriefingState>({ status: "off" });
  const [savedIds, setSavedIds] = useState<Set<string>>(new Set());
  const [savedView, setSavedView] = useState<SavedTrip | null>(null);
  const [openingTrip, setOpeningTrip] = useState(() => tripIdFromPath() !== null);
  const [section, setSection] = useState<Section>("plan");
  const [focus, setFocus] = useState<MapFocus | null>(null);
  const [dockTab, setDockTab] = useState<DockTab>("checkpoints");
  const [dockOpen, setDockOpen] = useState(() => window.innerHeight >= 760);
  const inflight = useRef<AbortController | null>(null);
  const briefingCall = useRef<AbortController | null>(null);
  const panelBody = useRef<HTMLDivElement | null>(null);

  const goTo = useCallback((s: Section) => {
    setSection(s);
    panelBody.current?.scrollTo({ top: 0 });
    if (isNarrow()) document.querySelector(".rail")?.scrollIntoView({ block: "start" });
  }, []);

  const loadBriefing = useCallback(async (tripId: string) => {
    briefingCall.current?.abort();
    const ctrl = new AbortController();
    briefingCall.current = ctrl;
    setBriefing({ status: "loading" });
    try {
      const text = await fetchBriefing(tripId, ctrl.signal);
      if (!ctrl.signal.aborted) setBriefing({ status: "ready", text });
    } catch (e) {
      if ((e as Error).name === "AbortError" || ctrl.signal.aborted) return;
      const err = e as ApiError;
      setBriefing({ status: "error", message: err.message, retryable: err.retryable ?? true });
    }
  }, []);

  const showPlan = useCallback(
    (result: PlanResponse, existingBriefing: string | null) => {
      setPlan(result);
      setSelectedId(result.recommended_id);
      setHour(0);
      setFocus(null);
      if (existingBriefing) setBriefing({ status: "ready", text: existingBriefing });
      else if (result.briefing_enabled && result.trip_id) void loadBriefing(result.trip_id);
      else {
        briefingCall.current?.abort();
        setBriefing({ status: "off" });
      }
      setSection("results");
      panelBody.current?.scrollTo({ top: 0 });
      if (isNarrow()) window.scrollTo({ top: 0, behavior: "smooth" });
    },
    [loadBriefing],
  );

  const submit = useCallback(
    async (req: PlanRequest) => {
      inflight.current?.abort();
      const ctrl = new AbortController();
      inflight.current = ctrl;
      setLoading(true);
      setError(null);
      setLastRequest(req);
      try {
        const result = await planTrip(req, ctrl.signal);
        setSavedView(null);
        setPath("/");
        showPlan(result, null);
      } catch (e) {
        if ((e as Error).name !== "AbortError") setError((e as Error).message);
      } finally {
        if (inflight.current === ctrl) setLoading(false);
      }
    },
    [showPlan],
  );

  useEffect(() => {
    void serverFeatures().then((f) => {
      setAi(f.ai);
      setTruckRouting(f.truckRouting);
    });
  }, []);

  const fillForm = useCallback((values: Partial<PlanRequest>) => {
    setForm((f) => ({ key: f.key + 1, initial: { ...(f.initial ?? {}), ...values } }));
  }, []);

  const adoptPlan = useCallback(
    async (tripId: string) => {
      setError(null);
      try {
        const snap = await getTripSnapshot(tripId);
        setSavedView(null);
        setPath("/");
        setLastRequest(snap.request);
        setForm((f) => ({ key: f.key + 1, initial: snap.request }));
        showPlan(snap.result, snap.briefing);
      } catch (e) {
        setError((e as Error).message);
      }
    },
    [showPlan],
  );

  const replanWith = useCallback(
    (req: PlanRequest) => {
      setForm((f) => ({ key: f.key + 1, initial: req }));
      void submit(req);
    },
    [submit],
  );

  useEffect(() => {
    const tripId = tripIdFromPath();
    if (!tripId) return;
    const ctrl = new AbortController();
    getTrip(tripId, ctrl.signal)
      .then((trip) => {
        setSavedView(trip);
        setSavedIds((s) => new Set(s).add(trip.trip_id));
        setLastRequest(trip.request);
        setForm((f) => ({ key: f.key + 1, initial: trip.request }));
        showPlan(trip.result, trip.briefing);
      })
      .catch((e) => {
        if ((e as Error).name !== "AbortError") setError((e as Error).message);
      })
      .finally(() => setOpeningTrip(false));
    return () => ctrl.abort();
  }, [showPlan]);

  const runFromChat = useCallback(
    (basics: TripBasics) => {
      const base = form.initial ?? {};
      replanWith({
        ...basics,
        interval_mi: basics.interval_mi ?? base.interval_mi ?? 25,
        timezone: BROWSER_TZ,
        rules: base.rules ?? DEFAULT_RULES,
        breaks: base.breaks ?? defaultBreaks(),
        truck: truckRouting ? (base.truck ?? DEFAULT_TRUCK) : null,
      });
    },
    [form.initial, replanWith, truckRouting],
  );

  const pickDeparture = (iso: string) => {
    if (lastRequest) replanWith({ ...lastRequest, departure: iso, timezone: BROWSER_TZ });
  };

  const recheck = () => {
    if (!savedView) return;
    const original = new Date(savedView.request.departure);
    const departure = original.getTime() > Date.now() ? original : nextHour();
    replanWith({ ...savedView.request, departure: departure.toISOString(), timezone: BROWSER_TZ });
  };

  const markSaved = (tripId: string) => {
    setSavedIds((s) => new Set(s).add(tripId));
    setPath(`/trip/${tripId}`);
  };

  const newTrip = () => {
    inflight.current?.abort();
    briefingCall.current?.abort();
    setPlan(null);
    setSavedView(null);
    setLastRequest(null);
    setError(null);
    setLoading(false);
    setBriefing({ status: "off" });
    setForm((f) => ({ key: f.key + 1, initial: null }));
    setDescribeKey((k) => k + 1);
    setPath("/");
    goTo("plan");
  };

  const focusOn = useCallback((lat: number, lon: number) => setFocus((f) => ({ lat, lon, key: (f?.key ?? 0) + 1 })), []);

  const openDock = (tab: DockTab) => {
    setDockTab(tab);
    setDockOpen(true);
  };

  const selected = plan?.routes.find((r) => r.id === selectedId) ?? null;
  const current = SECTIONS.find((s) => s.id === section)!;
  const title = plan ? `${short(plan.origin.label)} to ${short(plan.destination.label)}` : null;
  const ranked = plan ? [...plan.routes].sort((a, b) => a.rank - b.rank) : [];

  return (
    <div className={`app${plan ? " has-plan" : ""}`}>
      <header className="topbar">
        <a href="/" className="brand" aria-label="Route weather check, home">
          <span className="brand-mark" aria-hidden="true">
            <Icon name="truck" size={17} />
          </span>
          <span className="brand-name">Route weather check</span>
        </a>
        {title && (
          <span className="crumb">
            <span className="crumb-sep" aria-hidden="true">
              /
            </span>
            <span className="crumb-title">{title}</span>
            {savedView && <span className="badge">Saved</span>}
          </span>
        )}
        <div className="topbar-right">
          {plan && (
            <div className="toolbar">
              {ai && plan.briefing_enabled && (
                <button type="button" className="tool" onClick={() => goTo("ask")}>
                  <Icon name="chat" size={16} />
                  <span>Ask</span>
                </button>
              )}
              <SharePanel
                key={`share-${plan.trip_id ?? "none"}`}
                tripId={plan.trip_id}
                alreadySaved={plan.trip_id !== null && savedIds.has(plan.trip_id)}
                onSaved={markSaved}
              />
              <button type="button" className="tool" onClick={newTrip}>
                <Icon name="plus" size={16} />
                <span>New trip</span>
              </button>
            </div>
          )}
          <div className="pills">
            <StatusPill on={truckRouting} label="Truck routing" />
            <StatusPill on={ai} label="AI" />
          </div>
        </div>
      </header>

      <nav className="rail" aria-label="Sections">
        {SECTIONS.filter((s) => s.id !== "describe" || (ai && !savedView)).map((s) => (
          <button
            key={s.id}
            type="button"
            className={`rail-item${section === s.id ? " active" : ""}`}
            onClick={() => goTo(s.id)}
            aria-current={section === s.id ? "page" : undefined}
            title={s.label}
          >
            <Icon name={s.icon} size={20} />
            <span className="rail-label">{s.short}</span>
          </button>
        ))}
      </nav>

      <aside className="panel" aria-label={current.label}>
        <div className="panel-head">
          <h1>{current.label}</h1>
          <p>{current.blurb}</p>
        </div>
        <div className="panel-body" ref={panelBody}>
          {error && (
            <div className="callout danger" role="alert">
              <Icon name="alert" size={18} />
              <p>{error}</p>
            </div>
          )}

          <div hidden={section !== "plan" && section !== "describe"} className={section === "describe" ? "chat-wrap" : "panel-stack"}>
            {ai && !savedView && (
              <DescribeTrip
                key={`describe-${describeKey}`}
                view={section === "describe" ? "chat" : "starter"}
                onOpenChat={() => goTo("describe")}
                onEditForm={() => goTo("plan")}
                onFill={fillForm}
                onReady={runFromChat}
                planning={loading}
              />
            )}
            <div hidden={section !== "plan"}>
            <TripForm
              key={`form-${form.key}`}
              initial={form.initial}
              loading={loading}
              truckRouting={truckRouting}
              onSubmit={(req) => {
                setForm((f) => ({ key: f.key, initial: req }));
                void submit(req);
              }}
              onClear={() => {
                setForm((f) => ({ key: f.key, initial: null }));
                setDescribeKey((k) => k + 1);
              }}
            />
            </div>
          </div>

          {section === "results" &&
            (plan ? (
              <div className="panel-stack">
                <div className="trip-summary">
                  <div>
                    <strong>{title}</strong>
                    <span>{tripMeta(plan, lastRequest)}</span>
                  </div>
                  <button type="button" className="tool small" onClick={() => goTo("plan")}>
                    Edit trip
                  </button>
                </div>
                {savedView && (
                  <div className="callout">
                    <Icon name="clock" size={18} />
                    <div>
                      <p>Saved trip. Forecast from {fmtTime(savedView.created_at)}; the weather may have changed since.</p>
                      <button type="button" className="link" onClick={recheck} disabled={loading}>
                        Re-check with the latest forecast
                      </button>
                    </div>
                  </div>
                )}
                <GuideSign plan={plan} />
                {briefing.status !== "off" && (
                  <section className="briefing-box">
                    <h3 className="panel-label">
                      Trip briefing{" "}
                      <span className="badge">
                        <Icon name="spark" size={12} />
                        AI
                      </span>
                    </h3>
                    <BriefingPanel state={briefing} onRetry={() => plan.trip_id && void loadBriefing(plan.trip_id)} />
                  </section>
                )}
                <section>
                  <h3 className="panel-label">Routes, best first</h3>
                  <div className="route-box">
                    <RouteList plan={plan} selectedId={selectedId} onSelect={setSelectedId} />
                  </div>
                  <div className="quick-links">
                    <button type="button" className="link" onClick={() => openDock("checkpoints")}>
                      See every checkpoint on Route {selected?.name}
                    </button>
                    <button type="button" className="link" onClick={() => openDock("leave")}>
                      Compare departure times
                    </button>
                    {(selected?.stops?.length ?? 0) > 0 && (
                      <button type="button" className="link" onClick={() => goTo("stops")}>
                        Stops and places to rest
                      </button>
                    )}
                  </div>
                </section>
              </div>
            ) : (
              <p className="panel-empty">{loading ? "Checking routes…" : "Plan a trip to see the recommended route here."}</p>
            ))}

          {section === "stops" && <StopsPanel plan={plan} route={selected} onFocus={focusOn} />}
          {section === "ask" &&
            (!ai ? (
              <p className="panel-empty">The trip assistant is not set up on this server.</p>
            ) : plan?.briefing_enabled && plan.trip_id ? (
              <AskPanel key={`ask-${plan.trip_id}`} tripId={plan.trip_id} onShowPlan={adoptPlan} />
            ) : (
              <p className="panel-empty">Plan a trip first, then ask things like "Is it safer to leave later?" or "Where do I stop overnight?"</p>
            ))}
          {section === "rules" && <RulesPanel />}
        </div>
      </aside>

      <main className="main">
        {loading && <div className="progress" role="progressbar" aria-label="Planning trip" />}
        <div className="map-area">
          <MapView plan={plan} selectedId={selectedId} onSelect={setSelectedId} hour={hour} showHeat={showHeat} focus={focus} />
          <div className="map-legend" aria-label="Risk levels">
            {LEVELS.map((l) => (
              <span key={l.label}>
                <i style={{ background: l.color }} />
                {l.label}
              </span>
            ))}
            {plan?.heatmap.includes?.includes("visibility") && <small>Shading leaves out crosswind, which depends on the road.</small>}
          </div>
          {!plan && !loading && !openingTrip && (
            <div className="map-empty">
              <strong>No trip yet</strong>
              <span>Fill in the trip and press Compare routes. The three routes and their weather appear here.</span>
            </div>
          )}
          {(loading || openingTrip) && (
            <div className="map-empty">
              <strong>{openingTrip ? "Opening saved trip" : "Checking routes"}</strong>
              <span>Getting three routes, rest stops and the forecast at every checkpoint.</span>
            </div>
          )}
        </div>
        <ForecastControls hours={plan?.heatmap.hours ?? null} hour={hour} onHour={setHour} showHeat={showHeat} onShowHeat={setShowHeat} />

        {plan && selected && (
          <section className={`dock${dockOpen ? " open" : ""}`} aria-label="Trip details">
            <div className="dock-head">
              <div className="tabs" role="tablist">
                <button type="button" role="tab" aria-selected={dockTab === "checkpoints"} className={dockTab === "checkpoints" ? "on" : ""} onClick={() => openDock("checkpoints")}>
                  Checkpoints
                </button>
                <button type="button" role="tab" aria-selected={dockTab === "leave"} className={dockTab === "leave" ? "on" : ""} onClick={() => openDock("leave")}>
                  When to leave
                </button>
              </div>
              {dockTab === "checkpoints" && (
                <div className="segmented small" role="radiogroup" aria-label="Route">
                  {ranked.map((r) => (
                    <button
                      key={r.id}
                      type="button"
                      role="radio"
                      aria-checked={r.id === selectedId}
                      className={r.id === selectedId ? "on" : ""}
                      onClick={() => {
                        setSelectedId(r.id);
                        setDockOpen(true);
                      }}
                    >
                      <Shield letter={r.name} tone={r.id === plan.recommended_id ? "green" : "muted"} size={16} />
                      <span>{r.name}</span>
                    </button>
                  ))}
                </div>
              )}
              <button type="button" className="dock-toggle" onClick={() => setDockOpen((o) => !o)} aria-expanded={dockOpen}>
                <span className={`chev${dockOpen ? " down" : ""}`} aria-hidden="true" />
                {dockOpen ? "Hide" : "Show"}
              </button>
            </div>
            {dockOpen && (
              <div className="dock-body">
                {dockTab === "checkpoints" ? (
                  <CheckpointTable route={selected} interval={plan.interval_mi} extended={plan.rules === "extended"} onPick={focusOn} />
                ) : (
                  <div className="dock-pad">
                    <DepartureStrip options={plan.departure_options} disabled={loading || savedView !== null} onPick={pickDeparture} />
                  </div>
                )}
              </div>
            )}
          </section>
        )}
      </main>
    </div>
  );
}
