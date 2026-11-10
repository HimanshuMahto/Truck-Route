export type Level = 0 | 1 | 2 | 3 | 4;
export type LevelLabel = "Low" | "Moderate" | "High" | "Severe" | "No Travel";
export type LatLng = [number, number];

export interface Place {
  label: string;
  lat: number;
  lon: number;
}

export interface CheckpointWeather {
  forecast_time: string;
  wind_mph: number;
  gust_mph: number;
  rain_in_hr: number;
  snow_in_hr: number;
}

export interface Checkpoint {
  mile: number;
  lat: number;
  lon: number;
  eta: string;
  weather: CheckpointWeather;
  level: Level;
  level_label: LevelLabel;
  wind_level: Level;
  rain_level: Level;
  snow_level: Level;
  reasons: string[];
}

export interface RouteSegment {
  level: Level;
  coords: LatLng[];
}

export interface RouteResult {
  id: number;
  name: string;
  source: "osrm" | "via-detour";
  rank: number;
  distance_mi: number;
  duration_s: number;
  departure: string;
  arrival: string;
  miles_by_level: Record<LevelLabel, number>;
  avg_risk: number;
  max_level: Level;
  max_level_label: LevelLabel;
  travelable: boolean;
  checkpoints: Checkpoint[];
  segments: RouteSegment[];
  path: LatLng[];
}

export interface Heatmap {
  grid: { lat0: number; lon0: number; dlat: number; dlon: number; ny: number; nx: number };
  cells: [number, number][];
  hours: string[];
  levels: number[][];
}

export interface PlanRequest {
  origin: Place;
  destination: Place;
  departure: string;
  load_lb: number;
  interval_mi: 10 | 25 | 50;
  timezone: string;
}

export interface DepartureHour {
  offset_h: number;
  departure: string;
  route_id: number;
  route: string;
  miles_by_level: Record<LevelLabel, number>;
  avg_risk: number;
  duration_s: number;
  max_level: Level;
}

export interface DepartureOptions {
  hours: DepartureHour[];
  best: { start_h: number; end_h: number } | null;
}

export interface SavedTrip {
  trip_id: string;
  created_at: string;
  saved_at: string | null;
  request: PlanRequest;
  result: PlanResponse;
  briefing: string | null;
}

export type BriefingState =
  | { status: "off" }
  | { status: "loading" }
  | { status: "ready"; text: string }
  | { status: "error"; message: string; retryable: boolean };

export interface Comparison {
  route: string;
  reason: string;
  best: string;
  other: string;
}

export interface PlanResponse {
  recommended_id: number;
  recommendation: string;
  comparisons: Comparison[];
  interval_mi: number;
  load_lb: number;
  timezone: string;
  routes: RouteResult[];
  departure_options: DepartureOptions;
  heatmap: Heatmap;
  origin: Place;
  destination: Place;
  trip_id: string | null;
  briefing_enabled: boolean;
}
