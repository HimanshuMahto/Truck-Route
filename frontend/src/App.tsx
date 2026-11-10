import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, fetchBriefing, getTrip, planTrip } from "./api";
import BriefingPanel from "./components/BriefingPanel";
import CheckpointTable from "./components/CheckpointTable";
import DepartureStrip from "./components/DepartureStrip";
import ForecastControls from "./components/ForecastControls";
import MapView from "./components/MapView";
import RouteList from "./components/RouteList";
import SharePanel from "./components/SharePanel";
import TripForm from "./components/TripForm";
import { BROWSER_TZ, fmtTime, nextHour } from "./format";
import { LEVELS } from "./risk";
import type { BriefingState, PlanRequest, PlanResponse, SavedTrip } from "./types";

const TRIP_PATH = /^\/trip\/([a-z0-9]+)\/?$/;

function tripIdFromPath(): string | null {
  return TRIP_PATH.exec(window.location.pathname)?.[1] ?? null;
}

function setPath(path: string) {
  if (window.location.pathname !== path) window.history.replaceState(null, "", path);
}

export default function App() {
  const [plan, setPlan] = useState<PlanResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [hour, setHour] = useState(0);
  const [showHeat, setShowHeat] = useState(true);
  const [lastRequest, setLastRequest] = useState<PlanRequest | null>(null);
  const [form, setForm] = useState<{ key: number; initial: PlanRequest | null }>({ key: 0, initial: null });
  const [briefing, setBriefing] = useState<BriefingState>({ status: "off" });
  const [savedIds, setSavedIds] = useState<Set<string>>(new Set());
  const [savedView, setSavedView] = useState<SavedTrip | null>(null);
  const [openingTrip, setOpeningTrip] = useState(() => tripIdFromPath() !== null);
  const inflight = useRef<AbortController | null>(null);
  const briefingCall = useRef<AbortController | null>(null);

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
      if (existingBriefing) setBriefing({ status: "ready", text: existingBriefing });
      else if (result.briefing_enabled && result.trip_id) void loadBriefing(result.trip_id);
      else {
        briefingCall.current?.abort();
        setBriefing({ status: "off" });
      }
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

  const selected = plan?.routes.find((r) => r.id === selectedId) ?? null;

  return (
    <div className="app">
      <aside className="sidebar">
        <header className="masthead">
          <h1>
            <a href="/">Route weather check</a>
          </h1>
        </header>

        {savedView && (
          <section className="saved-banner">
            <p>
              <strong>Saved trip.</strong> Forecast from {fmtTime(savedView.created_at)}. Weather may have changed since.
            </p>
            <div className="saved-actions">
              <button type="button" className="secondary" onClick={recheck} disabled={loading}>
                Re-check with the latest forecast
              </button>
              <a href="/" className="link">
                Plan a new trip
              </a>
            </div>
          </section>
        )}

        <TripForm key={form.key} initial={form.initial} loading={loading} onSubmit={submit} />

        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {openingTrip && <p className="note">Opening saved trip…</p>}
        {loading && <p className="note">Getting three routes and the forecast at every checkpoint. This takes a few seconds.</p>}
        {!plan && !loading && !error && !openingTrip && (
          <p className="empty">
            Enter a trip to compare three routes by the weather the truck will drive through, at the hour it gets to each stretch.
          </p>
        )}

        {plan && (
          <RouteList
            plan={plan}
            selectedId={selectedId}
            onSelect={setSelectedId}
            afterSign={
              <>
                <BriefingPanel state={briefing} onRetry={() => plan.trip_id && void loadBriefing(plan.trip_id)} />
                <DepartureStrip options={plan.departure_options} disabled={loading || savedView !== null} onPick={pickDeparture} />
                <SharePanel
                  key={plan.trip_id ?? "none"}
                  tripId={plan.trip_id}
                  alreadySaved={plan.trip_id !== null && savedIds.has(plan.trip_id)}
                  onSaved={markSaved}
                />
              </>
            }
          />
        )}
        {selected && plan && <CheckpointTable route={selected} interval={plan.interval_mi} />}

        <footer className="credits">
          Routes from OSRM, weather from Open-Meteo, places from Photon, briefings by Gemini. Map data from OpenStreetMap.
        </footer>
      </aside>

      <main className="map-wrap">
        <MapView plan={plan} selectedId={selectedId} onSelect={setSelectedId} hour={hour} showHeat={showHeat} />
        <div className="map-key" aria-label="Risk levels">
          {LEVELS.map((l) => (
            <span key={l.label}>
              <i style={{ background: l.color }} />
              {l.label}
            </span>
          ))}
        </div>
        <ForecastControls hours={plan?.heatmap.hours ?? null} hour={hour} onHour={setHour} showHeat={showHeat} onShowHeat={setShowHeat} />
      </main>
    </div>
  );
}
