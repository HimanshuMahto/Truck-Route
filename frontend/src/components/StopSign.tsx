export type StopKind = "break" | "overnight";

const CUP = '<path d="M6.5 9.5h9v4.2a4.2 4.2 0 0 1-4.2 4.2h-.6a4.2 4.2 0 0 1-4.2-4.2Z" fill="#fff"/><path d="M15.4 10.8h1.3a2 2 0 0 1 0 4h-1.6" fill="none" stroke="#fff" stroke-width="1.4"/><path d="M5.5 19.4h11" stroke="#fff" stroke-width="1.4" stroke-linecap="round"/>';
const MOON = '<path d="M14.6 5.6a7 7 0 1 0 4.2 10.9 6 6 0 0 1-4.2-10.9Z" fill="#fff"/>';

export function stopMarkup(kind: StopKind, size = 24): string {
  return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" aria-hidden="true"><rect x="1" y="1" width="22" height="22" rx="3.5" fill="#1d5aa6" stroke="#fff" stroke-width="1.6"/>${kind === "break" ? CUP : MOON}</svg>`;
}

export default function StopSign({ kind, size = 18 }: { kind: StopKind; size?: number }) {
  return (
    <span
      className="stop-sign"
      role="img"
      aria-label={kind === "break" ? "Rest break" : "Overnight rest"}
      dangerouslySetInnerHTML={{ __html: stopMarkup(kind, size) }}
    />
  );
}
