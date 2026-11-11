import { fmtDay, fmtDuration, fmtHour, fmtTime } from "../format";
import { levelColor } from "../risk";
import type { Checkpoint, RouteResult, RouteStop } from "../types";
import StopSign from "./StopSign";

const METERS_PER_MILE = 1609.344;

export function fmtVisibility(m: number | null | undefined): string {
  if (m === null || m === undefined) return "–";
  const mi = m / METERS_PER_MILE;
  if (mi >= 10) return "10+";
  return mi >= 1 ? mi.toFixed(0) : mi.toFixed(2).replace(/^0/, "");
}

function restLength(min: number): string {
  if (min < 60) return `${min} min`;
  return min % 60 ? fmtDuration(min * 60) : `${min / 60} h`;
}

export function stopText(stop: RouteStop): string {
  const what = stop.kind === "overnight" ? "Overnight rest" : "Rest";
  return `${what} ${restLength(stop.rest_min)}, about mile ${Math.round(stop.mile)}`;
}

function StopRow({ stop, cols }: { stop: RouteStop; cols: number }) {
  return (
    <tr className={`stop-row ${stop.kind}`}>
      <td colSpan={cols}>
        <StopSign kind={stop.kind} size={16} />
        <span>
          <strong>{stopText(stop)}</strong> {fmtTime(stop.arrive)} to {fmtTime(stop.leave)}
        </span>
      </td>
    </tr>
  );
}

const amount = (v: number) => (v === 0 ? "0" : v.toFixed(2));

function why(cp: Checkpoint): string {
  return cp.reasons.map((r) => r.replace(/: [A-Za-z ]+( -> [A-Za-z ]+)?$/, "")).join("; ");
}

function CheckpointRow({ cp, extended, showDay, onPick }: { cp: Checkpoint; extended: boolean; showDay: boolean; onPick?: (lat: number, lon: number) => void }) {
  const cross = cp.crosswind_mph;
  return (
    <tr
      className={`${cp.level === 0 ? "calm" : ""}${onPick ? " pickable" : ""}`}
      onClick={onPick ? () => onPick(cp.lat, cp.lon) : undefined}
      onKeyDown={onPick ? (e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), onPick(cp.lat, cp.lon)) : undefined}
      tabIndex={onPick ? 0 : undefined}
      aria-label={onPick ? `Mile ${cp.mile.toFixed(0)}, ${cp.level_label}. Show on map` : undefined}
    >
      <td className="mile">{cp.mile.toFixed(0)}</td>
      <td>{showDay ? fmtTime(cp.eta) : fmtHour(cp.eta)}</td>
      <td>
        {cp.weather.wind_mph.toFixed(0)}
        <span className="gust">/{cp.weather.gust_mph.toFixed(0)}</span>
      </td>
      {extended && <td>{cross === null || cross === undefined ? "–" : cross.toFixed(0)}</td>}
      {extended && <td>{fmtVisibility(cp.weather.visibility_m)}</td>}
      <td>{amount(cp.weather.rain_in_hr)}</td>
      <td>{amount(cp.weather.snow_in_hr)}</td>
      <td>
        <span className="risk-cell">
          <i style={{ background: levelColor(cp.level) }} />
          {cp.level_label}
          {cp.alerts && cp.alerts.length > 0 && (
            <b className="alert-dot" title={cp.alerts.map((a) => a.event).join(", ")}>
              !
            </b>
          )}
        </span>
      </td>
      <td className="why" title={cp.reasons.join("\n") || undefined}>
        {why(cp)}
      </td>
    </tr>
  );
}

type Row = { key: string; mile: number; cp?: Checkpoint; stop?: RouteStop };

export default function CheckpointTable({ route, interval, extended, onPick }: {
  route: RouteResult;
  interval: number;
  extended: boolean;
  onPick?: (lat: number, lon: number) => void;
}) {
  const rows: Row[] = [
    ...route.checkpoints.map((cp) => ({ key: `cp-${cp.mile}`, mile: cp.mile, cp })),
    ...(route.stops ?? []).map((stop, i) => ({ key: `stop-${i}`, mile: stop.mile + 0.01, stop })),
  ].sort((a, b) => a.mile - b.mile);
  const cols = extended ? 9 : 7;
  let lastDay = "";
  const dayChanged = (iso: string) => {
    const day = fmtDay(iso);
    const changed = day !== lastDay;
    lastDay = day;
    return changed;
  };

  return (
    <>
      <div className="table-wrap">
        <table className="cp-table">
          <thead>
            <tr>
              <th scope="col">Mile</th>
              <th scope="col">Arrives</th>
              <th scope="col" title="Sustained / gust, mph">
                Wind
              </th>
              {extended && (
                <th scope="col" title="Wind blowing across the road, mph">
                  Cross
                </th>
              )}
              {extended && (
                <th scope="col" title="Visibility, miles">
                  Vis
                </th>
              )}
              <th scope="col" title="Inches per hour">
                Rain
              </th>
              <th scope="col" title="Inches per hour">
                Snow
              </th>
              <th scope="col">Risk</th>
              <th scope="col">Why</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) =>
              row.stop ? (
                <StopRow key={row.key} stop={row.stop} cols={cols} />
              ) : (
                <CheckpointRow key={row.key} cp={row.cp!} extended={extended} showDay={dayChanged(row.cp!.eta)} onPick={onPick} />
              ),
            )}
          </tbody>
        </table>
      </div>
      <p className="note table-note">
        Every {interval} miles, using the forecast for the hour the truck gets there{route.stops?.length ? ", counting rest stops" : ""}. Wind is
        sustained/gust in mph{extended ? ", Cross is the wind across the road in mph, Vis is visibility in miles" : ""}. Rain and snow are inches per
        hour.{onPick ? " Click a row to see it on the map." : ""}
      </p>
    </>
  );
}
