import L from "leaflet";
import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, getStops } from "../api";
import { CircleMarker, MapContainer, Marker, Pane, Polyline, Popup, TileLayer, Tooltip, useMap } from "react-leaflet";
import { BROWSER_TZ, fmtDuration, fmtTime } from "../format";
import { RiskHeatLayer } from "../heatLayer";
import { levelColor } from "../risk";
import { MAP_INK, useDark } from "../theme";
import { fmtVisibility, stopText } from "./CheckpointTable";
import { shieldMarkup, type ShieldTone } from "./Shield";
import { stopMarkup, type StopKind } from "./StopSign";
import type { Checkpoint, Heatmap, LatLng, NearbyPlace, PlanResponse, RouteResult, RouteStop } from "../types";

const US_TZ = BROWSER_TZ.startsWith("America/") || BROWSER_TZ.startsWith("US/");
const START: { center: LatLng; zoom: number } = US_TZ ? { center: [39.5, -98.35], zoom: 4 } : { center: [22.8, 79.5], zoom: 5 };

export interface MapFocus {
  lat: number;
  lon: number;
  key: number;
}

interface Props {
  plan: PlanResponse | null;
  selectedId: number | null;
  onSelect: (id: number) => void;
  hour: number;
  showHeat: boolean;
  focus: MapFocus | null;
}

type Ink = (typeof MAP_INK)["light"];

function AutoResize() {
  const map = useMap();
  useEffect(() => {
    const observer = new ResizeObserver(() => map.invalidateSize());
    observer.observe(map.getContainer());
    return () => observer.disconnect();
  }, [map]);
  return null;
}

function FlyTo({ focus }: { focus: MapFocus | null }) {
  const map = useMap();
  useEffect(() => {
    if (focus) map.flyTo([focus.lat, focus.lon], Math.max(map.getZoom(), 12), { duration: 0.8 });
  }, [focus, map]);
  return null;
}

function FitBounds({ plan }: { plan: PlanResponse | null }) {
  const map = useMap();
  useEffect(() => {
    if (!plan) return;
    const pts = plan.routes.flatMap((r) => r.path);
    if (!pts.length) return;
    map.invalidateSize();
    map.fitBounds(L.latLngBounds(pts), { padding: [40, 40] });
  }, [plan, map]);
  return null;
}

function HeatOverlay({ data, hour, visible }: { data: Heatmap; hour: number; visible: boolean }) {
  const map = useMap();
  const layerRef = useRef<RiskHeatLayer | null>(null);

  useEffect(() => {
    const layer = new RiskHeatLayer(data);
    layerRef.current = layer;
    return () => {
      layer.remove();
      layerRef.current = null;
    };
  }, [data]);

  useEffect(() => {
    const layer = layerRef.current;
    if (!layer) return;
    if (visible && !map.hasLayer(layer)) layer.addTo(map);
    if (!visible && map.hasLayer(layer)) layer.remove();
  }, [visible, map, data]);

  useEffect(() => layerRef.current?.setHour(hour), [hour, data]);
  return null;
}

function truckPosition(route: RouteResult, t: number): LatLng | null {
  const cps = route.checkpoints;
  const times = cps.map((c) => Date.parse(c.eta));
  if (t < times[0] || t > times[times.length - 1]) return null;
  for (let i = 0; i < cps.length - 1; i++) {
    if (t <= times[i + 1]) {
      const f = times[i + 1] === times[i] ? 0 : (t - times[i]) / (times[i + 1] - times[i]);
      return [cps[i].lat + (cps[i + 1].lat - cps[i].lat) * f, cps[i].lon + (cps[i + 1].lon - cps[i].lon) * f];
    }
  }
  return [cps[cps.length - 1].lat, cps[cps.length - 1].lon];
}

