import { useState } from "react";
import { ApiError, getStops } from "../api";
import { fmtDuration, fmtTime } from "../format";
import { levelColor, levelLabel } from "../risk";
import type { NearbyPlace, PlanResponse, RouteResult, RouteStop } from "../types";
import { stopText } from "./CheckpointTable";
import { tripNotes } from "./RouteList";
import StopSign from "./StopSign";

type Places = { status: "idle" } | { status: "loading" } | { status: "ready"; places: NearbyPlace[]; radius: number } | { status: "error"; message: string };

function StopItem({ stop, onFocus }: { stop: RouteStop; onFocus: (lat: number, lon: number) => void }) {
  const [places, setPlaces] = useState<Places>({ status: "idle" });
  const load = async () => {
    setPlaces({ status: "loading" });
    try {
      const r = await getStops(stop.lat, stop.lon);
      setPlaces({ status: "ready", places: r.places, radius: r.radius_mi });
    } catch (e) {
      setPlaces({ status: "error", message: e instanceof ApiError ? e.message : "Couldn't reach place search" });
    }
  };
  return (
    <li className={`stop-item ${stop.kind}`}>
      <StopSign kind={stop.kind} size={22} />
      <div className="stop-item-body">
        <button type="button" className="stop-item-title" onClick={() => onFocus(stop.lat, stop.lon)}>
          {stopText(stop)}
        </button>
        <span className="stop-item-time">
          {fmtTime(stop.arrive)} to {fmtTime(stop.leave)}, after {fmtDuration(stop.driven_s)} of driving
        </span>
        {places.status === "idle" && (
          <button type="button" className="link" onClick={load}>
            Find truck stops, fuel and dhabas nearby
          </button>
        )}
        {places.status === "loading" && <span className="note">Looking up places nearby. This can take a few seconds.</span>}
        {places.status === "error" && (
          <span className="note">
            {places.message.replace(/\.$/, "")}.{" "}
            <button type="button" className="link" onClick={load}>
              Try again
            </button>
          </span>
        )}
        {places.status === "ready" && places.places.length === 0 && <span className="note">Nothing mapped within {places.radius} mi.</span>}
        {places.status === "ready" && places.places.length > 0 && (
          <ul className="place-list">
            {places.places.map((p) => (
              <li key={`${p.lat},${p.lon}`}>
                <button type="button" className="place-name" onClick={() => onFocus(p.lat, p.lon)}>
                  {p.name}
                </button>
                <span>
                  {p.kind}, {p.miles_away} mi{p.open_24h ? ", open 24 hours" : ""}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </li>
  );
}

export default function StopsPanel({ plan, route, onFocus }: { plan: PlanResponse | null; route: RouteResult | null; onFocus: (lat: number, lon: number) => void }) {
  if (!plan || !route) {
    return <p className="panel-empty">Plan a trip to see rest stops, overnight stops and weather alerts for the route.</p>;
  }
  const stops = route.stops ?? [];
  const alerts = route.alerts ?? [];
  return (
    <div className="panel-stack">
      <section>
        <h3 className="panel-label">Stops on Route {route.name}</h3>
        {stops.length === 0 ? (
          <p className="note">{plan.breaks?.preset === "none" ? "Planned without driving breaks." : "No breaks needed on this route."}</p>
        ) : (
          <ul className="stop-items">
            {stops.map((s, i) => (
              <StopItem key={`${route.id}-${i}`} stop={s} onFocus={onFocus} />
            ))}
          </ul>
        )}
      </section>
      <section>
        <h3 className="panel-label">Official weather alerts</h3>
        {alerts.length === 0 ? (
          <p className="note">{plan.alerts?.checked ? "No active alerts along this route." : plan.alerts?.note ?? "Not checked."}</p>
        ) : (
          <ul className="alert-items">
            {alerts.map((a) => (
              <li key={a.id}>
                <span className="risk-cell">
                  <i style={{ background: a.level === null ? "var(--faint)" : levelColor(a.level) }} />
                  <strong>{a.event}</strong>
                </span>
                <span className="note">
                  {Math.round(a.from_mile) === Math.round(a.to_mile) ? `Mile ${Math.round(a.from_mile)}` : `Miles ${Math.round(a.from_mile)} to ${Math.round(a.to_mile)}`}
                  {a.ends ? `, until ${fmtTime(a.ends)}` : ""}. {a.level !== null ? `Counts as ${levelLabel(a.level)}.` : "Shown for information."}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
      <section>
        <h3 className="panel-label">About these results</h3>
        <ul className="trip-notes">
          {tripNotes(plan).map((n) => (
            <li key={n.text} className={n.warn ? "warn" : ""}>
              {n.text}
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
