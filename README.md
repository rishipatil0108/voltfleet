# EV Fleet Dispatch Assistant - Pune last-mile prototype

Hybrid system: rule-based feasibility -> hybrid (physics + ML) energy model -> global assignment
(Hungarian) -> low-battery alerts and charging-appointment scheduler. **All operational data is simulated.**

## Run
```
pip install pandas numpy scikit-learn scipy matplotlib pytest
python main.py --vehicles 20 --deliveries 30 --seed 42      # add --temp 38, --verbose, --no-plot, --outdir
python -m pytest -q
```
Keep `EV_fleet_shortlist_2W_3W.csv` next to `main.py` (or pass `--csv`).
Outputs (folder `output/`): `assignments.csv`, `unassigned.csv`, `alerts.csv`, `appointments.csv`,
`feasibility_log.csv` (every vehicle x delivery pair with its rejection reason), `fleet.csv`, `deliveries.csv`,
`soc_before_after.png`.

## Modules
`config.py` (all weights, margins, thresholds, placeholders) | `simulate_fleet.py` | `simulate_deliveries.py` |
`feasibility.py` | `energy_model.py` | `assignment.py` | `charging.py` | `main.py` | `utils.py` | `tests/`

## Data provenance
**From the CSV (real shortlist data):** model names, vehicle class, battery_kwh, energy_kwh_per_100km,
stated range, max_speed_kmh (7 of 8 models), compatible charger strings.

**Placeholder assumptions (CSV columns are empty; set in `config.PLACEHOLDER_SPECS`, warning printed every run):**
payload_kg / cargo_volume_l: e-2W 15 kg / 40 L; Treo Yaari 550 kg / 1500 L; E-ALFA 450 kg / 1400 L; Ape E-City 500 kg / 1500 L.
Missing max_speed (Treo Yaari SFT): default 50 km/h.

**Simulated (nothing real):** vehicle SoC (normal 55 +/- 25, clipped 8-100), SoH (80-100), status mix, locations (jitter around
3 Pune depots), shift ends (17:00-21:30), current load; deliveries (locations, weights, volumes, windows, express flag,
route gradient); ambient temperature (default 30 C); the 4 chargers, their tariffs and peak/off-peak hours.
The ML energy model is trained on **synthetic** data generated from the physics model plus gradient/SoH/stop-go effects and noise,
so its MAE/R2 measure recovery of that synthetic world, not real-world accuracy.

## Assumptions and design decisions
1. Range safety factor 0.8: range x0.8, consumption /0.8 (battery capacity itself is not reduced).
2. Usable kWh = battery_kwh x SoH/100; SoC is a percentage of that usable capacity.
3. Road distance = haversine x 1.3. Trip = deadhead (vehicle -> pickup) + delivery leg; return leg to nearest depot is checked separately.
4. Average speed: 25 km/h (e-2W), 20 km/h (e-3W), capped by max speed; +10 min service time per delivery.
5. Feasibility rules (first failing rule is the reported reason): status, payload, volume, energy x (1+20%) <= usable kWh,
   >= 15% SoC after trip, return leg affordable, time window, shift end.
6. Energy baseline = kWh/100km / 100 / safety x load factor (+35% at full payload) x U-shaped speed factor x temperature factor.
   Final = baseline + GradientBoosting residual (features: load, load fraction, distance, speed, gradient, temperature, SoH, baseline).
   Deadhead and return legs use gradient 0.
7. Assignment cost = weighted sum of 5 normalised components (battery left, load fit, energy cost, wear proxy, slack). Express deliveries get a
   cost bonus and a higher slack weight. One delivery per vehicle per run (no multi-stop batching). Infeasible pairs cost 1e6 and are dropped.
8. Alerts consider only `available` vehicles, evaluated after assignment (assigned vehicles are assumed back at the nearest depot with
   reduced SoC). on_route / charging / maintenance vehicles are ignored; vehicles already charging do not occupy chargers.
9. Trigger CANNOT_COVER_PENDING = a queued delivery is feasible at 100% SoC but blocked now only by battery rules.
   "Pending load" sums all such deliveries (each is a separate possible job, so the sum is an upper bound on what a vehicle could serve).
10. Priority = 0.4 x load + 0.2 x distance + 0.4 x SLA urgency (+ 0.05 x low-SoC tie-breaker, an addition to the spec so that
    low-SoC vehicles with no pending jobs are still ranked).
11. Charging: target 90% SoC; time = kWh / min(charger kW, vehicle max kW); no charging losses; no travel time to the charger; 15-min grid,
    5-min buffer between sessions; tariffs (INR/kWh) 8.5 AC3.3, 10 AC7.4, 14 DC15, x1.25 at 18-22h, x0.75 at 22-06h.
    Deadline: earliest reachable pending delivery -> else critical SoC (<15%) within 3 h -> else 07:00 next day. Cheapest slot meeting the deadline wins.
12. Charger compatibility: connector names parsed from `compatible_chargers_per_report` and matched to charger connector type
    (e-2W: Bharat AC001, LEV AC; e-3W: Bharat AC001, Bharat DC001, Type-II AC).
