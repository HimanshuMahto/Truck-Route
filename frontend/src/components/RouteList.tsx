import type { ReactNode } from "react";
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

function GuideSign({ plan, route }: { plan: PlanResponse; route: RouteResult }) {
  const allBlocked = plan.routes.every((r) => !r.travelable);
  return (
    <section className={`sign${allBlocked ? " closed" : ""}`} aria-live="polite">
      <div className="sign-face">
        <div className="sign-head">
          <Shield letter={route.name} tone={allBlocked ? "ink" : "green"} size={40} />
          <h2>Take Route {route.name}</h2>
        </div>
        <p className="sign-main">
          {fmtDuration(route.duration_s)}, {fmtMiles(route.distance_mi)}. Arrives {fmtTime(route.arrival)}.
        </p>
        <p>{worstLine(route)}</p>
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

function RouteRow({ route, recommended, selected, onSelect }: {
  route: RouteResult; recommended: boolean; selected: boolean; onSelect: () => void;
}) {
  return (
    <li>
      <button type="button" className={`route-row${selected ? " selected" : ""}`} onClick={onSelect} aria-pressed={selected}>
        <Shield letter={route.name} tone={recommended ? "green" : selected ? "ink" : "muted"} />
        <div className="route-body">
          <div className="route-line">
            <strong>{fmtDuration(route.duration_s)}</strong>
            <span>{fmtMiles(route.distance_mi)}</span>
            <span className="route-arrive">Arrives {fmtTime(route.arrival)}</span>
          </div>
          <RiskStrip route={route} />
          <div className={`route-risk${route.travelable ? "" : " blocked"}`}>
            <span>{riskSummary(route.miles_by_level)}</span>
            <span className="avg">Avg risk {route.avg_risk.toFixed(2)}</span>
          </div>
          {route.source === "via-detour" && <div className="route-note">Alternate found by routing through a detour point</div>}
        </div>
      </button>
    </li>
  );
}

export default function RouteList({ plan, selectedId, onSelect, afterSign }: {
  plan: PlanResponse; selectedId: number | null; onSelect: (id: number) => void; afterSign?: ReactNode;
}) {
  const ranked = [...plan.routes].sort((a, b) => a.rank - b.rank);
  const best = plan.routes.find((r) => r.id === plan.recommended_id)!;
  return (
    <>
      <GuideSign plan={plan} route={best} />
      {afterSign}
      <section>
        <h3 className="section-title">All routes, best first</h3>
        {plan.routes.length < 3 && <p className="note">Only {plan.routes.length} distinct route(s) exist for this trip.</p>}
        <ul className="route-list">
          {ranked.map((r) => (
            <RouteRow key={r.id} route={r} recommended={r.id === plan.recommended_id} selected={r.id === selectedId} onSelect={() => onSelect(r.id)} />
          ))}
        </ul>
      </section>
    </>
  );
}
