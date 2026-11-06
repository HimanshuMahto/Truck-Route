import { fmtTime } from "../format";
import { levelColor } from "../risk";
import type { RouteResult } from "../types";

export default function CheckpointTable({ route, interval }: { route: RouteResult; interval: number }) {
  return (
    <section>
      <h3 className="section-title">Checkpoints on Route {route.name}</h3>
      <p className="note">Every {interval} miles, using the forecast for the hour the truck gets there.</p>
      <div className="table-wrap">
        <table className="cp-table">
          <thead>
            <tr>
              <th scope="col">Mile</th>
              <th scope="col">Arrives</th>
              <th scope="col">Wind</th>
              <th scope="col">Rain</th>
              <th scope="col">Snow</th>
              <th scope="col">Risk</th>
            </tr>
          </thead>
          <tbody>
            {route.checkpoints.map((cp) => (
              <tr key={cp.mile} className={cp.level === 0 ? "calm" : ""} title={cp.reasons.join("\n") || undefined}>
                <td className="mile">{cp.mile.toFixed(0)}</td>
                <td>{fmtTime(cp.eta)}</td>
                <td>
                  {cp.weather.wind_mph.toFixed(0)}
                  <span className="gust">/{cp.weather.gust_mph.toFixed(0)}</span>
                </td>
                <td>{cp.weather.rain_in_hr.toFixed(2)}</td>
                <td>{cp.weather.snow_in_hr.toFixed(2)}</td>
                <td>
                  <span className="risk-cell">
                    <i style={{ background: levelColor(cp.level) }} />
                    {cp.level_label}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="note">Wind is sustained/gust in mph. Rain and snow are inches per hour.</p>
    </section>
  );
}
