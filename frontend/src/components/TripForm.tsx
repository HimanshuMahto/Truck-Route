import { useState } from "react";
import { BROWSER_TZ, nextHourLocal, toLocalInput } from "../format";
import {
  BREAK_CHOICES,
  BREAK_PRESETS,
  CUSTOM_LIMITS,
  DEFAULT_RULES,
  DEFAULT_TRUCK,
  TRUCK_FIELDS,
  defaultBreaks,
  describeBreaks,
  describeTruck,
  type CustomKey,
  type TruckKey,
} from "../trucking";
import type { BreakPreset, BreakRules, Place, PlanRequest, RulesMode } from "../types";
import PlaceInput from "./PlaceInput";

interface Props {
  loading: boolean;
  initial?: Partial<PlanRequest> | null;
  truckRouting: boolean;
  onSubmit: (req: PlanRequest) => void;
  onClear?: () => void;
}

const EXAMPLES: { name: string; origin: Place; destination: Place }[] = [
  {
    name: "Delhi to Lucknow",
    origin: { label: "Delhi, India", lat: 28.6139, lon: 77.209 },
    destination: { label: "Lucknow, Uttar Pradesh, India", lat: 26.8467, lon: 80.9462 },
  },
  {
    name: "Denver to Salt Lake City",
    origin: { label: "Denver, Colorado, United States", lat: 39.7392, lon: -104.9903 },
    destination: { label: "Salt Lake City, Utah, United States", lat: 40.7608, lon: -111.891 },
  },
];

const RULE_CHOICES: { value: RulesMode; label: string; hint: string }[] = [
  { value: "extended", label: "Extended", hint: "Wind, rain, snow and load, plus crosswind, fog, ice and official alerts." },
  { value: "brief", label: "Brief only", hint: "Only the assessment brief's wind, rain, snow and load rules." },
];

type Numbers<K extends string> = Record<K, string>;

const toStrings = <K extends string>(obj: Record<K, number>, keys: readonly K[]): Numbers<K> =>
  Object.fromEntries(keys.map((k) => [k, String(obj[k])])) as Numbers<K>;

const CUSTOM_KEYS = Object.keys(CUSTOM_LIMITS) as CustomKey[];
const TRUCK_KEYS = Object.keys(TRUCK_FIELDS) as TruckKey[];

function inRange(value: string, min: number, max: number): boolean {
  const n = Number(value);
  return value.trim() !== "" && Number.isFinite(n) && n >= min && n <= max;
}

