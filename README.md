# EV Fleet Dispatch Assistant - Bengaluru last-mile prototype

Hybrid system: rule-based feasibility -> hybrid (physics + ML) energy model -> global assignment
(Hungarian) -> low-battery alerts, charging-appointment scheduler and routing of low-battery vehicles to public charging
stations, with a CLI and a small multi-page web app (home, dashboard, deliveries map, stations map).
**All operational data is simulated.**

## Setup
```
pip install -r requirements.txt        # pandas numpy scikit-learn scipy matplotlib pytest flask
```
Keep `EV_fleet_shortlist_2W_3W.csv` in the same folder as `app.py` (path set by `CSV_PATH` in `config.py`).

## Run (single entry point: `app.py`)
```
python app.py run     --vehicles 20 --deliveries 30 --seed 42 --temp 30   # full pipeline + CSVs (add --verbose, --no-plot, --outdir)
python app.py summary --vehicles 10 --deliveries 6                        # parameters + selected vehicle per delivery
python app.py serve   --port 5000                                         # web app at http://127.0.0.1:5000 (opens on the home page)
python app.py export  --vehicles 20 --deliveries 6                        # standalone dashboard.html snapshot (no server)
python app.py compare --vehicles 20 --deliveries 30 --seeds 20 [--png]    # manual dispatcher vs optimised: charts + CSVs
```
Defaults: `run` 20 vehicles / 30 deliveries, `summary` 10 / 6, `export` 20 / 6; seed 42; temperature 30 C.

**Outputs of `run`** (folder `output/`): `assignments.csv`, `unassigned.csv`, `alerts.csv`, `appointments.csv`,
`feasibility_log.csv` (every vehicle x delivery pair with its rejection reason), `station_assignments.csv`
(low-battery vehicles -> public charging station), `fleet.csv`, `deliveries.csv`,
`soc_before_after.png` (only with `--plot`).
**Web pages** (all served by `serve`; the nav bar highlights the current page):
| Page | Content |
|---|---|
| `home.html` | landing page, opens at `/` |
| `index.html` | dashboard: scenario inputs, assignments, alerts, charging, manual-vs-optimised comparison |
| `map.html` | Bengaluru map of depots and drop locations with one card per delivery; **Route** draws depot -> drop |
| `station.html` | public charging stations map plus cards for **low-battery vehicles that were not dispatched**; **Route** draws the path from the vehicle to its assigned nearest station with a free port |

The Dashboard passes the scenario (`vehicles`, `deliveries`, `seed`, `temp`) to the Deliveries and Stations pages in the URL query string.
Road geometry for Route buttons comes from public OSRM servers (`routing.js` tries the OSRM demo server, then routing.openstreetmap.de, 12 s each);
if none can be reached a dashed straight line is drawn and the route strip says so (the browser console shows which server failed).
Vehicle photos are read from `img/<model-slug>.png` and `img/<model-slug>-sm.png` (see `vehicles.js`).

**API:** `serve` exposes `GET /api/dispatch` (vehicles, deliveries, seed, temp; the result includes a `stations` block with the station list,
simulated free ports, the low-battery plan and a summary), `GET /api/locations` (depots and drop locations), `GET /api/compare`
and `POST /api/dispatch/send`.
The Dispatch button calls `trigger_dispatch_command()` in `app.py`, which currently only appends the command to
`output/dispatch_log.jsonl`; replace its body with a real integration (MQTT, REST, SMS, ...).
The dashboard also has a **Manual dispatcher vs optimised** section (Compare button, `GET /api/compare`) showing three matplotlib bar-chart figures (metrics, charging by hour, per-vehicle SoC) embedded in the page as inline SVG - no image files - plus a metrics table.
`export` bakes a scenario and a 5-scenario comparison into `dashboard.html`, which opens without a server and has no Dispatch button.

