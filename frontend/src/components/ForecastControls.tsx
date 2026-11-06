import { useEffect, useState } from "react";
import { fmtDay, fmtHour, fmtTime, TZ } from "../format";

interface Props {
  hours: string[] | null;
  hour: number;
  onHour: (h: number) => void;
  showHeat: boolean;
  onShowHeat: (v: boolean) => void;
}

const TICK_EVERY = 6;

export default function ForecastControls({ hours, hour, onHour, showHeat, onShowHeat }: Props) {
  const [playing, setPlaying] = useState(false);
  const max = hours ? hours.length - 1 : 48;

  useEffect(() => {
    if (!playing) return;
    const t = window.setInterval(() => onHour(hour >= max ? 0 : hour + 1), 350);
    return () => window.clearInterval(t);
  }, [playing, hour, max, onHour]);

  useEffect(() => setPlaying(false), [hours]);

  const ticks = Array.from({ length: Math.floor(max / TICK_EVERY) + 1 }, (_, i) => i * TICK_EVERY);
  let lastDay = "";

  return (
    <div className={`timeline${hours ? "" : " idle"}`}>
      <div className="timeline-controls">
        <button type="button" className="play" disabled={!hours} onClick={() => setPlaying((p) => !p)} aria-label={playing ? "Pause forecast" : "Play forecast"}>
          {playing ? (
            <svg viewBox="0 0 12 12" width="12" height="12" aria-hidden="true"><rect x="2" y="1.5" width="2.6" height="9" fill="currentColor" /><rect x="7.4" y="1.5" width="2.6" height="9" fill="currentColor" /></svg>
          ) : (
            <svg viewBox="0 0 12 12" width="12" height="12" aria-hidden="true"><path d="M3 1.5L10.5 6L3 10.5Z" fill="currentColor" /></svg>
          )}
        </button>
        <label className="toggle">
          <input type="checkbox" checked={showHeat} onChange={(e) => onShowHeat(e.target.checked)} />
          Heatmap
        </label>
      </div>

      <div className="timeline-track">
        <input
          type="range"
          min={0}
          max={max}
          step={1}
          value={hour}
          disabled={!hours}
          onChange={(e) => onHour(Number(e.target.value))}
          aria-label="Forecast hour"
          aria-valuetext={hours ? `${fmtTime(hours[hour])}, ${hour} hours after departure` : undefined}
          style={{ ["--p" as string]: `${(hour / max) * 100}%` }}
        />
        <div className="ticks" aria-hidden="true">
          {ticks.map((h) => {
            const iso = hours?.[h];
            const day = iso ? fmtDay(iso) : "";
            const showDay = day !== lastDay;
            lastDay = day;
            return (
              <span key={h} style={{ left: `${(h / max) * 100}%` }}>
                {iso ? (
                  <>
                    {showDay && <b>{day}</b>}
                    {fmtHour(iso)}
                  </>
                ) : (
                  `+${h}h`
                )}
              </span>
            );
          })}
        </div>
      </div>

      <div className="timeline-now">
        {hours ? (
          <>
            <strong>{fmtTime(hours[hour])}</strong>
            <span>{hour === 0 ? `Departure hour, ${TZ}` : `${hour} h after departure`}</span>
          </>
        ) : (
          <span>Forecast for the next 48 hours appears here</span>
        )}
      </div>
    </div>
  );
}
