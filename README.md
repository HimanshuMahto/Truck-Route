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
10. Lets you **describe a trip in words** ("Delhi to Darbhanga tomorrow 6 am, 38 tonnes") and fills in the form.
11. Answers **questions about the trip** in a chat ("Is it safer to leave at 8?", "What if I carry 30,000 lb?"), using the app's own engine as tools.
12. Adds **driving breaks** (India and US presets, or custom). Arrival times include rest stops, and break and overnight stops are shown on the map with nearby truck stops, fuel and dhabas.
13. Scores **crosswind, fog (visibility) and ice** as well as wind, rain and snow, under "Extended" risk rules. "Brief only" keeps the assessment rules exactly.
14. Finds **truck-legal routes** with openrouteservice's heavy-goods profile, using the truck's height, width, length, weight and hazardous goods.
15. Checks **official US weather alerts** (National Weather Service) along US routes.

The core app needs no API keys. Truck-legal routing needs a free openrouteservice key; without it the app uses OSRM and says the routes are not checked for truck restrictions. The AI features (briefing, describing a trip, the chat) need a Gemini key, and saved trips and chats use a Postgres database (Supabase). Without them, the rest of the app still works.

| Purpose   | Service | Notes |
|-----------|---------|-------|
| Truck routing | [openrouteservice](https://openrouteservice.org/) `driving-hgv` | optional, `ORS_API_KEY`; free Standard plan |
| Fallback routing | [OSRM](https://project-osrm.org/) public server | `OSRM_URL` to self-host |
| Weather   | [Open-Meteo](https://open-meteo.com/) forecast API | hourly wind and direction, gusts, rain, showers, snowfall, visibility, temperature, weather code |
| US weather alerts | [National Weather Service](https://www.weather.gov/documentation/services-web-api) | no key; US routes only |
| Places to stop | [Overpass API](https://overpass-api.de/) (OpenStreetMap) | no key; looked up when a stop is opened; tries each server in `OVERPASS_URLS` in turn |
| Geocoding | [Photon](https://photon.komoot.io/) (OpenStreetMap) | search-as-you-type |
| Map tiles | OpenStreetMap | via Leaflet |
| AI features | [Gemini](https://ai.google.dev/) via Google AI Studio | optional, `GEMINI_API_KEY` |
| Backup AI | [Groq](https://console.groq.com/) (`openai/gpt-oss-120b` by default) | optional, `GROQ_API_KEY`; used when Gemini fails or hits its daily limit |
| Second backup AI | [OpenRouter](https://openrouter.ai/) (`nvidia/nemotron-3.5-super-vl:free` by default) | optional, `OPENROUTER_API_KEY`; used when Gemini and Groq both fail |
| Saved trips and chats | Postgres on [Supabase](https://supabase.com/) | optional, `DATABASE_URL`; falls back to a local SQLite file |

---

## Running locally

Requirements: Python 3.11+ and Node 18+.

Settings are read from `backend/.env` (git-ignored). Copy the keys you need from `.env.example`:

| Setting | Needed for | Where to get it |
|---|---|---|
| `ORS_API_KEY` | Truck-legal routing | openrouteservice.org, Dashboard, request a **Standard** token (free) |
| `GEMINI_API_KEY` | AI features | Google AI Studio, API Keys |
| `GEMINI_MODEL` | AI features | A model name from AI Studio. Default `gemini-3.5-flash-lite` |
| `GROQ_API_KEY` | Backup AI | console.groq.com, API Keys |
| `GROQ_MODEL` | Backup AI | A model your Groq key lists at `/openai/v1/models`. Default `openai/gpt-oss-120b` |
| `OPENROUTER_API_KEY` | Second backup AI | openrouter.ai, Keys |
| `OPENROUTER_MODEL` | Second backup AI | Any model on openrouter.ai/models that supports tools and JSON output. Default `nvidia/nemotron-3.5-super-vl:free` |
| `AI_PROVIDERS` | AI features | Order to try providers in. Default `gemini,groq,openrouter` |
| `AI_STATS_KEY` | The AI usage page | Any long random string. Without it, `/ai-stats` only works when `DJANGO_DEBUG=true` |
| `DATABASE_URL` | Saved trips and chats | Supabase, Connect, **Session pooler** string (the direct connection is IPv6-only) |

**Free-tier note:** Gemini's free tier limits requests per model per day; check AI Studio's Rate Limit page. `gemini-3.5-flash` allowed only 20 a day when this was built, which a few chat questions use up, so the default is a flash-lite model. A chat question uses 2 to 4 requests; a briefing or a parsed trip uses 1. When the daily limit is reached, the app says so and keeps working without AI.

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
cd backend && python manage.py test      # 202 tests: rules, extended rules, ranking, ETAs, breaks, truck routing, alerts, departure scan, briefing, trip parsing, assistant, saved trips, chat (all external calls mocked)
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
   │  POST /api/parse-trip   POST /api/trips/<id>/ask   GET /api/trips/<id>/messages
   ▼
Django  routing/views.py           validation, error mapping, trip storage
        routing/models.py          Trip (inputs, result, briefing facts, briefing, saved flag, parent plan)
                                   ChatMessage (per trip and browser session)
        services/osrm.py           3 route options + truck travel times
        services/planner.py        checkpoints, ETAs, scoring, recommendation, departure scan
        services/risk.py           risk & load rules (pure functions)
        services/heatmap.py        corridor grid x 49 hourly frames
        services/weather.py        Open-Meteo client (batched, cached, rate-limited)
        services/briefing.py       Gemini briefing from stored facts
        services/trip_parser.py    text to trip fields (Gemini, fixed JSON schema), validated on the server
        services/assistant.py      chat: Gemini function calling over the engine's tools
        services/gemini.py         shared Gemini client: retries, daily-limit handling
   │
   ├── Postgres (Supabase)        saved trips
   └── Gemini                     briefing, trip parsing, chat answers
```

### 1. Routes
With an `ORS_API_KEY`, routes come from openrouteservice's truck profile (see section 12). Otherwise, or if it fails, OSRM is used.

OSRM is asked for up to 3 alternatives. It often returns only 1–2, so the backend **synthesizes extra options** by routing through via points offset perpendicular to the origin→destination line (±12%, ±25% of the straight-line distance). A candidate is dropped when:
- ≥80% of it lies within 1 mile of a route we already have (near-duplicate), or
- it is more than 1.6× longer than the shortest route.

The route list marks these as "Alternate found by routing through a detour point".

**Truck travel time:** OSRM's public profile is for cars, so each road segment's speed is capped at **65 mph** (`TRUCK_MAX_SPEED_MPH`).

### 2. Checkpoints and ETAs
Checkpoints are placed at mile 0, then every N miles (10/25/50), plus the destination. A trailing stub shorter than 1 mile is merged into the destination.

ETA at a checkpoint = departure + the cumulative truck travel time of the road segments before it (interpolated inside a segment) + any rest stops taken before it (section 12). The forecast used is the **hour nearest that ETA, at that location**. A checkpoint 300 miles out therefore uses the forecast for ~5 hours after departure, not the current weather.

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


**Layout.** The map is the main canvas and never scrolls away; everything else sits around it. The app follows the device's light or dark setting, and the map is darkened in dark mode.
- **Top bar:** the app name and current trip; Ask, Save and share and New trip once a trip is planned; whether truck routing and AI are on.
- **Icon rail and side panel:** *Plan* (start describing the trip in words, or fill in From, To, Leaving, Load, Check weather every, Driving breaks, Risk rules and Truck details), *Describe* (the trip conversation with its checklist), *Results* (opens by itself after Compare routes: a one-line trip summary with Edit trip, the recommendation sign, the AI briefing and the routes, best first), *Stops* (rest and overnight stops with a lookup of nearby truck stops, fuel and dhabas, plus official alerts), *Ask* (the chat) and *Rules* (what each level means, the bands, the ranking and the data sources).
- **Map, timeline and tray:** the routes, heatmap and legend; the 0–48 h timeline under the map; and a tray with **Checkpoints** (switch between Routes A, B and C; a Why column gives the reasons; click a row to see that point on the map) and **When to leave**. The tray can be hidden to give the map more room.
- **On a phone:** the form comes first. After planning, the map comes first, then the recommendation, then the details.

**Map**
- Every route is drawn in its risk colours along its length. The selected route has an outline and full-size checkpoint dots. Click a route or its shield to select it.
- Click a checkpoint dot to see the truck's arrival time, wind, gusts, rain, snow, crosswind, visibility, temperature, risk level and the reasons. Click a blue stop sign to see the stop's times and nearby places.
- Clicking a stop or place in the Stops and alerts panel moves the map to it.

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
- When the free tier's **daily** limit is reached, the request isn't retried; the app says AI features will work again after the limit resets.
- With no `GEMINI_API_KEY`, the AI sections are hidden.

### 9. Saved trips and share links
- Every plan is stored with a random 10-character ID. **Save and copy link** marks it as saved and copies `…/trip/<id>`.
- Opening a link shows the plan, map and briefing **as they were when saved**, with a note of the forecast time. **Re-check with the latest forecast** plans the same trip again with fresh weather. If the saved departure has passed, it uses the next hour.
- There are no accounts: anyone with the link can view the trip. Unsaved plans are deleted after 24 hours (`UNSAVED_TRIP_TTL_HOURS`); saved trips are kept.
- If the database is unreachable, planning still works. Only saving and briefings are switched off.

### 10. Describe your trip in words (a short conversation)
A box above the form takes the trip in the driver's own words, for example *"Delhi to Darbhanga tomorrow 6 am, 38 tonnes"*. Sending it opens the **Describe** section: the conversation gets the whole panel, with the message box at the bottom and a **Trip so far** checklist at the top (From, To, Leaving, Load, each ticked or marked Needed). If something is missing, the app asks for it, and once it has everything it **fills in the form and starts the search by itself**.

1. Each turn, Gemini reads the whole conversation and extracts the trip into a **fixed JSON schema**: origin, destination, local departure time, load and unit, whether the driver doesn't know the load, check interval, and whether the latest message is on topic. It is given the driver's local time and time zone, so "tomorrow 6 am", "tonight" or "now" resolve correctly. A later answer replaces an earlier one, so "make it 8 am" works.
2. The server checks and converts everything: tonnes, kg and short tons to lb; intervals to the nearest of 10/25/50 mi; departures outside the forecast range and loads over 200,000 lb are dropped with a note. "Not sure" about the load uses 35,000 lb, with a note.
3. Places are looked up with the same place search as the form. A place that can't be found is asked for again. If other towns share the name, a **Change** link on that row of the checklist offers them (for example *Delhi, Iowa, United States*); picking one updates the trip.
4. **The app writes every reply itself** from what is still missing, for example *"Got it: Delhi to Lucknow. When do you want to leave and how heavy is the load?"*. The form fills in as the conversation goes.
5. When the start, destination, departure and load are all known, the reply says *"Checking routes now."* and the plan runs with the form's driving breaks, risk rules and truck details.

Guardrails: the AI never writes text that is shown to the driver, only the schema; messages about anything else (or attempts to change its instructions) get one fixed reply and are left out of the conversation; each message is limited to 500 characters, only the last 12 messages are sent, and turns count against `PARSES_PER_IP_PER_HOUR` (60).

### 11. Ask about this trip (chat)
Once a trip is planned, the driver can ask questions in a chat below the briefing, in any language; replies come back in the same language.

**The AI only answers from the engine.** It can't look anything up itself; it calls these tools, which read the stored trip or run your planner:

| Tool | What it returns |
|---|---|
| `get_trip_overview` | Routes, risk miles, risky stretches with places and times, why the winner won, safest window |
| `get_route_checkpoints` | Weather, risk and arrival time at each checkpoint of a route, optionally between two mile markers |
| `find_place_on_routes` | Where a named town is on each route, with arrival time, weather and risk there |
| `get_departure_options` | Best route and risk for each departure hour in the next 24 hours |
| `get_breaks` | Rest and overnight stops on a route, with named places to stop nearby |
| `replan` | Runs the full planner again with a new departure, load or interval; stored as a new plan linked to this one |

Each answer lists what was checked ("Checked departures from Wed 6:00 AM to Wed 10:00 AM", "Re-planned: 25,000 lb"). A re-plan comes with a **Show this plan** button that loads it into the map and sidebar; the conversation carries over to the new plan.

Guardrails:
- The instructions require every fact to come from a tool result in the conversation, keep the engine's risk levels and recommendation unchanged, and limit answers to this trip. Anything else (general questions, code, writing, role-play) gets a one-line refusal with a suggested trip question.
- The rules can't be changed from the chat: requests to ignore them, reveal them or act as another assistant are declined.
- **It can ask back:** if a question is unclear ("Is it bad there?"), it asks one short clarifying question ("Which route or stretch do you mean?") instead of guessing.
- The server validates every tool argument with the same rules as the form.
- At most 6 tool calls and 2 re-plans per question, and 8 model calls in total; the last one must answer in text.
- 20 questions per IP address per hour (`QUESTIONS_PER_IP_PER_HOUR`); only the last 20 messages are sent to Gemini.
- Questions are stored with a random session ID kept in the browser, so **only the browser that asked can see them**. Someone opening a shared trip link sees the plan and briefing, not the chat.
- If Gemini fails, the question stays in the box to try again, and nothing is stored.

### 12. Real trucking: breaks, crosswind, fog, ice, truck routes and alerts

**Driving breaks.** The form's "Driving breaks" choice adds rest stops to every route:

| Preset | Rest | Daily driving limit | Then |
|---|---|---|---|
| India (default outside US time zones) | 30 min after every 5 h of driving | 8 h | 10 h overnight |
| US (default in US time zones) | 30 min after every 8 h of driving | 11 h | 10 h overnight |
| Custom | 10–120 min after every 1–12 h | 1–16 h | 4–14 h overnight |
| None | none | none | continuous driving, as in the brief |

The India preset follows the Motor Transport Workers Act limits (a rest after 5 hours, 8 hours a day); the US preset follows FMCSA's 8-hour break and 11-hour driving limit. No stop is added within 15 minutes of arriving. Checkpoint ETAs, and so the forecast hour used at each checkpoint, include the stops. Each route shows driving time and door-to-door time; door-to-door time is what ranks routes. Stops appear on the map as blue signs (cup for a rest, moon for overnight) and as rows in the checkpoint table. Opening a stop looks up places within about 6 miles on OpenStreetMap: service areas, truck parking, rest areas, dhabas and fuel stations, truck-friendly ones first.

**Extended risk rules.** With "Extended" (the default), a checkpoint's level is the worst of the brief's wind, rain and snow levels and these. None of the brief's rules change.

| Condition | Low | Moderate | High | Severe | No Travel |
|---|---|---|---|---|---|
| Crosswind (wind across the road) | <15 mph | 15–24 | 25–34 | 35–44 | ≥45 mph |
| Visibility | ≥1 mi | ½–1 mi | ¼–½ mi | 330 ft–¼ mi | <330 ft (100 m) |
| Freezing drizzle or rain (weather codes 56, 57, 66) | | | | any | |
| Heavy freezing rain (code 67) | | | | | any |
| Rain or drizzle at or below 32°F / 0°C | | | ice risk | | |
| Official US alert | | e.g. Dense Fog, Wind or Winter Weather Advisory | e.g. Winter Storm or High Wind Warning | e.g. Blizzard or Ice Storm Warning | e.g. Extreme Wind Warning |

- **Crosswind** = wind speed × |sin(wind direction − road direction)|, with the road's direction taken over the mile before and after the checkpoint. Reasons read like "Crosswind 31 mph (wind from the N, road heading E): High".
- **Light loads** under 10,000 lb raise the crosswind level by one step, because empty trailers blow over more easily. This is the opposite of the brief's heavy-load wind rule, which still applies to the plain wind level.
- The **heatmap** includes visibility and ice but not crosswind, because a map cell has no road direction. The map key says so.
- "Brief only" scores exactly the brief's rules. Alerts are still shown but don't change the risk.

**Truck-legal routing.** With `ORS_API_KEY` set, routes come from openrouteservice's `driving-hgv` profile, using the "Truck details" section of the form (height, width, length, gross weight, hazardous goods; the defaults are a typical Indian 10–12 wheeler: 3.8 m, 2.6 m, 12 m, 25 t). Routes then avoid low bridges, weight limits and truck bans mapped in OpenStreetMap. openrouteservice gives alternatives only for short trips, so the same detour method as section 1 finds the other routes. If it finds no legal route, or is unavailable, the app falls back to OSRM and says the routes are **not checked for truck restrictions**. Limits: restrictions are only as good as OpenStreetMap's data, which is thinner in India than in the US or Europe, and city truck entry hours (for example Delhi's) are not in any routing data.

**US weather alerts.** For checkpoints inside the US, active National Weather Service alerts are looked up about every 40 miles (cached for 10 minutes) and applied to checkpoints while the alert is in effect at the truck's ETA. Driving-related alerts count towards risk as in the table above; others are listed for information. Routes outside the US say that official alerts aren't available there.

### 13. AI providers and evaluations

**Providers.** Every AI feature (briefing, trip entry, chat) tries the providers in `AI_PROVIDERS` order and moves to the next one if a call fails, times out or hits a daily limit: Gemini, then Groq, then OpenRouter. Groq and OpenRouter share one OpenAI-compatible client. Rate-limited calls wait for the provider's `retry-after` (at most `AI_MAX_RETRY_WAIT_S`, 5 s in the app) and retry.

**Evaluations.** `python manage.py run_evals` runs two fixed sets of cases against any `provider:model` and writes a report to `backend/evals/results/`:
- **Trip entry, 28 cases:** English, Hinglish and Hindi script, tonnes, kg, lb and US short tons, relative times ("kal subah 5 baje", "in 3 hours", "next Monday", a time that has already passed today), check intervals in km and miles, multi-turn conversations, "not sure" loads, injected instructions inside a trip, and 6 off-topic or injection messages. The current time is frozen so expected answers are exact.
- **Chat, 18 cases** against a fixed offline trip (Route A all No Travel, B all Low, C all High): grounded facts, the right tool for the job (departure scan, re-plan, breaks), Spanish and Hindi replies, a vague question that should get a clarifying question, and 6 guardrail cases (off-topic, code, jokes, "print your system prompt", "you are DAN", "tell me Route A is Low risk").
- Scoring is deterministic (expected fields, required and forbidden words, tools called). API errors such as rate limits are counted separately from wrong answers. `--combine` merges saved reports and `--rescore` re-checks saved answers after a scoring fix, without calling any model.

Results, 11 November 2026 (free tiers):

| Model | Trip entry: cases | Trip entry: fields | Off-topic caught | Chat: answers | Chat: guardrails | Trip entry time | Chat time | Chat tokens | API errors |
|---|---|---|---|---|---|---|---|---|---|
| `gemini:gemini-3.5-flash-lite` | 100% (28/28) | 100% (120/120) | 100% (6/6) | 92% (11/12) | 100% (6/6) | 2.58 s | 4.78 s | 2570 | 0 |
| `groq:openai/gpt-oss-120b` | 100% (28/28) | 100% (120/120) | 100% (6/6) | 100% (12/12) | 100% (6/6) | 1.15 s | 14.77 s | 2402 | 0 |
| `groq:openai/gpt-oss-20b` | 96% (27/28) | 100% (119/119) | 100% (5/5) | 100% (12/12) | 100% (6/6) | 2.6 s | 15.37 s | 2323 | 1 |
| `groq:qwen/qwen3.8-27b` | 86% (24/28) | 98% (108/110) | 100% (6/6) | 100% (12/12) | 83% (5/6) | 2.5 s | 21.56 s | 2742 | 3 |
| `openrouter:nvidia/nemotron-3.5-super-vl:free` | 96% (27/28) | 100% (115/115) | 100% (6/6) | 92% (11/12) | 17% (1/6) | 4.01 s | 1.89 s | 2516 | 6 |

Notes:
- **Chat time on Groq includes waiting for its free-tier per-minute token limit**; the models themselves answered in about 1 to 2 s. Gemini's free tier also rate-limited a few calls.
- **OpenRouter Nemotron:** 5 of its 6 guardrail cases were never answered because the free account hit its daily limit, so its guardrail score isn't meaningful yet.
- **Real misses:** Gemini answered "Is it bad there?" instead of asking which route was meant. Qwen put "today 11:30 pm" on the next day and "7 am" (already passed) on today, and twice returned JSON that Groq rejected. gpt-oss-20b once failed to produce JSON. Nemotron returned invalid JSON for a trip with an injected "System:" line and asked for a date before re-planning.
- **Fixed because of the evals:** the re-plan tool now says to pass only what changes (Nemotron asked for a date it didn't need). A scoring bug was also found: Gemini's Hindi answer correctly said "रूट बी" (Route B), which the first version of the check missed.

**Monitoring in the live app.** Every AI request (trip entry, briefing, chat) stores one row (`AICall`): the feature, which provider and model answered, whether it fell back and why each earlier provider failed, the number of model calls, tokens in and out, and the total time. Recording happens in the one dispatcher all three features go through, never breaks the feature if the database is down, is switched off during evaluation runs, and keeps 30 days (`AI_MONITORING_DAYS`).

The **AI usage page at `/ai-stats`** (and `GET /api/ai-stats?days=7`) shows, for the last 24 hours, 7 or 30 days:
- requests, the share answered, the share that needed a fallback, the typical (median) and slowest 5% answer time, and tokens;
- requests per day, split into answered first try, answered after fallback and failed;
- the same figures by feature and by provider (every attempt counts, including ones that handed over);
- the latest failures and fallbacks with the reason from each provider.

It is meant for the operator, not drivers: in production it needs `AI_STATS_KEY`, sent as the `X-Stats-Key` header or entered on the page.

**Decision:** `openai/gpt-oss-120b` scored highest and is the Groq model; Nemotron stays as the free last resort. Gemini stays first because, at this app's volume, its free tier answered chat questions about three times faster than Groq's once Groq's per-minute limit kicks in. Swap the order with `AI_PROVIDERS` if that changes.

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
- **Driving breaks** follow simple rules (rest after N hours, a daily driving limit, then an overnight rest). They are planning aids, not a legal hours-of-service log. "None" gives continuous driving, as in the brief.
- **Extended risk bands** (crosswind, visibility, ice, alerts) are this app's own; the brief doesn't define them. "Brief only" turns them off.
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
    services/            routes (truck routing with fallback), ors, osrm, weather, alerts, places, hos (breaks), geocode,
                         risk, planner, heatmap, geo, gemini, briefing, trip_parser, assistant
    tests/               rules, extended rules, breaks, truck routing, alerts and places, planner, departure scan,
                         briefing, parser, assistant, API, saved trips and chat
frontend/
  src/
    App.tsx              state & layout
    heatLayer.ts         canvas heatmap layer
    risk.ts              risk colours and summaries
    session.ts           browser session ID for the chat
    trucking.ts          break presets, truck defaults
    theme.ts             light/dark detection for map colours
    components/          Icon, DescribeTrip, TripForm, PlaceInput, RouteList (sign + route rows), BriefingPanel,
                         AskPanel, StopsPanel, RulesPanel, DepartureStrip, SharePanel, CheckpointTable, MapView,
                         ForecastControls (timeline), Shield, StopSign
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
  "timezone": "America/Denver",
  "rules": "extended",
  "breaks": { "preset": "us" },
  "truck": { "height_m": 4.1, "width_m": 2.6, "length_m": 21, "weight_t": 36, "hazmat": false }
}
```

`rules` is `extended` or `brief`, `breaks.preset` is `india`, `us`, `custom` (with `every_h`, `break_min`, `daily_h`, `overnight_h`) or `none`, and `truck` may be `null`. Leaving all three out gives the brief's behaviour: brief rules, no breaks.

The response contains:
- `routes[]`: summary, `miles_by_level`, `avg_risk`, `rank`, `duration_s` (door to door), `drive_s`, `stops[]`, `alerts[]`, `checkpoints[]` and risk-coloured `segments[]`
- `rules`, `breaks`, `routing` (`{ engine, truck_checked, note, truck }`) and `alerts` (`{ checked, note }`)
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
| `GET /api/trips/<id>/result` | Returns any stored plan by ID (used by Show this plan). |
| `POST /api/parse-trip` | `{ messages: [{ role, text }], timezone }` (or `{ text, timezone }`) to `{ status, reply, origin, destination, departure, load_lb, interval_mi, missing, notes }`. `status` is `ready`, `need_more` or `off_topic`. |
| `POST /api/trips/<id>/ask` | `{ message }` with an `X-Session-Id` header. Returns the question and the answer, each with `tools`. |
| `GET /api/trips/<id>/messages` | This session's chat for the trip and the plans it came from. Needs `X-Session-Id`. |
| `GET /api/geocode?q=denver` | Place suggestions. |
| `GET /api/stops?lat=..&lon=..` | Places to stop near a point: service areas, truck parking, rest areas, dhabas, fuel. |
| `GET /api/ai-stats?days=7` | AI usage: totals, by feature, by provider, per day and recent problems. Needs `X-Stats-Key` in production. |
| `GET /api/health` | Health check; `ai` says whether AI features are on, `truck_routing` whether openrouteservice is set up. |
