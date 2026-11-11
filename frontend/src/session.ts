const KEY = "route-weather-session";
let fallback: string | null = null;

function newId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
  return `s-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
}

export function sessionId(): string {
  try {
    const existing = window.localStorage.getItem(KEY);
    if (existing) return existing;
    const created = newId();
    window.localStorage.setItem(KEY, created);
    return created;
  } catch {
    fallback ??= newId();
    return fallback;
  }
}
