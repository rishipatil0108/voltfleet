"""Hybrid energy model: physics baseline + gradient-boosted ML residual.

IMPORTANT: no real telemetry exists. The ML residual is trained on SYNTHETIC data generated from a
hidden 'truth' function (physics + gradient, SoH, stop-and-go effects + noise). Metrics measure how well
the model recovers that synthetic world, not real-world accuracy.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.model_selection import train_test_split

import config

FEATURES = ["load_kg", "load_frac", "distance_km", "avg_speed_kmh", "gradient_pct",
            "temp_c", "soh_pct", "baseline_kwh_per_km"]


def physics_kwh_per_km(base_e100, load_kg, payload_kg, avg_speed_kmh, temp_c,
                       safety: float = config.RANGE_SAFETY_FACTOR):
    """Physics-style baseline consumption (kWh/km).

    base kWh/100km / 100 / safety, scaled by load, speed (U-shape around V_OPT) and temperature factors.
    """
    load_f = 1.0 + config.LOAD_SENSITIVITY * np.clip(np.asarray(load_kg) / np.asarray(payload_kg), 0, 1.5)
    speed_f = 1.0 + config.SPEED_SENSITIVITY * ((np.asarray(avg_speed_kmh) - config.V_OPT_KMH) / config.V_OPT_KMH) ** 2
    t = np.asarray(temp_c, dtype=float)
    temp_f = 1.0 + config.COLD_PER_C * np.maximum(config.COLD_BELOW_C - t, 0) \
        + config.HOT_PER_C * np.maximum(t - config.HOT_ABOVE_C, 0)
    return np.asarray(base_e100) / 100.0 / safety * load_f * speed_f * temp_f


def _synthetic_truth(baseline, load_frac, distance_km, gradient_pct, soh_pct, rng) -> np.ndarray:
    """Hidden 'real world' consumption used only to create synthetic training data."""
    g = np.asarray(gradient_pct)
    grad = np.where(g > 0, config.TRUTH_GRADIENT_UP * g, config.TRUTH_GRADIENT_DOWN * g) * (1.0 + load_frac)
    soh = config.TRUTH_SOH_PER_PCT * (100.0 - np.asarray(soh_pct))
    stopgo = config.TRUTH_STOPGO_AMP * np.exp(-np.asarray(distance_km) / config.TRUTH_STOPGO_DIST_KM)
    noise = rng.normal(0, config.TRUTH_NOISE_STD, size=len(baseline))
    return baseline * (1.0 + grad + soh + stopgo) * (1.0 + noise)


class HybridEnergyModel:
    """Final prediction = physics baseline + ML-predicted residual (kWh/km)."""

    def __init__(self, seed: int = 42) -> None:
        self.seed = seed
        self.model = GradientBoostingRegressor(random_state=seed, **config.ML_PARAMS)
        self.metrics: dict[str, float] = {}
        self.fitted = False

    def fit(self, catalog: pd.DataFrame, n_samples: int = config.ML_N_SAMPLES) -> dict[str, float]:
        """Generate synthetic data from the catalog's vehicle models, train, and report test metrics."""
        rng = np.random.default_rng(self.seed)
        idx = rng.integers(0, len(catalog), n_samples)
        cat = catalog.iloc[idx]
        e100 = cat["energy_kwh_per_100km"].to_numpy(float)
        payload = cat["payload_kg"].to_numpy(float)
        vmax = np.minimum(cat["max_speed_kmh"].to_numpy(float), 60.0)
        load_frac = rng.uniform(0, 1.0, n_samples)
        df = pd.DataFrame({
            "load_kg": load_frac * payload, "load_frac": load_frac,
            "distance_km": rng.uniform(0.5, 40, n_samples),
            "avg_speed_kmh": rng.uniform(10.0, vmax),
            "gradient_pct": np.clip(rng.normal(0.3, 1.5, n_samples), -4, 4),
            "temp_c": rng.uniform(10, 42, n_samples),
            "soh_pct": rng.uniform(*config.SOH_RANGE, n_samples),
        })
        df["baseline_kwh_per_km"] = physics_kwh_per_km(e100, df["load_kg"], payload, df["avg_speed_kmh"], df["temp_c"])
        truth = _synthetic_truth(df["baseline_kwh_per_km"].to_numpy(), load_frac, df["distance_km"],
                                 df["gradient_pct"], df["soh_pct"], rng)
        resid = truth - df["baseline_kwh_per_km"].to_numpy()
        x_tr, x_te, y_tr, y_te = train_test_split(df[FEATURES], resid, test_size=config.ML_TEST_SIZE,
                                                  random_state=self.seed)
        self.model.fit(x_tr, y_tr)
        pred = self.model.predict(x_te)
        base_te = x_te["baseline_kwh_per_km"].to_numpy()
        truth_te = base_te + y_te
        self.metrics = {
            "n_train": len(x_tr), "n_test": len(x_te),
            "residual_mae_kwh_per_km": float(mean_absolute_error(y_te, pred)),
            "residual_r2": float(r2_score(y_te, pred)),
            "mae_kwh_per_100km_hybrid": float(mean_absolute_error(truth_te, base_te + pred) * 100),
            "mae_kwh_per_100km_physics_only": float(mean_absolute_error(truth_te, base_te) * 100),
        }
        self.fitted = True
        return self.metrics

    def predict(self, legs: pd.DataFrame) -> pd.DataFrame:
        """Predict consumption for trip legs.

        ``legs`` needs: base_e100, payload_kg, load_kg, distance_km, avg_speed_kmh, gradient_pct, temp_c, soh_pct.
        Returns a frame with baseline, residual and final kWh/km columns.
        """
        if not self.fitted:
            raise RuntimeError("HybridEnergyModel.fit() must be called first")
        f = legs.copy()
        f["load_frac"] = f["load_kg"] / f["payload_kg"]
        f["baseline_kwh_per_km"] = physics_kwh_per_km(f["base_e100"], f["load_kg"], f["payload_kg"],
                                                      f["avg_speed_kmh"], f["temp_c"])
        resid = self.model.predict(f[FEATURES])
        out = pd.DataFrame({"baseline": f["baseline_kwh_per_km"].to_numpy(), "residual": resid})
        out["kwh_per_km"] = np.maximum(out["baseline"] + out["residual"], 0.5 * out["baseline"])
        return out


_MODEL_CACHE: dict[int, HybridEnergyModel] = {}


def get_model(catalog: pd.DataFrame, seed: int = 42) -> HybridEnergyModel:
    """Return a fitted HybridEnergyModel for ``seed`` (trained once, then cached)."""
    if seed not in _MODEL_CACHE:
        model = HybridEnergyModel(seed)
        model.fit(catalog)
        _MODEL_CACHE[seed] = model
    return _MODEL_CACHE[seed]
