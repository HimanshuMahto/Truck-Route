# Weather-Aware Truck Routing

A React + Django web app that helps a truck driver choose the safest route based on **weather, load weight and travel time**.

- **Live app:** https://spotter-assessment-3emy.onrender.com
- **Walkthrough (Loom):** _add link here_

The driver enters an origin, destination, departure time and load weight. The app:

1. Generates **3 route options** (OSRM routing API).
2. Samples weather every **10 / 25 / 50 miles** at the truck's **estimated arrival time** at each checkpoint (Open-Meteo hourly forecast).
3. Classifies each checkpoint with the **risk/load rules** from the brief.
4. **Recommends** the best route by: fewest Severe miles → fewest High miles → lowest average risk → shortest travel time.
5. Shows all routes, checkpoints, risk levels, ETAs and route summaries on a **map**.
6. Shows a **weather-risk heatmap** along the trip corridor with a **0–48 hour forecast slider**.

On top of the brief, it also:

7. Finds the **safest time to leave** in the next 24 hours ("When to leave").
8. Writes a short **AI trip briefing** with Gemini that explains the results in plain English. The risk rules stay in charge; the AI only explains them.
9. Lets you **save a trip and share it** as a link.

The core app needs no API keys. The briefing needs a Gemini key, and saved trips use a Postgres database (Supabase). Without them, the rest of the app still works.

