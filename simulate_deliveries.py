"""Delivery simulation: a mix of small parcels and bulky loads around Pune."""
from __future__ import annotations

from datetime import timedelta

import numpy as np
import pandas as pd

import config
from utils import haversine_km


def simulate_deliveries(m: int, seed: int = 43) -> pd.DataFrame:
    """Create ``m`` simulated deliveries (reproducible via ``seed``)."""
    rng = np.random.default_rng(seed)
    depots = list(config.DEPOTS.values())
    classes = list(config.DELIVERY_MIX)
    probs = np.array(list(config.DELIVERY_MIX.values()))
    rows = []
    for i in range(m):
        size = str(rng.choice(classes, p=probs / probs.sum()))
        spec = config.DELIVERY_SPECS[size]
        dlat, dlon = depots[int(rng.integers(len(depots)))]
        p_lat, p_lon = dlat + rng.normal(0, 0.02), dlon + rng.normal(0, 0.02)
        target_km = rng.uniform(*spec["km"])
        bearing = rng.uniform(0, 2 * np.pi)
        straight = target_km / config.ROAD_FACTOR
        d_lat = p_lat + straight * np.cos(bearing) / 111.0
        d_lon = p_lon + straight * np.sin(bearing) / (111.0 * np.cos(np.radians(p_lat)))
        dist = float(haversine_km(p_lat, p_lon, d_lat, d_lon) * config.ROAD_FACTOR)
        sla = "express" if rng.random() < config.EXPRESS_PROB else "standard"
        start = config.SIM_START + timedelta(minutes=float(rng.uniform(*config.WINDOW_START_OFFSET_MIN)))
        end = start + timedelta(minutes=float(rng.uniform(*config.WINDOW_LENGTH_MIN[sla])))
        rows.append({
            "delivery_id": f"D-{i + 1:02d}",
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
