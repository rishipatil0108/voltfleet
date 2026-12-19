"""Rule-based feasibility filter for every vehicle-delivery pair, with human-readable rejection reasons."""
from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pandas as pd

import config
from energy_model import HybridEnergyModel
from utils import hhmm, nearest_depot, road_km

BATTERY_CODES = {"BATTERY", "SOC_FLOOR", "RETURN"}


def evaluate_pairs(fleet: pd.DataFrame, deliveries: pd.DataFrame, energy_model: HybridEnergyModel,
                   temp_c: float = config.AMBIENT_TEMP_C, soc_override: float | None = None,
                   reserve_margin: float = config.RESERVE_MARGIN,
                   min_soc_after: float = config.MIN_SOC_AFTER_PCT) -> pd.DataFrame:
    """Evaluate all vehicle-delivery pairs.

    Rules (first failing rule gives ``reason``; all failing rule codes are kept in ``fail_codes``):
    status, payload, volume, battery (energy*(1+margin) <= usable kWh), min SoC after trip,
    return leg to nearest depot, time window, shift time.
    Trip energy = deadhead (vehicle -> pickup) + delivery leg, predicted by the hybrid energy model.
    ``soc_override`` evaluates the pairs as if every vehicle had that SoC (e.g. 100 for 'if charged').
    """
    pair_rows: list[dict] = []
    leg_rows: list[dict] = []
    for v in fleet.itertuples(index=False):
        soc = v.current_soc_pct if soc_override is None else soc_override
        usable_full = v.battery_kwh * v.soh_pct / 100.0
        usable_now = usable_full * soc / 100.0
        speed = min(config.AVG_SPEED_KMH[v.vehicle_class], v.max_speed_kmh)
        base = dict(base_e100=v.energy_kwh_per_100km, payload_kg=v.payload_kg, avg_speed_kmh=speed,
                    temp_c=temp_c, soh_pct=v.soh_pct)
        for d in deliveries.itertuples(index=False):
            dh_km = road_km(v.lat, v.lon, d.pickup_lat, d.pickup_lon)
            dep_name, ret_km, _ = nearest_depot(d.drop_lat, d.drop_lon)
            leg_rows += [
                {**base, "load_kg": v.current_load_kg, "gradient_pct": 0.0, "distance_km": max(dh_km, 0.05)},
                {**base, "load_kg": v.current_load_kg + d.package_weight_kg,
                 "gradient_pct": d.route_gradient_pct, "distance_km": max(d.distance_km, 0.05)},
                {**base, "load_kg": 0.0, "gradient_pct": 0.0, "distance_km": max(ret_km, 0.05)},
            ]
            pair_rows.append(dict(v=v, d=d, soc=soc, usable_full=usable_full, usable_now=usable_now,
                                  speed=speed, dh_km=dh_km, ret_km=ret_km, depot=dep_name))
    legs = pd.DataFrame(leg_rows)
    pred = energy_model.predict(legs)
    kwh = (pred["kwh_per_km"].to_numpy() * legs["distance_km"].to_numpy())

    out: list[dict] = []
    for i, p in enumerate(pair_rows):
        v, d = p["v"], p["d"]
        e_dh, e_del, e_ret = kwh[3 * i], kwh[3 * i + 1], kwh[3 * i + 2]
        energy = e_dh + e_del
        needed = energy * (1 + reserve_margin)
        remaining = p["usable_now"] - energy
        soc_after = remaining / p["usable_full"] * 100.0
        soc_depot = (remaining - e_ret) / p["usable_full"] * 100.0
        trip_min = (p["dh_km"] + d.distance_km) / p["speed"] * 60.0 + config.SERVICE_TIME_MIN
        ret_min = p["ret_km"] / p["speed"] * 60.0
        start: datetime = v.available_from
        finish = start + timedelta(minutes=trip_min)
        slack = (d.time_window_end - finish).total_seconds() / 60.0
        util = max(d.package_weight_kg / v.payload_kg, d.package_volume_l / v.cargo_volume_l)
        fails: list[tuple[str, str]] = []
        if v.status != "available":
            fails.append(("STATUS", f"rejected: vehicle status is '{v.status}'"))
        free_payload = v.payload_kg - v.current_load_kg
        if d.package_weight_kg > free_payload:
            fails.append(("PAYLOAD", f"rejected: weight {d.package_weight_kg:.1f} kg exceeds payload {free_payload:.1f} kg"))
        if d.package_volume_l > v.cargo_volume_l:
            fails.append(("VOLUME", f"rejected: volume {d.package_volume_l:.0f} L exceeds cargo {v.cargo_volume_l:.0f} L"))
        if needed > p["usable_now"]:
            fails.append(("BATTERY", f"rejected: needs {needed:.2f} kWh, has {p['usable_now']:.2f} kWh usable"))
        if soc_after < min_soc_after:
            fails.append(("SOC_FLOOR", f"rejected: would end at {soc_after:.1f}% SoC (minimum {min_soc_after:.0f}%)"))
        if remaining < e_ret * (1 + reserve_margin):
            fails.append(("RETURN", f"rejected: return leg to {p['depot']} depot needs {e_ret * (1 + reserve_margin):.2f} kWh, "
                                    f"only {max(remaining, 0):.2f} kWh left after trip"))
        if finish > d.time_window_end:
            fails.append(("TIME_WINDOW", f"rejected: earliest finish {hhmm(finish)} is after window end {hhmm(d.time_window_end)}"))
        shift_slack = (v.shift_end_time - (finish + timedelta(minutes=ret_min))).total_seconds() / 60.0
        if shift_slack < 0:
            fails.append(("SHIFT", f"rejected: shift ends {hhmm(v.shift_end_time)}, trip + return ends "
                                   f"{hhmm(finish + timedelta(minutes=ret_min))}"))
        out.append({
            "vehicle_id": v.vehicle_id, "delivery_id": d.delivery_id, "model": v.model,
            "vehicle_class": v.vehicle_class, "feasible": not fails,
            "reason": fails[0][1] if fails else "feasible",
            "fail_codes": ",".join(c for c, _ in fails),
            "energy_kwh": energy, "return_kwh": e_ret, "needed_kwh": needed, "usable_kwh": p["usable_now"],
            "soc_before_pct": p["soc"], "soc_after_pct": soc_after, "soc_at_depot_pct": soc_depot,
            "trip_min": trip_min, "return_min": ret_min, "finish_time": finish, "slack_min": slack,
            "load_util": util, "deadhead_km": p["dh_km"], "delivery_km": d.distance_km, "return_km": p["ret_km"],
            "return_depot": p["depot"],
        })
    return pd.DataFrame(out)


def only_battery_blocked(fail_codes: str) -> bool:
    """True if every failing rule is a battery-related one (so charging would unblock the pair)."""
    codes = {c for c in str(fail_codes).split(",") if c}
    return bool(codes) and codes <= BATTERY_CODES
