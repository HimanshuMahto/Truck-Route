import { useCallback, useRef, useState } from "react";
import { planTrip } from "./api";
import CheckpointTable from "./components/CheckpointTable";
import ForecastControls from "./components/ForecastControls";
import MapView from "./components/MapView";
import RouteList from "./components/RouteList";
import TripForm from "./components/TripForm";
import { LEVELS } from "./risk";
import type { PlanRequest, PlanResponse } from "./types";

export default function App() {
  const [plan, setPlan] = useState<PlanResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [hour, setHour] = useState(0);
  const [showHeat, setShowHeat] = useState(true);
  const inflight = useRef<AbortController | null>(null);

  const submit = useCallback(async (req: PlanRequest) => {
    inflight.current?.abort();
    const ctrl = new AbortController();
    inflight.current = ctrl;
    setLoading(true);
    setError(null);
    try {
      const result = await planTrip(req, ctrl.signal);
      setPlan(result);
      setSelectedId(result.recommended_id);
      setHour(0);
    } catch (e) {
      if ((e as Error).name !== "AbortError") setError((e as Error).message);
    } finally {
      if (inflight.current === ctrl) setLoading(false);
    }
  }, []);

  const selected = plan?.routes.find((r) => r.id === selectedId) ?? null;

  return (
    <div className="app">
      <aside className="sidebar">
        <header className="masthead">
          <h1>Route weather check</h1>
        </header>

        <TripForm loading={loading} onSubmit={submit} />

        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {loading && <p className="note">Getting three routes and the forecast at every checkpoint. This takes a few seconds.</p>}
        {!plan && !loading && !error && (
          <p className="empty">
            Enter a trip to compare three routes by the weather the truck will drive through, at the hour it gets to each stretch.
          </p>
        )}

        {plan && <RouteList plan={plan} selectedId={selectedId} onSelect={setSelectedId} />}
        {selected && plan && <CheckpointTable route={selected} interval={plan.interval_mi} />}

        <footer className="credits">Routes from OSRM, weather from Open-Meteo, places from Photon. Map data from OpenStreetMap.</footer>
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
