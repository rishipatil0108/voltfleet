"""Simulation + helpers: geometry, CSV catalog (with labelled placeholders), synthetic fleet and deliveries."""
from __future__ import annotations

import re
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

import config

# ----------------------------------------------------------------------------- geometry / formatting helpers
DEPOT_NAMES = list(config.DEPOTS)
_DEPOT_LAT = np.array([config.DEPOTS[n][0] for n in DEPOT_NAMES])
_DEPOT_LON = np.array([config.DEPOTS[n][1] for n in DEPOT_NAMES])


def haversine_km(lat1, lon1, lat2, lon2):
    """Great-circle distance in km (numpy-friendly, broadcasts)."""
    r = 6371.0088
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dphi = p2 - p1
    dl = np.radians(np.asarray(lon2) - np.asarray(lon1))
    a = np.sin(dphi / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2 * r * np.arcsin(np.sqrt(a))


def road_km(lat1, lon1, lat2, lon2):
    """Approximate road distance = haversine * ROAD_FACTOR (scalar or array)."""
    return haversine_km(lat1, lon1, lat2, lon2) * config.ROAD_FACTOR


def nearest_depots(lat, lon) -> tuple[np.ndarray, np.ndarray]:
    """Vectorised: (depot names, road km) of the nearest depot for each point."""
    lat, lon = np.atleast_1d(lat)[:, None], np.atleast_1d(lon)[:, None]
    hav = haversine_km(lat, lon, _DEPOT_LAT[None, :], _DEPOT_LON[None, :])
    best = hav.argmin(axis=1)
    return np.array(DEPOT_NAMES, dtype=object)[best], hav[np.arange(len(best)), best] * config.ROAD_FACTOR


def hhmm(ts: datetime) -> str:
    """Format a timestamp as HH:MM."""
    return ts.strftime("%H:%M")


# ----------------------------------------------------------------------------- catalog
def parse_connectors(text: str) -> list[str]:
    """Split a 'compatible_chargers_per_report' string into clean connector names."""
    cleaned = re.sub(r"\s*\([^)]*\)", "", str(text))
    return [p.strip() for p in re.split(r"[;/]", cleaned) if p.strip()]


def load_catalog(csv_path: str = config.CSV_PATH, verbose: bool = True) -> pd.DataFrame:
    """Load the model shortlist CSV and fill documented gaps (payload/volume placeholders, default max speed)."""
    df = pd.read_csv(csv_path)
    df.columns = [c.strip() for c in df.columns]
    specs = config.PLACEHOLDER_SPECS

    def pick(row: pd.Series, key: str) -> float:
        if pd.notna(row[key]):
            return float(row[key])
        over = specs["model_overrides"].get(row["model"], {})
        return float(over.get(key, specs["class_defaults"][row["vehicle_class"]][key]))

    df["payload_is_assumed"] = df["payload_kg"].isna()
    df["volume_is_assumed"] = df["cargo_volume_l"].isna()
    df["payload_kg"] = df.apply(lambda r: pick(r, "payload_kg"), axis=1)
    df["cargo_volume_l"] = df.apply(lambda r: pick(r, "cargo_volume_l"), axis=1)
    df["max_speed_is_default"] = df["max_speed_kmh"].isna()
    df["max_speed_kmh"] = df["max_speed_kmh"].fillna(config.DEFAULT_MAX_SPEED_KMH).astype(float)
    df["range_km_effective"] = df["range_km_stated"] * config.RANGE_SAFETY_FACTOR
    df["kwh_per_km_effective"] = df["energy_kwh_per_100km"] / 100.0 / config.RANGE_SAFETY_FACTOR
    df["connectors"] = df["compatible_chargers_per_report"].map(lambda s: "|".join(parse_connectors(s)))

    if verbose:
        print("WARNING: payload_kg and cargo_volume_l are EMPTY in the CSV. PLACEHOLDER ASSUMPTIONS are used:")
        for _, r in df.iterrows():
            print(f"   - {r['model']:<26} payload {r['payload_kg']:>5.0f} kg | cargo {r['cargo_volume_l']:>5.0f} L (assumed)")
        miss = df.loc[df["max_speed_is_default"], "model"].tolist()
        if miss:
            print(f"WARNING: max_speed_kmh missing for {miss}; default {config.DEFAULT_MAX_SPEED_KMH} km/h used.")
        print(f"NOTE: range safety factor {config.RANGE_SAFETY_FACTOR} applied (range x{config.RANGE_SAFETY_FACTOR}, "
              f"consumption /{config.RANGE_SAFETY_FACTOR}).")
    return df


# ----------------------------------------------------------------------------- fleet
def simulate_fleet(n: int, catalog: pd.DataFrame, seed: int = 42) -> pd.DataFrame:
    """Create ``n`` simulated vehicles sampled from the catalog (reproducible via ``seed``)."""
    rng = np.random.default_rng(seed)
    depots = list(config.DEPOTS.items())
    statuses = list(config.STATUS_PROBS)
    probs = np.array(list(config.STATUS_PROBS.values()))
    rows = []
    for i in range(n):
        m = catalog.iloc[int(rng.integers(len(catalog)))]
        status = str(rng.choice(statuses, p=probs / probs.sum()))
        dname, (dlat, dlon) = depots[int(rng.integers(len(depots)))]
        shift_end = config.SIM_START.replace(
            hour=int(rng.integers(config.SHIFT_END_HOURS[0], config.SHIFT_END_HOURS[1] + 1)),
            minute=int(rng.choice([0, 30])))
        rows.append({
            "vehicle_id": f"V-{i + 1:02d}",
            "model": m["model"],
            "vehicle_class": m["vehicle_class"],
            "current_soc_pct": round(float(np.clip(rng.normal(config.SOC_MEAN, config.SOC_STD),
                                                   config.SOC_MIN, config.SOC_MAX)), 1),
            "soh_pct": round(float(rng.uniform(*config.SOH_RANGE)), 1),
            "lat": float(dlat + rng.normal(0, config.DEPOT_JITTER_DEG)),
            "lon": float(dlon + rng.normal(0, config.DEPOT_JITTER_DEG)),
            "status": status,
            "shift_end_time": shift_end,
            "current_load_kg": round(float(rng.uniform(0.3, 0.8) * m["payload_kg"]), 1) if status == "on_route" else 0.0,
            "depot": dname,
            "available_from": config.SIM_START,
            "battery_kwh": float(m["battery_kwh"]),
            "energy_kwh_per_100km": float(m["energy_kwh_per_100km"]),
            "max_speed_kmh": float(m["max_speed_kmh"]),
            "payload_kg": float(m["payload_kg"]),
            "cargo_volume_l": float(m["cargo_volume_l"]),
            "connectors": m["connectors"],
        })
    df = pd.DataFrame(rows)
    df["usable_kwh_full"] = df["battery_kwh"] * df["soh_pct"] / 100.0
    df["usable_kwh_now"] = df["usable_kwh_full"] * df["current_soc_pct"] / 100.0
    return df


# ----------------------------------------------------------------------------- deliveries
def simulate_deliveries(m: int, seed: int = 43) -> pd.DataFrame:
    """Create ``m`` deliveries: pickup at a depot, drop at one of the fixed locations (reproducible via ``seed``)."""
    rng = np.random.default_rng(seed)
    loc_names = list(config.LOCATIONS)
    classes = list(config.DELIVERY_MIX)
    probs = np.array(list(config.DELIVERY_MIX.values()))
    rows = []
    for i in range(m):
        size = str(rng.choice(classes, p=probs / probs.sum()))
        spec = config.DELIVERY_SPECS[size]
        dep_name = DEPOT_NAMES[int(rng.integers(len(DEPOT_NAMES)))]
        p_lat, p_lon = config.DEPOTS[dep_name]
        loc_name = loc_names[int(rng.integers(len(loc_names)))]
        d_lat, d_lon = config.LOCATIONS[loc_name]
        dist = float(road_km(p_lat, p_lon, d_lat, d_lon))
        sla = "express" if rng.random() < config.EXPRESS_PROB else "standard"
        start = config.SIM_START + timedelta(minutes=float(rng.uniform(*config.WINDOW_START_OFFSET_MIN)))
        end = start + timedelta(minutes=float(rng.uniform(*config.WINDOW_LENGTH_MIN[sla])))
        rows.append({
            "delivery_id": f"D-{i + 1:02d}",
            "pickup_depot": dep_name, "drop_location": loc_name,
            "pickup_lat": float(p_lat), "pickup_lon": float(p_lon),
            "drop_lat": float(d_lat), "drop_lon": float(d_lon),
            "package_weight_kg": round(float(rng.uniform(*spec["weight"])), 1),
            "package_volume_l": round(float(rng.uniform(*spec["volume"])), 1),
            "package_count": int(rng.integers(spec["count"][0], spec["count"][1] + 1)),
            "size_class": size,
            "distance_km": round(dist, 2),
            "time_window_start": start.replace(second=0, microsecond=0),
            "time_window_end": end.replace(second=0, microsecond=0),
            "sla_priority": sla,
            "route_gradient_pct": round(float(np.clip(rng.normal(*config.GRADIENT_MEAN_STD), -4, 4)), 2),
        })
    return pd.DataFrame(rows)
