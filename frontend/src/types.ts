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
  wind_dir_deg?: number | null;
  visibility_m?: number | null;
  temp_c?: number | null;
  weather_code?: number | null;
}

export interface CheckpointAlert {
  id: string;
  event: string;
  headline: string;
  level: Level | null;
  ends: string | null;
}

export interface RouteAlert extends CheckpointAlert {
  area: string | null;
  severity: string | null;
  starts: string | null;
  from_mile: number;
  to_mile: number;
}

export interface RouteStop {
  kind: "break" | "overnight";
  mile: number;
  lat: number;
  lon: number;
  arrive: string;
  leave: string;
  rest_min: number;
  driven_s: number;
}

export interface NearbyPlace {
  name: string;
  kind: string;
  lat: number;
  lon: number;
  miles_away: number;
  open_24h: boolean;
}

export type RulesMode = "extended" | "brief";
export type BreakPreset = "india" | "us" | "custom" | "none";

export interface BreakRules {
  preset: BreakPreset;
  every_h: number;
  break_min: number;
  daily_h: number;
  overnight_h: number;
  label?: string;
}

export interface Truck {
  height_m: number;
  width_m: number;
  length_m: number;
  weight_t: number;
  hazmat: boolean;
}

export interface RoutingInfo {
  engine: "openrouteservice" | "osrm";
  truck_checked: boolean;
  note: string;
  truck: Truck | null;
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
  crosswind_level?: Level;
  visibility_level?: Level;
  ice_level?: Level;
  alert_level?: Level;
  crosswind_mph?: number | null;
  bearing?: number | null;
  alerts?: CheckpointAlert[];
  reasons: string[];
}

export interface RouteSegment {
  level: Level;
  coords: LatLng[];
}

export interface RouteResult {
  id: number;
  name: string;
  source: "osrm" | "via-detour" | "ors" | "ors-detour";
  truck_checked?: boolean;
  rank: number;
  distance_mi: number;
  duration_s: number;
  drive_s?: number;
  rest_s?: number;
  stops?: RouteStop[];
  alerts?: RouteAlert[];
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
  includes?: string[];
}

export interface PlanRequest {
  origin: Place;
  destination: Place;
  departure: string;
  load_lb: number;
  interval_mi: 10 | 25 | 50;
  timezone: string;
  rules?: RulesMode;
  breaks?: BreakRules;
  truck?: Truck | null;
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
  rules?: RulesMode;
  breaks?: BreakRules;
  routing?: RoutingInfo;
  alerts?: { checked: boolean; note: string };
  routes: RouteResult[];
  departure_options: DepartureOptions;
  heatmap: Heatmap;
  origin: Place;
  destination: Place;
  trip_id: string | null;
  briefing_enabled: boolean;
}

export interface PlaceMatch {
  query: string | null;
  match: Place | null;
  options: Place[];
}

export interface ParsedTrip {
  understood: boolean;
  status: "ready" | "need_more" | "off_topic";
  reply: string;
  message: string | null;
  origin?: PlaceMatch;
  destination?: PlaceMatch;
  departure?: string | null;
  load_lb?: number | null;
  interval_mi?: 10 | 25 | 50 | null;
  missing?: string[];
  notes?: string[];
}

export interface ToolUse {
  label: string;
  trip_id?: string;
}

export interface ChatMessage {
  id: number;
  trip_id: string;
  role: "user" | "assistant";
  text: string;
  tools: ToolUse[];
  created_at: string;
}

export interface TripSnapshot {
  trip_id: string;
  request: PlanRequest;
  result: PlanResponse;
  briefing: string | null;
}

