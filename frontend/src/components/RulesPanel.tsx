import { LEVELS } from "../risk";

const MEANING = [
  "Normal driving.",
  "Drive with care. Slow down and watch the weather.",
  "Hazardous. Consider waiting or another route.",
  "Dangerous. Avoid unless you have to drive.",
  "Do not drive this stretch.",
];

const BRIEF = [
  ["Wind", "25 mph", "35", "45", "55+"],
  ["Rain", "0.10 in/h", "0.25", "0.50", "over 1.00"],
  ["Snow", "0.5 in/h", "1.0", "2.0", "over 3.0"],
];

const EXTENDED = [
  ["Crosswind", "15 mph", "25", "35", "45+"],
  ["Visibility", "under 1 mi", "under ½", "under ¼", "under 330 ft"],
];

function BandTable({ rows }: { rows: string[][] }) {
  return (
    <table className="band-table">
      <thead>
        <tr>
          <th scope="col" />
          {LEVELS.slice(1).map((l) => (
            <th scope="col" key={l.label} title={l.label}>
              <i style={{ background: l.color }} />
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map(([name, ...cells]) => (
          <tr key={name}>
            <th scope="row">{name}</th>
            {cells.map((c, i) => (
              <td key={i}>{c}</td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export default function RulesPanel() {
  return (
    <div className="panel-stack">
      <section>
        <h3 className="panel-label">Risk levels</h3>
        <ul className="level-list">
          {LEVELS.map((l, i) => (
            <li key={l.label}>
              <i style={{ background: l.color }} />
              <strong>{l.label}</strong>
              <span>{MEANING[i]}</span>
            </li>
          ))}
        </ul>
        <p className="note">Each checkpoint takes the worst level of all its conditions, using the forecast for the hour the truck gets there.</p>
      </section>
      <section>
        <h3 className="panel-label">Brief rules, from this level up</h3>
        <BandTable rows={BRIEF} />
        <p className="note">Over 30,000 lb, Severe wind becomes No Travel. Over 40,000 lb, High wind becomes Severe.</p>
      </section>
      <section>
        <h3 className="panel-label">Extended rules, added on top</h3>
        <BandTable rows={EXTENDED} />
        <p className="note">
          Freezing rain or drizzle is Severe, heavy freezing rain No Travel, and rain at or below freezing High. Loads under 10,000 lb raise the
          crosswind level one step. US weather service warnings set a minimum level.
        </p>
      </section>
      <section>
        <h3 className="panel-label">How routes are ranked</h3>
        <ol className="rank-list">
          <li>Fewest No Travel miles</li>
          <li>Fewest Severe miles</li>
          <li>Fewest High miles</li>
          <li>Lowest average risk</li>
          <li>Shortest door-to-door time</li>
        </ol>
      </section>
      <section>
        <h3 className="panel-label">Data</h3>
        <p className="note">
          Truck routes from openrouteservice, fallback routes from OSRM, weather from Open-Meteo, US alerts from the National Weather Service, places
          from Photon and Overpass, briefings and chat by Gemini. Map data from OpenStreetMap contributors.
        </p>
      </section>
    </div>
  );
}
