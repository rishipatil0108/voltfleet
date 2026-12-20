"""Manual-dispatcher baseline: imitates a fleet manager working by hand (no optimisation).

Assignment: deliveries handled one by one (express first, then earliest window); each goes to the NEAREST available vehicle
that fits the load and looks to have > MANUAL_MIN_SOC_PCT charge (noisy reading). A fraction of decisions pick a random
eligible vehicle instead. The manager does not compute trip energy, so some choices fail in reality - the outcome of each
choice is judged with the same feasibility rules (evaluate_pairs) the optimiser uses.
Charging: vehicles below MANUAL_PLUG_SOC_PCT are plugged in when their shift ends (immediately if below MANUAL_URGENT_SOC_PCT)
on whichever compatible charger finishes first, with no regard for tariff or peak hours.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

import config
from charging import Charger, _tariff_cum

BATTERY_CODES = {"BATTERY", "SOC_FLOOR", "RETURN"}
OUT_COLS = ["delivery_id", "vehicle_id", "model", "vehicle_class", "sla_priority", "energy_kwh", "soc_before_pct",
            "soc_after_pct", "soc_at_depot_pct", "finish_time", "return_min", "return_depot", "outcome", "fail_codes"]


def manual_assign(pairs: pd.DataFrame, deliveries: pd.DataFrame, fleet: pd.DataFrame, seed: int = 42):
    """Return (dispatches, queued_ids). ``outcome`` is ok / late (window or shift missed) / battery_fail."""
    rng = np.random.default_rng(seed + 7)
    perceived = dict(zip(fleet["vehicle_id"], fleet["current_soc_pct"] + rng.normal(0, config.MANUAL_SOC_NOISE_PCT, len(fleet))))
    status = dict(zip(fleet["vehicle_id"], fleet["status"]))
    free_load = dict(zip(fleet["vehicle_id"], fleet["payload_kg"] - fleet["current_load_kg"]))
    cargo = dict(zip(fleet["vehicle_id"], fleet["cargo_volume_l"]))
    pidx = pairs.set_index(["delivery_id", "vehicle_id"])
    order = deliveries.assign(_x=(deliveries["sla_priority"] != "express").astype(int)).sort_values(["_x", "time_window_start"])
    taken: set[str] = set()
    rows, queued = [], []
    for d in order.itertuples():
        elig = [v for v in fleet["vehicle_id"]
                if v not in taken and status[v] == "available" and perceived[v] >= config.MANUAL_MIN_SOC_PCT
                and d.package_weight_kg <= free_load[v] and d.package_volume_l <= cargo[v]]
        if not elig:
            queued.append(d.delivery_id)
            continue
        if rng.random() < config.MANUAL_RANDOM_PICK_PROB:
            v = elig[int(rng.integers(len(elig)))]
        else:
            v = min(elig, key=lambda x: pidx.at[(d.delivery_id, x), "deadhead_km"])
        taken.add(v)
        p = pidx.loc[(d.delivery_id, v)]
        codes = {c for c in str(p["fail_codes"]).split(",") if c}
        outcome = "ok" if p["feasible"] else ("battery_fail" if codes & BATTERY_CODES else "late")
        rows.append({"delivery_id": d.delivery_id, "vehicle_id": v, "model": p["model"], "vehicle_class": p["vehicle_class"],
                     "sla_priority": d.sla_priority, "energy_kwh": p["energy_kwh"], "soc_before_pct": p["soc_before_pct"],
                     "soc_after_pct": p["soc_after_pct"], "soc_at_depot_pct": p["soc_at_depot_pct"],
                     "finish_time": p["finish_time"], "return_min": p["return_min"], "return_depot": p["return_depot"],
                     "outcome": outcome, "fail_codes": p["fail_codes"]})
    return pd.DataFrame(rows, columns=OUT_COLS), queued


def manual_charging(after: pd.DataFrame, chargers: list[Charger], now: datetime = config.SIM_START) -> pd.DataFrame:
    """First-come-first-served charging at shift end, cheapest tariff ignored."""
    cols = ["vehicle_id", "charger_id", "start_time", "end_time", "kWh_to_add", "estimated_cost"]
    horizon, step, buf = config.HORIZON_H * 60, config.SLOT_MIN, config.SLOT_BUFFER_MIN
    cum = _tariff_cum(now, horizon)
    mins = lambda ts: (pd.Timestamp(ts) - pd.Timestamp(now)).total_seconds() / 60.0
    todo = []
    for v in after[after["status"] == "available"].itertuples():
        if v.current_soc_pct >= config.MANUAL_PLUG_SOC_PCT:
            continue
        free = mins(v.available_from)
        r = free if v.current_soc_pct < config.MANUAL_URGENT_SOC_PCT else max(free, mins(v.shift_end_time))
        todo.append((max(0, math.ceil(r / step) * step), v))
    todo.sort(key=lambda t: t[0])
    busy: dict[str, list[tuple[int, int]]] = {c.charger_id: [] for c in chargers}
    out = []
    for ready, v in todo:
        comp = [c for c in chargers if c.connector in set(v.connectors.split("|"))]
        kwh = max((config.TARGET_SOC_PCT - v.current_soc_pct) / 100.0 * v.usable_kwh_full, 0.1)
        vmax = config.VEHICLE_MAX_CHARGE_KW[v.vehicle_class]
        best = None
        for c in comp:
            d = math.ceil(kwh / min(c.power_kw, vmax) * 60.0)
            for s in range(ready, horizon - d + 1, step):
                e = s + d
                if any(s < b + buf and e + buf > st for st, b in busy[c.charger_id]):
                    continue
                if best is None or e < best[2]:
                    best = (c, s, e)
                break                                   # earliest free start on this charger
        if best is None:
            continue
        c, s, e = best
        busy[c.charger_id].append((s, e))
        out.append({"vehicle_id": v.vehicle_id, "charger_id": c.charger_id, "start_time": now + timedelta(minutes=s),
                    "end_time": now + timedelta(minutes=e), "kWh_to_add": round(kwh, 2),
                    "estimated_cost": round(c.base_tariff * kwh * (cum[e] - cum[s]) / (e - s), 2)})
    return pd.DataFrame(out, columns=cols)