export default function TripForm({ loading, initial, truckRouting, onSubmit, onClear }: Props) {
  const startBreaks = initial?.breaks ?? defaultBreaks();
  const startTruck = initial?.truck ?? DEFAULT_TRUCK;
  const [origin, setOrigin] = useState<Place | null>(initial?.origin ?? null);
  const [destination, setDestination] = useState<Place | null>(initial?.destination ?? null);
  const [departure, setDeparture] = useState(initial?.departure ? toLocalInput(new Date(initial.departure)) : nextHourLocal());
  const [load, setLoad] = useState(String(initial?.load_lb ?? 35000));
  const [intervalMi, setIntervalMi] = useState<10 | 25 | 50>(initial?.interval_mi ?? 25);
  const [rules, setRules] = useState<RulesMode>(initial?.rules ?? DEFAULT_RULES);
  const [breakPreset, setBreakPreset] = useState<BreakPreset>(startBreaks.preset);
  const [custom, setCustom] = useState<Numbers<CustomKey>>(
    toStrings(startBreaks.preset === "custom" ? startBreaks : BREAK_PRESETS.india, CUSTOM_KEYS),
  );
  const [truck, setTruck] = useState<Numbers<TruckKey>>(toStrings(startTruck, TRUCK_KEYS));
  const [hazmat, setHazmat] = useState(startTruck.hazmat);

  const loadNum = Number(load);
  const customOk = breakPreset !== "custom" || CUSTOM_KEYS.every((k) => inRange(custom[k], CUSTOM_LIMITS[k].min, CUSTOM_LIMITS[k].max));
  const truckOk = !truckRouting || TRUCK_KEYS.every((k) => inRange(truck[k], TRUCK_FIELDS[k].min, TRUCK_FIELDS[k].max));
  const valid =
    origin && destination && departure && load.trim() !== "" && Number.isFinite(loadNum) && loadNum >= 0 && loadNum <= 200000 && customOk && truckOk;
  const hasInput = Boolean(origin || destination || departure || load.trim());

  const breaks: BreakRules =
    breakPreset === "custom"
      ? { preset: "custom", every_h: Number(custom.every_h), break_min: Number(custom.break_min), daily_h: Number(custom.daily_h), overnight_h: Number(custom.overnight_h) }
      : BREAK_PRESETS[breakPreset];
  const truckValue = {
    height_m: Number(truck.height_m),
    width_m: Number(truck.width_m),
    length_m: Number(truck.length_m),
    weight_t: Number(truck.weight_t),
    hazmat,
  };

  const clear = () => {
    const b = defaultBreaks();
    setOrigin(null);
    setDestination(null);
    setDeparture("");
    setLoad("");
    setIntervalMi(25);
    setRules(DEFAULT_RULES);
    setBreakPreset(b.preset);
    setCustom(toStrings(BREAK_PRESETS.india, CUSTOM_KEYS));
    setTruck(toStrings(DEFAULT_TRUCK, TRUCK_KEYS));
    setHazmat(false);
    onClear?.();
  };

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
          rules,
          breaks,
          truck: truckRouting ? truckValue : null,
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
            <input id="load" type="number" inputMode="numeric" min={0} max={200000} step={1} value={load} onChange={(e) => setLoad(e.target.value)} required />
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

      <div className="field">
        <span className="label" id="breaks-label">Driving breaks</span>
        <div className="segmented" role="radiogroup" aria-labelledby="breaks-label">
          {BREAK_CHOICES.map((c) => (
            <button
              type="button"
              key={c.value}
              role="radio"
              aria-checked={breakPreset === c.value}
              className={breakPreset === c.value ? "on" : ""}
              onClick={() => setBreakPreset(c.value)}
            >
              {c.label}
            </button>
          ))}
        </div>
        {breakPreset === "custom" ? (
          <div className="mini-grid">
            {CUSTOM_KEYS.map((k) => {
              const f = CUSTOM_LIMITS[k];
              return (
                <div className="mini-field" key={k}>
                  <label htmlFor={`custom-${k}`}>{f.label}</label>
                  <div className={`with-unit${inRange(custom[k], f.min, f.max) ? "" : " invalid"}`}>
                    <input
                      id={`custom-${k}`}
                      type="number"
                      inputMode="decimal"
                      min={f.min}
                      max={f.max}
                      step={f.step}
                      value={custom[k]}
                      onChange={(e) => setCustom((c) => ({ ...c, [k]: e.target.value }))}
                    />
                    <span>{f.unit}</span>
                  </div>
                </div>
              );
            })}
          </div>
        ) : (
          <p className="hint">{describeBreaks(breaks)}</p>
        )}
      </div>

      <div className="field">
        <span className="label" id="rules-label">Risk rules</span>
        <div className="segmented" role="radiogroup" aria-labelledby="rules-label">
          {RULE_CHOICES.map((c) => (
            <button type="button" key={c.value} role="radio" aria-checked={rules === c.value} className={rules === c.value ? "on" : ""} onClick={() => setRules(c.value)}>
              {c.label}
            </button>
          ))}
        </div>
        <p className="hint">{RULE_CHOICES.find((c) => c.value === rules)!.hint}</p>
      </div>

      {truckRouting && (
        <details className="truck-details">
          <summary>
            <span>Truck details</span>
            <span className="summary-value">{truckOk ? describeTruck(truckValue) : "Check the values"}</span>
          </summary>
          <p className="hint">Routes avoid low bridges, weight limits and truck bans that are mapped in OpenStreetMap.</p>
          <div className="mini-grid">
            {TRUCK_KEYS.map((k) => {
              const f = TRUCK_FIELDS[k];
              return (
                <div className="mini-field" key={k}>
                  <label htmlFor={`truck-${k}`}>{f.label}</label>
                  <div className={`with-unit${inRange(truck[k], f.min, f.max) ? "" : " invalid"}`}>
                    <input
                      id={`truck-${k}`}
                      type="number"
                      inputMode="decimal"
                      min={f.min}
                      max={f.max}
                      step={f.step}
                      value={truck[k]}
                      onChange={(e) => setTruck((t) => ({ ...t, [k]: e.target.value }))}
                    />
                    <span>{f.unit}</span>
                  </div>
                </div>
              );
            })}
          </div>
          <label className="check">
            <input type="checkbox" checked={hazmat} onChange={(e) => setHazmat(e.target.checked)} />
            Carrying hazardous goods
          </label>
        </details>
      )}

      <div className="form-actions">
        <button className="primary" type="submit" disabled={!valid || loading}>
          {loading ? "Checking routes…" : "Compare routes"}
        </button>
        <button type="button" className="secondary" onClick={clear} disabled={loading || !hasInput}>
          Clear
        </button>
      </div>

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
