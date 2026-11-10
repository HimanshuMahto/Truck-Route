import type { Place, PlanRequest, PlanResponse, SavedTrip } from "./types";

const BASE = (import.meta.env.VITE_API_BASE as string | undefined)?.replace(/\/$/, "") ?? "";

export class ApiError extends Error {
  constructor(message: string, public status: number, public retryable: boolean) {
    super(message);
  }
}

async function parse<T>(resp: Response): Promise<T> {
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    const body = data as { error?: string; retryable?: boolean };
    throw new ApiError(body.error ?? `Request failed (${resp.status})`, resp.status, body.retryable ?? resp.status >= 500);
  }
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

export async function fetchBriefing(tripId: string, signal?: AbortSignal): Promise<string> {
  const resp = await fetch(`${BASE}/api/trips/${tripId}/briefing`, { method: "POST", signal });
  return (await parse<{ briefing: string }>(resp)).briefing;
}

export async function saveTrip(tripId: string): Promise<void> {
  const resp = await fetch(`${BASE}/api/trips/${tripId}/save`, { method: "POST" });
  await parse<{ trip_id: string }>(resp);
}

export async function getTrip(tripId: string, signal?: AbortSignal): Promise<SavedTrip> {
  const resp = await fetch(`${BASE}/api/trips/${tripId}`, { signal });
  return parse<SavedTrip>(resp);
}
