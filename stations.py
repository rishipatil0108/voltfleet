"""Public charging stations: simulated port availability and low-battery vehicle -> station assignment.

No live availability feed exists, so free ports are SIMULATED (reproducible via the scenario seed).
Vehicles with SoC below LOW_SOC_THRESHOLD_PCT that were NOT dispatched are sent, highest priority first, to the NEAREST
station that still has a free port and is within the vehicle's remaining range. Each assignment reserves one port.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

import config
from charging import tariff_multiplier
from simulate import haversine_km

# 38 on-route stations (OpenStreetMap). power_kw / ports marked is_assumed are placeholder assumptions.
STATIONS: list[dict] = [
    {"external_id": "osm-node-9202909866", "name": "Ather Charging Grid", "lat": 12.975668, "lon": 77.6413089, "operator": "Ather Energy", "power_kw": 22, "ports": 8, "is_assumed": True, "assumed_fields": ["power_kw"]},
    {"external_id": "osm-node-9527967749", "name": "Unnamed charging station", "lat": 13.0415766, "lon": 77.6204588, "operator": None, "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["ports", "power_kw"]},
    {"external_id": "osm-node-9796873472", "name": "BESCOM", "lat": 12.9947371, "lon": 77.6993007, "operator": "BESCOM", "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["power_kw"]},
    {"external_id": "osm-node-9811396097", "name": "Unnamed charging station", "lat": 12.9775829, "lon": 77.6389895, "operator": None, "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["ports", "power_kw"]},
    {"external_id": "osm-node-9917415768", "name": "Unnamed charging station", "lat": 12.9733967, "lon": 77.6357561, "operator": None, "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["ports", "power_kw"]},
    {"external_id": "osm-node-9917415769", "name": "Unnamed charging station", "lat": 12.9733738, "lon": 77.6357554, "operator": None, "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["ports", "power_kw"]},
    {"external_id": "osm-node-10177662896", "name": "Unnamed charging station", "lat": 12.9137732, "lon": 77.6441735, "operator": None, "power_kw": 22, "ports": 1, "is_assumed": True, "assumed_fields": ["power_kw"]},
    {"external_id": "osm-node-10293872605", "name": "inGO", "lat": 12.9712776, "lon": 77.6078832, "operator": None, "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["ports", "power_kw"]},
    {"external_id": "osm-node-10294506356", "name": "Unnamed charging station", "lat": 12.9764825, "lon": 77.6268299, "operator": "Yulu", "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["ports", "power_kw"]},
    {"external_id": "osm-node-10763275239", "name": "Magenta ChargeGrid Charging Station", "lat": 12.9154635, "lon": 77.6158909, "operator": "Magenta Group", "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["ports", "power_kw"]},
    {"external_id": "osm-node-11178123519", "name": "Ather", "lat": 12.9576825, "lon": 77.5684466, "operator": "Ather", "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["ports", "power_kw"]},
    {"external_id": "osm-node-11214889013", "name": "Pulse", "lat": 12.9805484, "lon": 77.5978893, "operator": None, "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["ports", "power_kw"]},
    {"external_id": "osm-node-11283405698", "name": "Ola Hypercharger", "lat": 12.9322172, "lon": 77.6142725, "operator": None, "power_kw": 22, "ports": 4, "is_assumed": True, "assumed_fields": ["power_kw"]},
    {"external_id": "osm-node-11286212936", "name": "BESCOM", "lat": 12.916907, "lon": 77.6102709, "operator": "BESCOM", "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["power_kw"]},
    {"external_id": "osm-node-11297781805", "name": "Unnamed charging station", "lat": 12.9710109, "lon": 77.597788, "operator": "Hero Vida", "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["ports", "power_kw"]},
    {"external_id": "osm-node-11408768738", "name": "Unnamed charging station", "lat": 12.9736666, "lon": 77.5830855, "operator": None, "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["ports", "power_kw"]},
    {"external_id": "osm-node-11463172582", "name": "Unnamed charging station", "lat": 12.9302614, "lon": 77.614821, "operator": "Honda e:swap", "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["ports", "power_kw"]},
    {"external_id": "osm-node-11542817290", "name": "Unnamed charging station", "lat": 12.9362684, "lon": 77.6076884, "operator": None, "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["ports", "power_kw"]},
    {"external_id": "osm-node-11927677057", "name": "Ola Hyper Charger", "lat": 12.9337755, "lon": 77.6236693, "operator": "ChargePoint", "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["power_kw"]},
    {"external_id": "osm-node-11927677058", "name": "Battery Swap", "lat": 12.9285835, "lon": 77.6241904, "operator": "ChargePoint", "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["ports", "power_kw"]},
    {"external_id": "osm-node-11936564076", "name": "Ather Charging Station", "lat": 12.9311453, "lon": 77.6238461, "operator": "ChargePoint", "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["ports", "power_kw"]},
    {"external_id": "osm-node-12002046035", "name": "Unnamed charging station", "lat": 12.977855, "lon": 77.5812757, "operator": None, "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["ports", "power_kw"]},
    {"external_id": "osm-node-12016136802", "name": "Unnamed charging station", "lat": 13.027001, "lon": 77.5425776, "operator": None, "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["ports", "power_kw"]},
    {"external_id": "osm-node-12078138004", "name": "Unnamed charging station", "lat": 12.9810756, "lon": 77.5966804, "operator": None, "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["ports", "power_kw"]},
    {"external_id": "osm-node-12100028686", "name": "Honda e:swap", "lat": 13.0000143, "lon": 77.5499059, "operator": "Honda e:swap", "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["ports", "power_kw"]},
    {"external_id": "osm-node-12101733050", "name": "Unnamed charging station", "lat": 12.965406, "lon": 77.6002473, "operator": "Ola Hypercharger", "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["ports", "power_kw"]},
    {"external_id": "osm-node-12125802596", "name": "Honda e:swap", "lat": 12.9781045, "lon": 77.6389105, "operator": "Honda e:swap", "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["ports", "power_kw"]},
    {"external_id": "osm-node-12492566397", "name": "Honda e:swap", "lat": 12.9383537, "lon": 77.5802162, "operator": "Honda e:swap", "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["ports", "power_kw"]},
    {"external_id": "osm-node-12492581619", "name": "Honda e:swap", "lat": 12.9217078, "lon": 77.5805052, "operator": "Honda e:swap", "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["ports", "power_kw"]},
    {"external_id": "osm-node-12519643346", "name": "Honda e:swap", "lat": 13.0330528, "lon": 77.533757, "operator": "Honda e:swap", "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["ports", "power_kw"]},
    {"external_id": "osm-node-12534145133", "name": "Honda e:swap", "lat": 12.993427, "lon": 77.7043141, "operator": None, "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["ports", "power_kw"]},
    {"external_id": "osm-node-12788139581", "name": "Honda e:swap", "lat": 12.9861844, "lon": 77.6156891, "operator": "Honda e:swap", "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["ports", "power_kw"]},
    {"external_id": "osm-node-12968864355", "name": "Unnamed charging station", "lat": 13.020096, "lon": 77.6929133, "operator": None, "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["ports", "power_kw"]},
    {"external_id": "osm-node-13277046524", "name": "Honda e:swap", "lat": 13.0235213, "lon": 77.5497316, "operator": "Honda e:swap", "power_kw": 22, "ports": 12, "is_assumed": True, "assumed_fields": ["power_kw"]},
    {"external_id": "osm-node-13277046525", "name": "Honda e:swap", "lat": 13.0235317, "lon": 77.5497115, "operator": "Honda e:swap", "power_kw": 22, "ports": 12, "is_assumed": True, "assumed_fields": ["power_kw"]},
    {"external_id": "osm-node-13566426890", "name": "Sun Mobility", "lat": 13.0001758, "lon": 77.6869647, "operator": "Sun Mobility", "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["ports", "power_kw"]},
    {"external_id": "osm-way-1150511285", "name": "Shell", "lat": 12.9725414, "lon": 77.7078105, "operator": "Shell", "power_kw": 22, "ports": 4, "is_assumed": True, "assumed_fields": ["power_kw"]},
    {"external_id": "osm-way-1334165085", "name": "Jio BP", "lat": 12.9517505, "lon": 77.7024581, "operator": "Jio BP", "power_kw": 22, "ports": 2, "is_assumed": True, "assumed_fields": ["ports", "power_kw"]},
]
_LAT = np.array([s["lat"] for s in STATIONS])
_LON = np.array([s["lon"] for s in STATIONS])


def simulate_availability(seed: int) -> dict[str, int]:
    """Free ports per station id: Binomial(ports, STATION_FREE_PORT_PROB), reproducible via ``seed``."""
    rng = np.random.default_rng(seed + 99)
    return {s["external_id"]: int(rng.binomial(s["ports"], config.STATION_FREE_PORT_PROB)) for s in STATIONS}


def assign_stations(alerts: pd.DataFrame, after: pd.DataFrame, dispatched: set[str], seed: int,
                    now: datetime = config.SIM_START) -> dict:
    """Assign every low-battery vehicle that was not dispatched to its nearest reachable station with a free port.

    ``alerts`` is compute_alerts() output (already sorted by priority), ``after`` the post-assignment fleet.
    Returns {"list": stations + availability, "plan": one row per vehicle, "summary": totals}.
    """
    free = simulate_availability(seed)
    initial = dict(free)
    reserved = {sid: 0 for sid in free}
    plan: list[dict] = []
    fleet = after.set_index("vehicle_id")
    todo = alerts
    if len(alerts):                                   # not dispatched AND genuinely low on battery (SoC below the alert threshold)
        todo = alerts[~alerts["vehicle_id"].isin(dispatched)
                      & (alerts["soc_after_assignment_pct"] < config.LOW_SOC_THRESHOLD_PCT)]
    for a in todo.itertuples():
        v = fleet.loc[a.vehicle_id]
        soc = float(a.soc_after_assignment_pct)
        usable_full = float(v["usable_kwh_full"])
        usable_now = usable_full * soc / 100.0
        per_km = float(v["energy_kwh_per_100km"]) / 100.0 / config.RANGE_SAFETY_FACTOR     # empty-van consumption
        speed = min(config.AVG_SPEED_KMH[v["vehicle_class"]], float(v["max_speed_kmh"]))
        d_km = haversine_km(float(v["lat"]), float(v["lon"]), _LAT, _LON) * config.ROAD_FACTOR
        row = {"vehicle_id": a.vehicle_id, "model": a.model, "cls": a.vehicle_class, "trigger": a.trigger,
               "soc": round(soc, 1), "lat": float(v["lat"]), "lon": float(v["lon"]), "depot": v["depot"],
               "priority": float(a.priority_score), "station_id": None, "reason": ""}
        busy = out_of_range = 0
        pick = None
        for i in np.argsort(d_km):
            sid = STATIONS[i]["external_id"]
            if free[sid] <= 0:
                busy += 1
                continue
            if d_km[i] * per_km * config.STATION_REACH_MARGIN > usable_now:
                out_of_range += 1
                continue
            pick = i
            break
        if pick is None:
            row["reason"] = ("no station with a free port within remaining range"
                             if busy or out_of_range else "no stations configured")
            plan.append(row)
            continue
        s = STATIONS[pick]
        free[s["external_id"]] -= 1
        reserved[s["external_id"]] += 1
        kwh = max((config.TARGET_SOC_PCT - soc) / 100.0 * usable_full, 0.1)
        kw = min(float(s["power_kw"]), config.VEHICLE_MAX_CHARGE_KW[v["vehicle_class"]])
        eta = d_km[pick] / speed * 60.0
        arrive = now + timedelta(minutes=eta)
        row.update({
            "station_id": s["external_id"], "station": s["name"], "operator": s["operator"],
            "slat": s["lat"], "slon": s["lon"], "power_kw": s["power_kw"], "ports": s["ports"],
            "free_before": initial[s["external_id"]],
            "dist_km": round(float(d_km[pick]), 2), "eta_min": int(math.ceil(eta)),
            "soc_on_arrival": round((usable_now - float(d_km[pick]) * per_km) / usable_full * 100.0, 1),
            "kwh": round(kwh, 2), "target_soc": config.TARGET_SOC_PCT, "charge_kw": kw, "charge_min": int(math.ceil(kwh / kw * 60.0)),
            "cost": round(kwh * config.STATION_TARIFF_INR_PER_KWH * tariff_multiplier(arrive.hour), 2),
            "skipped_full": busy, "skipped_range": out_of_range,
        })
        plan.append(row)
    listing = [{**s, "free": initial[s["external_id"]], "reserved": reserved[s["external_id"]]} for s in STATIONS]
    got = [p for p in plan if p["station_id"]]
    return {"list": listing, "plan": plan,
            "summary": {"flagged": len(plan), "assigned": len(got), "unassigned": len(plan) - len(got),
                        "free_ports": int(sum(initial.values())), "total_ports": int(sum(s["ports"] for s in STATIONS)),
                        "kwh": round(sum(p["kwh"] for p in got), 1), "cost": round(sum(p["cost"] for p in got), 2)}}
