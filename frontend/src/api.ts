import { sessionId } from "./session";
import type { ChatMessage, NearbyPlace, ParsedTrip, Place, PlanRequest, PlanResponse, SavedTrip, TripSnapshot } from "./types";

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

const sessionHeaders = () => ({ "Content-Type": "application/json", "X-Session-Id": sessionId() });

export interface ServerFeatures {
  ai: boolean;
  truckRouting: boolean;
}

export async function serverFeatures(): Promise<ServerFeatures> {
  try {
    const resp = await fetch(`${BASE}/api/health`);
    const data = await parse<{ ai?: boolean; truck_routing?: boolean }>(resp);
    return { ai: Boolean(data.ai), truckRouting: Boolean(data.truck_routing) };
  } catch {
    return { ai: false, truckRouting: false };
  }
}

export async function getStops(lat: number, lon: number, signal?: AbortSignal): Promise<{ places: NearbyPlace[]; radius_mi: number }> {
  const resp = await fetch(`${BASE}/api/stops?lat=${lat}&lon=${lon}`, { signal });
  return parse<{ places: NearbyPlace[]; radius_mi: number }>(resp);
}

export interface ConvoTurn {
  role: "user" | "assistant";
  text: string;
}

export async function parseTrip(messages: ConvoTurn[], timezone: string, signal?: AbortSignal): Promise<ParsedTrip> {
  const resp = await fetch(`${BASE}/api/parse-trip`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ messages, timezone }),
    signal,
  });
  return parse<ParsedTrip>(resp);
}

export async function getMessages(tripId: string, signal?: AbortSignal): Promise<ChatMessage[]> {
  const resp = await fetch(`${BASE}/api/trips/${tripId}/messages`, { headers: sessionHeaders(), signal });
  return (await parse<{ messages: ChatMessage[] }>(resp)).messages;
}

export async function askTrip(tripId: string, message: string, signal?: AbortSignal): Promise<ChatMessage[]> {
  const resp = await fetch(`${BASE}/api/trips/${tripId}/ask`, {
    method: "POST",
    headers: sessionHeaders(),
    body: JSON.stringify({ message }),
    signal,
  });
  return (await parse<{ messages: ChatMessage[] }>(resp)).messages;
}

export async function getTripSnapshot(tripId: string, signal?: AbortSignal): Promise<TripSnapshot> {
  const resp = await fetch(`${BASE}/api/trips/${tripId}/result`, { signal });
  return parse<TripSnapshot>(resp);
}

export interface AiBlock {
  requests: number;
  ok: number;
  failed: number;
  quota: number;
  fell_back: number;
  success_rate: number | null;
  fallback_rate: number | null;
  p50_seconds: number | null;
  p95_seconds: number | null;
  model_calls: number;
  input_tokens: number;
  output_tokens: number;
  avg_tokens: number | null;
}

export interface AiStats {
  days: number;
  generated_at: string;
  totals: AiBlock;
  by_feature: (AiBlock & { feature: string })[];
  by_provider: {
    provider: string;
    model: string;
    tried: number;
    answered: number;
    failed: number;
    quota: number;
    success_rate: number | null;
    p50_seconds: number | null;
    p95_seconds: number | null;
  }[];
  daily: { date: string; requests: number; failed: number; fell_back: number }[];
  recent_problems: { at: string; feature: string; status: string; answered_by: string | null; problems: string[] }[];
}

export async function getAiStats(days: number, key: string, signal?: AbortSignal): Promise<AiStats> {
  const resp = await fetch(`${BASE}/api/ai-stats?days=${days}`, { headers: key ? { "X-Stats-Key": key } : {}, signal });
  return parse<AiStats>(resp);
}
