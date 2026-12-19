"""Small shared helpers (geometry, time formatting)."""
from __future__ import annotations

from datetime import datetime

import numpy as np

import config


def haversine_km(lat1, lon1, lat2, lon2):
    """Great-circle distance in km (numpy-friendly)."""
    r = 6371.0088
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dphi = p2 - p1
    dl = np.radians(np.asarray(lon2) - np.asarray(lon1))
    a = np.sin(dphi / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2 * r * np.arcsin(np.sqrt(a))


def road_km(lat1, lon1, lat2, lon2) -> float:
    """Approximate road distance = haversine * ROAD_FACTOR."""
    return float(haversine_km(lat1, lon1, lat2, lon2) * config.ROAD_FACTOR)


def nearest_depot(lat: float, lon: float) -> tuple[str, float, tuple[float, float]]:
    """Return (depot name, road km, (lat, lon)) of the nearest depot."""
    best = min(config.DEPOTS.items(), key=lambda kv: haversine_km(lat, lon, kv[1][0], kv[1][1]))
    return best[0], road_km(lat, lon, best[1][0], best[1][1]), best[1]


def hhmm(ts: datetime) -> str:
    """Format a timestamp as HH:MM."""
    return ts.strftime("%H:%M")
