export type ShieldTone = "green" | "ink" | "muted";

const OUTER = "M2 3.2C6.5 1.2 17.5 1.2 22 3.2V12.6C22 18.6 17.6 22.6 12 25C6.4 22.6 2 18.6 2 12.6Z";
const INNER = "M3.6 4.3C7.6 2.7 16.4 2.7 20.4 4.3V12.5C20.4 17.6 16.7 21 12 23.2C7.3 21 3.6 17.6 3.6 12.5Z";
const FILL: Record<ShieldTone, string> = { green: "#00704a", ink: "#1f262c", muted: "#8a949c" };

export function shieldMarkup(letter: string, tone: ShieldTone, size = 30): string {
  const h = Math.round(size * (26 / 24));
  return `<svg width="${size}" height="${h}" viewBox="0 0 24 26" aria-hidden="true"><path d="${OUTER}" fill="${FILL[tone]}"/><path d="${INNER}" fill="none" stroke="#fff" stroke-width="1"/><text x="12" y="16.6" text-anchor="middle" font-family="Overpass, sans-serif" font-weight="800" font-size="11.5" fill="#fff">${letter}</text></svg>`;
}

export default function Shield({ letter, tone = "ink", size = 30 }: { letter: string; tone?: ShieldTone; size?: number }) {
  return (
    <span className="shield" role="img" aria-label={`Route ${letter}`} dangerouslySetInnerHTML={{ __html: shieldMarkup(letter, tone, size) }} />
  );
}