## Files
| File | Role |
|---|---|
| `app.py` | CLI entry point (`run`, `summary`, `serve`, `export`), Flask server, plotting |
| `config.py` | every weight, margin, threshold, depot/location and placeholder assumption |
| `simulate.py` | geometry helpers, CSV catalog loader (with placeholders), synthetic fleet and deliveries |
| `dispatch.py` | feasibility filter, assignment scoring + Hungarian solver, `run_scenario()` used by the dashboard |
| `energy_model.py` | physics baseline + gradient-boosting residual; `get_model()` returns a cached, fitted model |
| `charging.py` | low-battery alerts, priority score, charging-appointment scheduler (depot chargers) |
| `stations.py` | 38 public charging stations, simulated port availability, low-battery vehicle -> nearest free station assignment |
| `manual_baseline.py` | simulated manual fleet manager (nearest-vehicle assignment, plug-in at shift end) used as the "before" |
| `compare.py` | runs manual vs optimised on identical scenarios, writes `compare_*.png` / `compare_*.csv` |
| `index.html` | dashboard front end (live via `serve`, or embedded snapshot via `export`) |
| `home.html`, `style.css` | landing page and its stylesheet |
| `map.html`, `map.js`, `map.css` | deliveries map with Route buttons |
| `station.html`, `station.js`, `station.css` | stations map with low-battery vehicle cards and Route buttons |
| `vehicles.js` | helper that builds vehicle photo tags from the model name |
| `routing.js` | shared road-routing helper (public OSRM servers with fallback) used by `map.js` and `station.js` |
| `img/`, `logo.png` | vehicle photos and logo |
| `requirements.txt` | Python dependencies |

## Data provenance
**From the CSV (real shortlist data):** model names, vehicle class, battery_kwh, energy_kwh_per_100km,
stated range, max_speed_kmh (7 of 8 models), compatible charger strings.

**Placeholder assumptions (CSV columns are empty; set in `config.PLACEHOLDER_SPECS`, warning printed by `run`):**
payload_kg / cargo_volume_l: e-2W 15 kg / 40 L; Treo Yaari 550 kg / 1500 L; E-ALFA 450 kg / 1400 L; Ape E-City 500 kg / 1500 L.
Missing max_speed (Treo Yaari SFT): default 50 km/h.

**Simulated (nothing real):** vehicle SoC (normal 55 +/- 25, clipped 8-100), SoH (80-100), status mix
(70% available, 12% on route, 10% charging, 8% maintenance), vehicle locations (jitter around 3 Bengaluru depots:
Whitefield, Electronic City, Yeshwanthpur), shift ends (17:00-21:30), current load; deliveries (pickup at a depot, drop at one of
6 fixed locations: Koramangala, Indiranagar, Jayanagar, MG Road, Malleshwaram, HSR Layout; weights, volumes, windows,
express flag, route gradient); **public-station port availability** (each port free with probability `STATION_FREE_PORT_PROB`, reproducible via the seed);
ambient temperature (default 30 C); simulated "now" 09:00 (`SIM_START`); the 4 chargers,
their tariffs and peak/off-peak hours.
The ML energy model is trained on **synthetic** data generated from the physics model plus gradient/SoH/stop-go effects and noise,
so its MAE/R2 measure recovery of that synthetic world, not real-world accuracy.

## Assumptions and design decisions
1. Range safety factor 0.8: range x0.8, consumption /0.8 (battery capacity itself is not reduced).
2. Usable kWh = battery_kwh x SoH/100; SoC is a percentage of that usable capacity.
3. Road distance = haversine x 1.3. Trip = deadhead (vehicle -> pickup) + delivery leg; return leg to nearest depot is checked separately.
4. Average speed: 25 km/h (e-2W), 20 km/h (e-3W), capped by max speed; +10 min service time per delivery.
5. Feasibility rules (first failing rule is the reported reason, all failing codes are logged): status, payload, volume,
   energy x (1+20%) <= usable kWh, >= 15% SoC after trip, return leg affordable (with the same 20% margin), time window, shift end.
