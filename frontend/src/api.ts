import type { Place, PlanRequest, PlanResponse } from "./types";

const BASE = (import.meta.env.VITE_API_BASE as string | undefined)?.replace(/\/$/, "") ?? "";

async function parse<T>(resp: Response): Promise<T> {
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) throw new Error((data as { error?: string }).error ?? `Request failed (${resp.status})`);
  return data as T;
}

export async function geocode(q: string, signal?: AbortSignal): Promise<Place[]> {
  const resp = await fetch(`${BASE}/api/geocode?q=${encodeURIComponent(q)}`, { signal });
  return (await parse<{ results: Place[] }>(resp)).results;
}

export async function planTrip(req: PlanRequest, signal?: AbortSignal): Promise<PlanResponse> {
  const resp = await fetch(`${BASE}/api/plan`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(req),
    signal,
  });
  return parse<PlanResponse>(resp);
}
