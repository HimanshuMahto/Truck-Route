import { fmtDuration, fmtMiles, fmtTime } from "../format";
import { LEVELS, riskSummary } from "../risk";
import type { PlanResponse, RouteResult } from "../types";
import Shield from "./Shield";

function RiskStrip({ route }: { route: RouteResult }) {
  return (
    <div className="strip" aria-hidden="true">
      {LEVELS.map(({ label, color }) => {
        const mi = route.miles_by_level[label];
        if (!mi) return null;
        return <span key={label} style={{ flexGrow: mi, background: color }} />;
      })}
    </div>
  );
}

function worstLine(route: RouteResult): string {
  if (route.max_level === 0) return "No risky weather forecast along the way.";
  const label = route.max_level_label;
  return `Worst stretch: ${label}, ${Math.round(route.miles_by_level[label])} mi.`;
}

const capitalize = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

export function stopCount(route: RouteResult): string | null {
  const stops = route.stops ?? [];
  if (!stops.length) return null;
  const rests = stops.filter((s) => s.kind === "break").length;
  const nights = stops.length - rests;
  const parts = [];
  if (rests) parts.push(`${rests} rest ${rests === 1 ? "break" : "breaks"}`);
  if (nights) parts.push(`${nights} overnight ${nights === 1 ? "stop" : "stops"}`);
  return parts.join(" and ");
}

function timeLine(route: RouteResult): string {
  const stops = stopCount(route);
  if (!stops || route.drive_s === undefined) return `${fmtDuration(route.duration_s)}, ${fmtMiles(route.distance_mi)}.`;
  return `${fmtDuration(route.duration_s)} with ${stops} (${fmtDuration(route.drive_s)} driving), ${fmtMiles(route.distance_mi)}.`;
}

export function GuideSign({ plan }: { plan: PlanResponse }) {
  const route = plan.routes.find((r) => r.id === plan.recommended_id)!;
  const allBlocked = plan.routes.every((r) => !r.travelable);
  const routing = plan.routing;
  return (
    <section className={`sign${allBlocked ? " closed" : ""}`} aria-live="polite">
      <div className="sign-face">
        <div className="sign-head">
          <Shield letter={route.name} tone={allBlocked ? "ink" : "green"} size={40} />
          <h2>Take Route {route.name}</h2>
        </div>
        <p className="sign-main">
          {timeLine(route)} Arrives {fmtTime(route.arrival)}.
        </p>
        <p>{worstLine(route)}</p>
        {routing && (
          <p className={`sign-truck${routing.truck_checked ? " ok" : ""}`}>
            {routing.truck_checked ? "Truck-legal for this truck, as far as mapped" : "Not checked for truck restrictions"}
          </p>
        )}
        {allBlocked && <p className="sign-warn">Every route has a No Travel stretch. Try a later departure or a lighter load.</p>}
        {plan.comparisons.length > 0 && (
          <ul className="sign-why">
            {plan.comparisons.map((c) => (
              <li key={c.route}>
                <span className="vs">Over {c.route}</span>
                <span>
                  {capitalize(c.reason)}
                  {c.best && (
                    <>
                      : <span className="nowrap">{c.best}</span> vs <span className="nowrap">{c.other}</span>
                    </>
                  )}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

export function tripNotes(plan: PlanResponse): { text: string; warn: boolean }[] {
  const notes: { text: string; warn: boolean }[] = [];
  if (plan.routing) notes.push({ text: plan.routing.note, warn: !plan.routing.truck_checked && plan.routing.note.startsWith("No route") });
  if (plan.breaks && plan.breaks.preset !== "none" && plan.breaks.label) notes.push({ text: `Breaks: ${plan.breaks.label}.`, warn: false });
  if (plan.alerts) notes.push({ text: plan.alerts.note, warn: false });
  if (plan.rules === "brief") notes.push({ text: "Brief-only risk rules: crosswind, fog, ice and alerts are not counted.", warn: false });
  return notes;
}

function RouteRow({ route, recommended, selected, onSelect }: { route: RouteResult; recommended: boolean; selected: boolean; onSelect: () => void }) {
  const stops = stopCount(route);
  return (
    <li>
      <button type="button" className={`route-row${selected ? " selected" : ""}`} onClick={onSelect} aria-pressed={selected}>
        <Shield letter={route.name} tone={recommended ? "green" : selected ? "ink" : "muted"} />
        <div className="route-body">
          <div className="route-line">
            <strong>{fmtDuration(route.duration_s)}</strong>
            <span>{fmtMiles(route.distance_mi)}</span>
            {recommended && <span className="badge good">Recommended</span>}
            <span className="route-arrive">Arrives {fmtTime(route.arrival)}</span>
          </div>
          <RiskStrip route={route} />
          <div className={`route-risk${route.travelable ? "" : " blocked"}`}>
            <span>{riskSummary(route.miles_by_level)}</span>
            <span className="avg">Avg risk {route.avg_risk.toFixed(2)}</span>
          </div>
          {(stops || route.source.endsWith("detour")) && (
            <div className="route-note">
              {stops && `${stops}, ${fmtDuration(route.drive_s ?? route.duration_s)} driving. `}
              {route.source.endsWith("detour") && "Alternate found through a detour point."}
            </div>
          )}
        </div>
      </button>
    </li>
  );
}

export default function RouteList({ plan, selectedId, onSelect }: { plan: PlanResponse; selectedId: number | null; onSelect: (id: number) => void }) {
  const ranked = [...plan.routes].sort((a, b) => a.rank - b.rank);
  return (
    <>
      {plan.routes.length < 3 && <p className="note pad">Only {plan.routes.length} distinct route(s) exist for this trip.</p>}
      <ul className="route-list">
        {ranked.map((r) => (
          <RouteRow key={r.id} route={r} recommended={r.id === plan.recommended_id} selected={r.id === selectedId} onSelect={() => onSelect(r.id)} />
        ))}
      </ul>
    </>
  );
}