| Purpose   | Service | Notes |
|-----------|---------|-------|
| Routing   | [OSRM](https://project-osrm.org/) public server | `OSRM_URL` to self-host |
| Weather   | [Open-Meteo](https://open-meteo.com/) forecast API | hourly wind, rain, showers, snowfall |
| Geocoding | [Photon](https://photon.komoot.io/) (OpenStreetMap) | search-as-you-type |
| Map tiles | OpenStreetMap | via Leaflet |
| Trip briefings | [Gemini](https://ai.google.dev/) via Google AI Studio | optional, `GEMINI_API_KEY` |
| Saved trips | Postgres on [Supabase](https://supabase.com/) | optional, `DATABASE_URL`; falls back to a local SQLite file |

---

## Running locally

Requirements: Python 3.11+ and Node 18+.

Settings are read from `backend/.env` (git-ignored). Copy the keys you need from `.env.example`:

| Setting | Needed for | Where to get it |
|---|---|---|
| `GEMINI_API_KEY` | Trip briefings | Google AI Studio, API Keys |
| `GEMINI_MODEL` | Trip briefings | A model name from AI Studio, for example `gemini-3.5-flash` |
| `DATABASE_URL` | Saved trips | Supabase, Connect, **Session pooler** string (the direct connection is IPv6-only) |

```bash
# Backend (http://127.0.0.1:8000)
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver

# Frontend (http://localhost:5173, proxies /api to the backend)
cd frontend
npm install
npm run dev
```

Tests:

```bash
cd backend && python manage.py test      # 57 tests: risk rules, ranking, ETAs, departure scan, briefing, saved trips (all external calls mocked)
cd frontend && npm run typecheck
```

## Deployment

The `Dockerfile` builds the React app and serves it from Django via WhiteNoise, so the whole app is **one container**.

- **Render:** New → Blueprint → select this repo (`render.yaml` is included), or
- **Any Docker host:** `docker build -t truck-routing . && docker run -p 8000:8000 -e DJANGO_SECRET_KEY=... -e DJANGO_ALLOWED_HOSTS=your.host truck-routing`

The container runs `python manage.py migrate` before starting, so the database table is created on the first deploy. On Render, add `GEMINI_API_KEY`, `GEMINI_MODEL` and `DATABASE_URL` under Environment.

See `.env.example` for all settings.

---

## How it works

```
React (Vite, TypeScript, react-leaflet)
   │  POST /api/plan {origin, destination, departure, load_lb, interval_mi, timezone}
   │  POST /api/trips/<id>/briefing   POST /api/trips/<id>/save   GET /api/trips/<id>
   ▼
Django  routing/views.py           validation, error mapping, trip storage
        routing/models.py          Trip (inputs, result, briefing facts, briefing, saved flag)
        services/osrm.py           3 route options + truck travel times
        services/planner.py        checkpoints, ETAs, scoring, recommendation, departure scan
        services/risk.py           risk & load rules (pure functions)
        services/heatmap.py        corridor grid x 49 hourly frames
        services/weather.py        Open-Meteo client (batched, cached, rate-limited)
        services/briefing.py       Gemini briefing from stored facts
   │
   ├── Postgres (Supabase)        saved trips
   └── Gemini                     briefing text
```

### 1. Routes
OSRM is asked for up to 3 alternatives. It often returns only 1–2, so the backend **synthesizes extra options** by routing through via points offset perpendicular to the origin→destination line (±12%, ±25% of the straight-line distance). A candidate is dropped when:
- ≥80% of it lies within 1 mile of a route we already have (near-duplicate), or
- it is more than 1.6× longer than the shortest route.

The route list marks these as "Alternate found by routing through a detour point".

**Truck travel time:** OSRM's public profile is for cars, so each road segment's speed is capped at **65 mph** (`TRUCK_MAX_SPEED_MPH`).

### 2. Checkpoints and ETAs
Checkpoints are placed at mile 0, then every N miles (10/25/50), plus the destination. A trailing stub shorter than 1 mile is merged into the destination.

ETA at a checkpoint = departure + the cumulative truck travel time of the road segments before it (interpolated inside a segment). The forecast used is the **hour nearest that ETA, at that location**. A checkpoint 300 miles out therefore uses the forecast for ~5 hours after departure, not the current weather.

### 3. Risk rules
Implemented in [`backend/routing/services/risk.py`](backend/routing/services/risk.py) and covered by boundary tests.

| Condition | Low | Moderate | High | Severe | No Travel |
|-----------|-----|----------|------|--------|-----------|
| Wind      | <25 mph | 25–34 | 35–44 | 45–54 | ≥55 mph |
| Rain      | <0.10 in/hr | 0.10–0.25 | 0.25–0.50 | 0.50–1.00 | >1.00 |
| Snow      | <0.5 in/hr | 0.5–1.0 | 1.0–2.0 | 2.0–3.0 | >3.0 |

Load rules: ≥55 mph → No Travel for any load; 45–54 mph + >30,000 lb → No Travel; 35–44 mph + >40,000 lb → Severe.

A checkpoint's level is the **worst** of wind (after load rules), rain and snow. Each checkpoint also lists the reasons (for example "Wind 41 mph with 42,000 lb load: High → Severe").

### 4. Route scoring and recommendation
Each checkpoint "owns" the road closer to it than to its neighbours (half the gap on each side). That gives **miles at each risk level** per route, and an **average risk** as a mile-weighted mean (Low = 0, Moderate = 1, High = 2, Severe = 3, No Travel = 4).

Routes are sorted by:

0. fewest **No Travel** miles *(see assumptions)*
1. fewest **Severe** miles
2. fewest **High** miles
3. lowest **average risk**
4. shortest **travel time**

For each other route, the backend also names the first criterion where the winner was better. This comes back as a sentence (`recommendation`) and as structured rows (`comparisons`). The UI shows the rows on the recommendation sign, for example *"Over B: Shorter travel time: 12h 50m vs 13h 27m"*.

### 5. The interface
The design borrows from US highway signage, since the people using it read road signs all day:
- **Typeface:** Overpass, which is based on Highway Gothic, the lettering on US road signs.
- **Risk colours:** Low is a soft green, Moderate is warning-sign yellow, High is construction orange, Severe is stop-sign red, and No Travel is road-closed black.
- **Shields:** routes are labelled with shields. The recommended route's shield is green, the selected route's is dark and the others are grey.

**Sidebar, top to bottom**
- **Trip form:** From and To (type a place and pick a suggestion, or enter `lat, lon`), Leaving (departure date and time), Load (lb), and Check weather every 10 / 25 / 50 mi.
- **Recommendation sign:** "Take Route A", with drive time, distance and arrival, the worst weather on the way, and one line per other route saying why it lost. If every route has a No Travel stretch, the sign turns black and suggests a later departure or a lighter load.
- **All routes, best first:** one row per route with drive time, distance and arrival, a strip showing miles by risk level, a risk summary (for example "Severe 50 mi, High 75 mi") and the average risk. Click a row to select that route.
- **Checkpoints on the selected route:** mile, arrival time, sustained/gust wind, rain, snow and risk level. Hover a row to see why it got that level.

**Map**
- Every route is drawn in its risk colours along its length. The selected route has a dark outline and full-size checkpoint dots. Click a route or its shield to select it.
- Click a checkpoint dot to see a popup with the truck's arrival time, wind, gusts, rain, snow, risk level and the reasons for that level.
- The key in the top-right corner explains the risk colours.

### 6. Heatmap and the 0–48 h forecast timeline
The timeline along the bottom of the map controls the heatmap. It **always covers 48 hours from departure**, as the brief asks, no matter how long the trip takes. A 13-hour trip still gets a 48-hour timeline.

The timeline controls only the heatmap. It does not change route risk:

| | What it uses | Affected by the slider? |
|---|---|---|
| Route risk, checkpoint colours, recommendation | The forecast at each checkpoint for the hour the truck gets there | No |
| Heatmap | The forecast across the whole corridor at the hour picked on the timeline | Yes |

The hours after arrival are there on purpose:
- **Leaving later:** scrub ahead to see whether a storm on the route has cleared a few hours later.
- **Delays:** loading, breaks and traffic push a real arrival later than planned.

While you scrub, a **truck marker** shows where the truck would be on the selected route at that hour. It disappears once the truck has arrived, because hours after arrival are just the area forecast.

**Why the timeline can start before the departure time:** forecasts come in whole UTC hours, and frame 0 is the UTC hour at or just before departure. In time zones with a half-hour offset, such as India (UTC+5:30), a 12:00 AM departure gives a first frame at 11:30 PM the evening before. Checkpoint risk isn't affected, because each checkpoint uses the forecast hour nearest its own arrival time.

Controls:
- **Play/pause** steps through the hours. Dragging the slider jumps to any hour.
- The **Heatmap** checkbox shows or hides the overlay.
- Labels every 6 hours show the local clock time, with the day added when the date changes. The right-hand side shows the selected time and how many hours after departure it is.

How it's built:
- The backend lays a regular grid over the routes' bounding box and keeps only cells within **40 miles of any route** (the corridor), up to ~400 cells. It fetches 49 hourly frames (+0…+48) and classifies each cell with the same risk and load rules as the checkpoints.
- The browser receives all 49 frames at once, so **scrubbing makes no network requests**. A custom Leaflet canvas layer ([`frontend/src/heatLayer.ts`](frontend/src/heatLayer.ts)) redraws a frame in a few milliseconds. It projects each cell through the map's Mercator projection, smooths with bilinear upsampling, and adds a light blur.

### 7. When to leave
The "When to leave" strip shows one block per departure hour for the next 24 hours, coloured by the worst weather on the best route if you left at that hour.

- Routes don't depend on departure time (OSRM has no traffic), so they are fetched once.
- Each checkpoint's forecast is fetched once for a longer window: the trip length plus 24 hours.
- The same risk rules and ranking then run for each of the 25 departure hours in memory. There are no extra API calls.

The **safest window** is the first run of consecutive hours that match the best hour on No Travel, Severe and High miles, with average risk within 0.1 of it. A green bar above the strip marks it, and a sentence above says when it is. Click any block to re-plan with that departure.

### 8. AI trip briefing (Gemini)
After the routes appear, the browser asks for a briefing. It arrives a few seconds later; on the free tier this can take up to about half a minute.

**The AI explains; it never decides.** The risk levels, the recommendation and the safest window all come from the rules above. Gemini only turns them into a few plain sentences.

How that is enforced:
- When a trip is planned, the server stores a compact set of **facts**: routes, risky stretches with times and causes, comparisons and departure options. Times are in the driver's time zone.
- The briefing request sends only the trip's ID. The server builds the prompt from its own stored facts, so nobody can use the endpoint to send their own text to Gemini.
- Risky stretches are given nearby place names (Photon reverse geocoding) so the briefing can say roughly where.
- The instructions tell Gemini to use only the given facts, never re-rank or question the results, and write 3 to 5 plain sentences.
- Each briefing is generated once and stored with the trip.

Failure handling:
- A 503 ("high demand") or 429 from Gemini is retried once. If it still fails, the UI shows "unavailable right now" with a Try again link. The rest of the app is unaffected.
- Briefings are limited to 30 per IP address per hour (`BRIEFINGS_PER_IP_PER_HOUR`).
- With no `GEMINI_API_KEY`, the briefing section is hidden.

### 9. Saved trips and share links
- Every plan is stored with a random 10-character ID. **Save and copy link** marks it as saved and copies `…/trip/<id>`.
- Opening a link shows the plan, map and briefing **as they were when saved**, with a note of the forecast time. **Re-check with the latest forecast** plans the same trip again with fresh weather. If the saved departure has passed, it uses the next hour.
- There are no accounts: anyone with the link can view the trip. Unsaved plans are deleted after 24 hours (`UNSAVED_TRIP_TTL_HOURS`); saved trips are kept.
- If the database is unreachable, planning still works. Only saving and briefings are switched off.

### Performance notes
- Open-Meteo calls are batched (100 locations per request), limited to 2 concurrent requests with retry/backoff (the API rejects bursts), and cached for 15 minutes.
- Checkpoint weather and the heatmap are fetched in parallel. A typical plan takes ~5 s end to end.
- Route geometry is simplified (Ramer–Douglas–Peucker) before being sent. The map uses Leaflet's canvas renderer.

---

## Assumptions and interpretation

- **Band boundaries:** the brief's ranges share endpoints (for example rain 0.25 appears in both Moderate and High). Bands are lower-inclusive, so a shared endpoint goes to the **higher** level. The explicit `>` on No Travel is kept: rain of exactly 1.00 in/hr is Severe, and snow of exactly 3.0 in/hr is Severe.
- **No Travel outranks Severe:** the brief's first criterion is "fewest Severe miles". A route with No Travel miles is never preferred over one without, so No Travel miles are compared first. Otherwise a route with 10 No Travel miles would beat one with 15 Severe miles.
- **Wind** is sustained 10 m wind speed. Gusts are shown for context but not scored, because the thresholds read as sustained wind.
- **Rain** = Open-Meteo `rain + showers` (liquid, in/hr). **Snow** = `snowfall` (in/hr).
- **Load rules are strict:** "> 30,000 lb" means exactly 30,000 lb does not escalate.
- **Departure** must be within 24 hours in the past and 13 days ahead, which is the forecast range.
- No hours-of-service or rest stops are modelled. ETAs assume continuous driving.
- **Heatmap window:** a fixed 48 hours from the departure hour, independent of trip length (see section 6).
- **When to leave:** the same three routes are compared at every departure hour, because routing doesn't account for traffic.
- **Briefings** may vary in wording between runs, but they only restate the stored facts.

## Project structure

```
backend/
  config/                Django settings & URLs
  routing/
    views.py             /api/health, /api/geocode, /api/plan, /api/trips/...
    models.py            Trip
    migrations/          database schema
    services/            osrm, weather, geocode, risk, planner, heatmap, geo, briefing
    tests/               risk rules, planner/ranking, departure scan, briefing, API and saved-trip tests
frontend/
  src/
    App.tsx              state & layout
    heatLayer.ts         canvas heatmap layer
    risk.ts              risk colours and summaries
    components/          TripForm, PlaceInput, RouteList (sign + route rows), BriefingPanel,
                         DepartureStrip, SharePanel, CheckpointTable, MapView,
                         ForecastControls (timeline), Shield
Dockerfile, render.yaml  single-container deploy
```

## API

`POST /api/plan`

```json
{
  "origin": { "label": "Denver, CO", "lat": 39.7392, "lon": -104.9903 },
  "destination": { "label": "Salt Lake City, UT", "lat": 40.7608, "lon": -111.891 },
  "departure": "2026-11-07T14:00:00Z",
  "load_lb": 42000,
  "interval_mi": 25,
  "timezone": "America/Denver"
}
```

The response contains:
- `routes[]`: summary, `miles_by_level`, `avg_risk`, `rank`, `checkpoints[]` and risk-coloured `segments[]`
- `recommended_id`
- `recommendation`: one sentence
- `comparisons[]`: one entry per other route, `{ route, reason, best, other }`, for example `{ "route": "B", "reason": "shorter travel time", "best": "12h 50m", "other": "13h 27m" }`
- `departure_options`: `hours[25]` (one entry per departure hour, with the best route and its risk) and `best` (`{ start_h, end_h }`, the safest window)
- `heatmap`: `grid`, `cells`, `hours[49]` and `levels[hour][cell]`
- `trip_id`: the stored trip's ID (`null` if the database is unavailable) and `briefing_enabled`

Other endpoints:

| Endpoint | Does |
|---|---|
| `POST /api/trips/<id>/briefing` | Returns `{ briefing, model }`. Generates it on first call, then reuses it. Errors include `retryable`. |
| `POST /api/trips/<id>/save` | Marks the trip as saved so its link works. |
| `GET /api/trips/<id>` | Returns a saved trip: `request`, `result`, `briefing`, `created_at`, `saved_at`. 404 if it was never saved. |
| `GET /api/geocode?q=denver` | Place suggestions. |
| `GET /api/health` | Health check. |