function CheckpointPopup({ cp, route }: { cp: Checkpoint; route: RouteResult }) {
  const w = cp.weather;
  return (
    <div className="cp-popup">
      <div className="cp-popup-head">
        <strong>Route {route.name}, mile {cp.mile.toFixed(0)}</strong>
        <span className="risk-cell">
          <i style={{ background: levelColor(cp.level) }} />
          {cp.level_label}
        </span>
      </div>
      <dl>
        <dt>Truck arrives</dt>
        <dd>{fmtTime(cp.eta)}</dd>
        <dt>Wind</dt>
        <dd>{w.wind_mph.toFixed(0)} mph, gusts {w.gust_mph.toFixed(0)}</dd>
        <dt>Rain</dt>
        <dd>{w.rain_in_hr.toFixed(2)} in/hr</dd>
        <dt>Snow</dt>
        <dd>{w.snow_in_hr.toFixed(2)} in/hr</dd>
        {cp.crosswind_mph !== null && cp.crosswind_mph !== undefined && (
          <>
            <dt>Crosswind</dt>
            <dd>{cp.crosswind_mph.toFixed(0)} mph across the road</dd>
          </>
        )}
        {w.visibility_m !== null && w.visibility_m !== undefined && (
          <>
            <dt>Visibility</dt>
            <dd>{fmtVisibility(w.visibility_m)} mi</dd>
          </>
        )}
        {w.temp_c !== null && w.temp_c !== undefined && (
          <>
            <dt>Temperature</dt>
            <dd>
              {Math.round((w.temp_c * 9) / 5 + 32)}°F, {Math.round(w.temp_c)}°C
            </dd>
          </>
        )}
      </dl>
      {cp.alerts && cp.alerts.length > 0 && <p className="popup-alerts">Official alert: {cp.alerts.map((x) => x.event).join(", ")}</p>}
      {cp.reasons.length > 0 && (
        <ul>{cp.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
      )}
    </div>
  );
}

type PlacesState = { status: "loading" } | { status: "ready"; places: NearbyPlace[]; radius: number } | { status: "error"; message: string };

const placesError = (e: Error) => (e instanceof ApiError ? e.message.replace(/\.$/, "") : "Couldn't reach place search");

function StopPopup({ stop, route }: { stop: RouteStop; route: RouteResult }) {
  const [state, setState] = useState<PlacesState>({ status: "loading" });
  useEffect(() => {
    const ctrl = new AbortController();
    getStops(stop.lat, stop.lon, ctrl.signal)
      .then((r) => setState({ status: "ready", places: r.places, radius: r.radius_mi }))
      .catch((e) => {
        if ((e as Error).name !== "AbortError") setState({ status: "error", message: placesError(e as Error) });
      });
    return () => ctrl.abort();
  }, [stop.lat, stop.lon]);

  return (
    <div className="cp-popup stop-popup">
      <div className="cp-popup-head">
        <strong>
          Route {route.name}: {stopText(stop)}
        </strong>
      </div>
      <dl>
        <dt>Stop</dt>
        <dd>{fmtTime(stop.arrive)}</dd>
        <dt>Drive on</dt>
        <dd>{fmtTime(stop.leave)}</dd>
        <dt>Driven so far</dt>
        <dd>{fmtDuration(stop.driven_s)}</dd>
      </dl>
      <div className="stop-places">
        <span className="stop-places-title">Places to stop nearby</span>
        {state.status === "loading" && <p className="note">Looking up truck stops, fuel and dhabas…</p>}
        {state.status === "error" && <p className="note">{state.message}. Try again in a minute.</p>}
        {state.status === "ready" && state.places.length === 0 && <p className="note">Nothing mapped within {state.radius} mi.</p>}
        {state.status === "ready" && state.places.length > 0 && (
          <ul>
            {state.places.map((p) => (
              <li key={`${p.lat},${p.lon}`}>
                <a href={`https://www.openstreetmap.org/?mlat=${p.lat}&mlon=${p.lon}#map=17/${p.lat}/${p.lon}`} target="_blank" rel="noreferrer">
                  {p.name}
                </a>
                <span>
                  {p.kind}, {p.miles_away} mi{p.open_24h ? ", open 24 hours" : ""}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

const iconCache = new Map<string, L.DivIcon>();

function stopIcon(kind: StopKind, selected: boolean): L.DivIcon {
  const key = `stop-${kind}-${selected}`;
  let icon = iconCache.get(key);
  if (!icon) {
    const size = selected ? 24 : 16;
    icon = L.divIcon({ html: stopMarkup(kind, size), className: "map-stop", iconSize: [size, size], iconAnchor: [size / 2, size / 2] });
    iconCache.set(key, icon);
  }
  return icon;
}
function shieldIcon(letter: string, tone: ShieldTone): L.DivIcon {
  const key = `${letter}-${tone}`;
  let icon = iconCache.get(key);
  if (!icon) {
    icon = L.divIcon({ html: shieldMarkup(letter, tone, 30), className: "map-shield", iconSize: [30, 33], iconAnchor: [15, 16] });
    iconCache.set(key, icon);
  }
  return icon;
}

function RouteLayer({ route, selected, recommended, onSelect, ink }: {
  route: RouteResult; selected: boolean; recommended: boolean; onSelect: (id: number) => void; ink: Ink;
}) {
  const handlers = useMemo(() => ({ click: () => onSelect(route.id) }), [onSelect, route.id]);
  const labelAt = route.path[Math.floor(route.path.length * 0.45)];
  const tone: ShieldTone = recommended ? "green" : selected ? "ink" : "muted";
  return (
    <Fragment>
      <Polyline
        positions={route.path}
        pathOptions={selected ? { color: ink.selected, weight: 10, opacity: 0.9 } : { color: ink.casing, weight: 7, opacity: 0.9 }}
        eventHandlers={handlers}
      />
      {route.segments.map((s, i) => (
        <Polyline
          key={i}
          positions={s.coords}
          pathOptions={{ color: levelColor(s.level), weight: selected ? 5.5 : 3.5, opacity: selected ? 1 : 0.75 }}
          eventHandlers={handlers}
        />
      ))}
      {route.checkpoints.map((cp) => (
        <CircleMarker
          key={cp.mile}
          center={[cp.lat, cp.lon]}
          radius={selected ? 5.5 : 3}
          pathOptions={{ color: selected ? ink.selected : ink.dot, weight: selected ? 2 : 1, fillColor: levelColor(cp.level), fillOpacity: 1, opacity: 1 }}
          eventHandlers={handlers}
        >
          <Popup><CheckpointPopup cp={cp} route={route} /></Popup>
        </CircleMarker>
      ))}
      {(route.stops ?? []).map((stop, i) => (
        <Marker
          key={`stop-${i}`}
          position={[stop.lat, stop.lon]}
          icon={stopIcon(stop.kind, selected)}
          zIndexOffset={selected ? 900 : -100}
          title={stopText(stop)}
          eventHandlers={handlers}
        >
          <Popup>
            <StopPopup stop={stop} route={route} />
          </Popup>
        </Marker>
      ))}
      {labelAt && (
        <Marker
          position={labelAt}
          icon={shieldIcon(route.name, tone)}
          eventHandlers={handlers}
          zIndexOffset={selected ? 1000 : 0}
          keyboard={false}
          title={`Route ${route.name}, ${fmtDuration(route.duration_s)}`}
        />
      )}
    </Fragment>
  );
}

export default function MapView({ plan, selectedId, onSelect, hour, showHeat, focus }: Props) {
  const ink = useDark() ? MAP_INK.dark : MAP_INK.light;
  const ordered = useMemo(() => {
    if (!plan) return [];
    return [...plan.routes].sort((a, b) => Number(a.id === selectedId) - Number(b.id === selectedId));
  }, [plan, selectedId]);

  const selected = plan?.routes.find((r) => r.id === selectedId) ?? null;
  const truck = plan && selected ? truckPosition(selected, Date.parse(plan.heatmap.hours[hour])) : null;

  return (
    <MapContainer center={START.center} zoom={START.zoom} preferCanvas className="map" zoomControl>
      <TileLayer
        url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
        maxZoom={19}
        className="basemap"
        referrerPolicy="strict-origin-when-cross-origin"
      />
      <Pane name="heat" style={{ zIndex: 350 }} />
      <FitBounds plan={plan} />
      <FlyTo focus={focus} />
      {focus && (
        <CircleMarker
          key={focus.key}
          center={[focus.lat, focus.lon]}
          radius={14}
          interactive={false}
          pathOptions={{ color: ink.selected, weight: 3, fill: false, className: "focus-ring" }}
        />
      )}
      <AutoResize />
      {plan && <HeatOverlay data={plan.heatmap} hour={hour} visible={showHeat} />}
      {ordered.map((r) => (
        <RouteLayer key={r.id} route={r} selected={r.id === selectedId} recommended={r.id === plan?.recommended_id} onSelect={onSelect} ink={ink} />
      ))}
      {plan && (
        <>
          <CircleMarker center={[plan.origin.lat, plan.origin.lon]} radius={8} pathOptions={{ color: ink.casing === "#ffffff" ? "#ffffff" : "#f1f3f0", weight: 3, fillColor: "#1c2227", fillOpacity: 1 }}>
            <Tooltip direction="top" offset={[0, -8]}>From {plan.origin.label}</Tooltip>
          </CircleMarker>
          <CircleMarker center={[plan.destination.lat, plan.destination.lon]} radius={8} pathOptions={{ color: "#1f262c", weight: 3, fillColor: "#ffffff", fillOpacity: 1 }}>
            <Tooltip direction="top" offset={[0, -8]}>To {plan.destination.label}</Tooltip>
          </CircleMarker>
        </>
      )}
      {truck && (
        <CircleMarker center={truck} radius={7} pathOptions={{ color: "#ffffff", weight: 3, fillColor: "#1f262c", fillOpacity: 1 }}>
          <Tooltip permanent direction="right" offset={[10, 0]} className="truck-tag">Truck, {hour} h in</Tooltip>
        </CircleMarker>
      )}
    </MapContainer>
  );
}