6. Energy baseline = kWh/100km / 100 / safety x load factor (+35% at full payload) x U-shaped speed factor (optimum 30 km/h)
   x temperature factor (+0.8%/C below 22 C, +0.5%/C above 32 C).
   Final = baseline + GradientBoosting residual (features: load, load fraction, distance, speed, gradient, temperature, SoH, baseline),
   floored at 50% of baseline. Deadhead and return legs use gradient 0.
7. Assignment cost = weighted sum of 5 normalised components (battery left 0.30, load fit 0.25, energy cost 0.15, wear 0.15, slack 0.15).
   Express deliveries get a 1.5x slack weight and a cost bonus. One delivery per vehicle per run (no multi-stop batching),
   so with few available vehicles many deliveries are queued. Infeasible pairs cost 1e6 and are dropped.
8. Alerts consider only `available` vehicles, evaluated after assignment (assigned vehicles are assumed back at the nearest depot with
   reduced SoC). on_route / charging / maintenance vehicles are ignored; vehicles already charging do not occupy chargers.
9. Trigger CANNOT_COVER_PENDING = a queued delivery is feasible at 100% SoC but blocked now only by battery rules.
   "Pending load" sums all such deliveries (each is a separate possible job, so the sum is an upper bound on what a vehicle could serve).
10. Priority = 0.4 x load + 0.2 x distance + 0.4 x SLA urgency (+ 0.05 x low-SoC tie-breaker, an addition so that
    low-SoC vehicles with no pending jobs are still ranked).
11. Charging: target 90% SoC; time = kWh / min(charger kW, vehicle max kW: 3.3 e-2W, 10 e-3W); no charging losses; no travel time to the
    charger; 15-min grid, 5-min buffer between sessions, 36 h planning horizon; tariffs (INR/kWh) 8.5 AC 3.3 kW (x2), 10 AC 7.4 kW,
    14 DC 15 kW, x1.25 at 18-22h, x0.75 at 22-06h.
    Deadline: earliest reachable pending delivery -> else critical SoC (<15%) within 3 h -> else 07:00 next day. Cheapest slot meeting the deadline wins;
    if none does, the earliest-finishing slot is used and flagged "DEADLINE AT RISK".
12. Charger compatibility: connector names parsed from `compatible_chargers_per_report` and matched to charger connector type
    (e-2W: Bharat AC001, LEV AC; e-3W: Bharat AC001, Bharat DC001, Type-II AC).
13. Manual baseline (`manual_baseline.py`, parameters in `config.py`): deliveries handled express first, each to the nearest available
    vehicle whose (noisy) SoC reading is >= 30% and that fits the load; 15% of picks are random. The manager does not compute trip energy,
    so a pick can fail; outcomes are judged with the same feasibility rules (ok / late / battery_fail). Vehicles below 60% SoC are plugged in
    at shift end (immediately below 20%), first-come-first-served, ignoring tariffs. This is a plausible rule-based imitation, not measured
    manager behaviour.
14. Public-station routing (`stations.py`, parameters in `config.py`): stations come from OpenStreetMap (name, operator, position); `power_kw` (22) and,
    for most, `ports` are placeholder assumptions (`is_assumed` flag), and free ports are simulated (assumption 2 above applies: no live feed).
    Candidates are vehicles that are `available`, were **not dispatched**, and have SoC below `LOW_SOC_THRESHOLD_PCT` (30%).
    They are handled in alert-priority order; each goes to the nearest station (road km = haversine x 1.3) that still has a free port and is within
    range (`energy to station x STATION_REACH_MARGIN <= usable kWh now`, empty-load consumption). Each assignment reserves one port, so later vehicles
    see fewer free ports. Charge to 90% SoC at min(station kW, vehicle max kW), priced at `STATION_TARIFF_INR_PER_KWH` x the peak/off-peak multiplier
    at arrival time. Vehicles with no reachable free station are listed as unassigned with the reason. This is separate from the depot charger
    schedule (assumption 11), which still covers every flagged vehicle.
