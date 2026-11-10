import { useState } from "react";
import { BROWSER_TZ, nextHourLocal, toLocalInput } from "../format";
import type { Place, PlanRequest } from "../types";
import PlaceInput from "./PlaceInput";

interface Props {
  loading: boolean;
  initial?: PlanRequest | null;
  onSubmit: (req: PlanRequest) => void;
}

const EXAMPLES: { name: string; origin: Place; destination: Place }[] = [
  {
    name: "Denver to Salt Lake City",
    origin: { label: "Denver, Colorado, United States", lat: 39.7392, lon: -104.9903 },
    destination: { label: "Salt Lake City, Utah, United States", lat: 40.7608, lon: -111.891 },
  },
  {
    name: "Chicago to Minneapolis",
    origin: { label: "Chicago, Illinois, United States", lat: 41.8781, lon: -87.6298 },
    destination: { label: "Minneapolis, Minnesota, United States", lat: 44.9778, lon: -93.265 },
  },
];

export default function TripForm({ loading, initial, onSubmit }: Props) {
  const [origin, setOrigin] = useState<Place | null>(initial?.origin ?? null);
  const [destination, setDestination] = useState<Place | null>(initial?.destination ?? null);
  const [departure, setDeparture] = useState(initial ? toLocalInput(new Date(initial.departure)) : nextHourLocal());
  const [load, setLoad] = useState(String(initial?.load_lb ?? 35000));
  const [intervalMi, setIntervalMi] = useState<10 | 25 | 50>(initial?.interval_mi ?? 25);

  const loadNum = Number(load);
  const valid = origin && destination && departure && Number.isFinite(loadNum) && loadNum >= 0 && loadNum <= 200000;

  return (
    <form
      className="trip-form"
      onSubmit={(e) => {
        e.preventDefault();
        if (!valid) return;
        onSubmit({
          origin: origin!,
          destination: destination!,
          departure: new Date(departure).toISOString(),
          load_lb: loadNum,
          interval_mi: intervalMi,
          timezone: BROWSER_TZ,
        });
      }}
    >
      <div className="itinerary">
        <PlaceInput kind="origin" label="From" value={origin} onChange={setOrigin} placeholder="City, address or lat, lon" />
        <PlaceInput kind="destination" label="To" value={destination} onChange={setDestination} placeholder="City, address or lat, lon" />
      </div>

      <div className="trip-row">
        <div className="field">
          <label htmlFor="departure">Leaving</label>
          <input id="departure" type="datetime-local" value={departure} onChange={(e) => setDeparture(e.target.value)} required />
        </div>
        <div className="field">
          <label htmlFor="load">Load</label>
          <div className="with-unit">
            <input id="load" type="number" inputMode="numeric" min={0} max={200000} step={500} value={load} onChange={(e) => setLoad(e.target.value)} required />
            <span>lb</span>
          </div>
        </div>
      </div>

      <div className="field">
        <span className="label" id="interval-label">Check weather every</span>
        <div className="segmented" role="radiogroup" aria-labelledby="interval-label">
          {([10, 25, 50] as const).map((n) => (
            <button type="button" key={n} role="radio" aria-checked={intervalMi === n} className={intervalMi === n ? "on" : ""} onClick={() => setIntervalMi(n)}>
              {n} mi
            </button>
          ))}
        </div>
      </div>

      <button className="primary" type="submit" disabled={!valid || loading}>
        {loading ? "Checking routes…" : "Compare routes"}
      </button>

      <p className="examples">
        Or try{" "}
        {EXAMPLES.map((ex, i) => (
          <span key={ex.name}>
            {i > 0 && " or "}
            <button
              type="button"
              className="link"
              onClick={() => {
                setOrigin(ex.origin);
                setDestination(ex.destination);
              }}
            >
              {ex.name}
            </button>
          </span>
        ))}
      </p>
    </form>
  );
}
