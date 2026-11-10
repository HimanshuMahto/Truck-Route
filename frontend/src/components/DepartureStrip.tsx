import { fmtDuration, fmtHour, fmtTime } from "../format";
import { levelColor, levelLabel, riskSummary } from "../risk";
import type { DepartureOptions } from "../types";

interface Props {
  options: DepartureOptions;
  disabled: boolean;
  onPick: (departureIso: string) => void;
}

const LABEL_EVERY = 6;

function summary(options: DepartureOptions): string {
  const { best, hours } = options;
  if (!best) return "";
  if (best.start_h === 0) {
    return best.end_h === 0
      ? "Your planned departure is the safest time in the next 24 hours."
      : `Your planned departure is in the safest window, which runs until ${fmtTime(hours[best.end_h].departure)}.`;
  }
  const start = fmtTime(hours[best.start_h].departure);
  return best.end_h === best.start_h
    ? `Safest time to leave: ${start}.`
    : `Safest time to leave: between ${start} and ${fmtTime(hours[best.end_h].departure)}.`;
}

export default function DepartureStrip({ options, disabled, onPick }: Props) {
  const { hours, best } = options;
  const last = hours.length - 1;
  return (
    <section className="when">
      <h3 className="section-title">When to leave</h3>
      <p className="when-summary">{summary(options)}</p>
      <div className="when-strip" role="group" aria-label="Risk by departure time, next 24 hours">
        {best && (
          <span
            className="when-best"
            aria-hidden="true"
            style={{ left: `${(best.start_h / hours.length) * 100}%`, width: `${((best.end_h - best.start_h + 1) / hours.length) * 100}%` }}
          />
        )}
        {hours.map((h) => {
          const label = `Leave ${fmtTime(h.departure)}: Route ${h.route}, ${riskSummary(h.miles_by_level)}, worst ${levelLabel(h.max_level)}, ${fmtDuration(h.duration_s)}`;
          return (
            <button
              key={h.offset_h}
              type="button"
              className={`when-cell${h.offset_h === 0 ? " current" : ""}`}
              style={{ background: levelColor(h.max_level) }}
              title={label}
              aria-label={label}
              disabled={disabled || h.offset_h === 0}
              onClick={() => onPick(h.departure)}
            />
          );
        })}
      </div>
      <div className="when-axis" aria-hidden="true">
        {hours
          .filter((h) => h.offset_h % LABEL_EVERY === 0)
          .map((h) => (
            <span key={h.offset_h} style={{ left: `${((h.offset_h + 0.5) / hours.length) * 100}%` }}>
              {h.offset_h === 0 ? "Planned" : fmtHour(h.departure)}
            </span>
          ))}
      </div>
      <p className="note">
        Each block is a departure time over the next {last} hours, coloured by the worst weather on the best route if you left then. Click
        one to plan that departure.
      </p>
    </section>
  );
}
