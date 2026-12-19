"""Core behavioural tests: payload rule, battery rule, one-vehicle-per-delivery, no charger overlap."""
import pandas as pd
import pytest

import config
from assignment import apply_assignments, assign
from charging import build_chargers, compute_alerts, schedule_appointments
from energy_model import HybridEnergyModel
from feasibility import evaluate_pairs
from simulate_deliveries import simulate_deliveries
from simulate_fleet import load_catalog, simulate_fleet


@pytest.fixture(scope="module")
def catalog():
    return load_catalog(config.CSV_PATH, verbose=False)


@pytest.fixture(scope="module")
def em(catalog):
    model = HybridEnergyModel(seed=0)
    model.fit(catalog, n_samples=1500)
    return model


def _one_vehicle(catalog, model_name="Ola S1", soc=100.0):
    fleet = simulate_fleet(1, catalog, seed=1)
    row = catalog[catalog.model == model_name].iloc[0]
    for c, k in [("model", "model"), ("vehicle_class", "vehicle_class"), ("battery_kwh", "battery_kwh"),
                 ("energy_kwh_per_100km", "energy_kwh_per_100km"), ("max_speed_kmh", "max_speed_kmh"),
                 ("payload_kg", "payload_kg"), ("cargo_volume_l", "cargo_volume_l"), ("connectors", "connectors")]:
        fleet.loc[0, c] = row[k]
    fleet.loc[0, ["status", "current_soc_pct", "soh_pct", "current_load_kg"]] = ["available", soc, 100.0, 0.0]
    fleet.loc[0, "shift_end_time"] = config.SIM_START.replace(hour=23)
    return fleet


def _one_delivery(**kw):
    d = simulate_deliveries(1, seed=5)
    d.loc[0, "time_window_end"] = config.SIM_START.replace(hour=23)
    for k, v in kw.items():
        d.loc[0, k] = v
    return d


def test_payload_rule(catalog, em):
    fleet = _one_vehicle(catalog)
    ok = evaluate_pairs(fleet, _one_delivery(package_weight_kg=5.0, package_volume_l=10.0, distance_km=3.0), em)
    bad = evaluate_pairs(fleet, _one_delivery(package_weight_kg=40.0, package_volume_l=10.0, distance_km=3.0), em)
    assert "PAYLOAD" in bad.fail_codes.iloc[0] and "payload" in bad.reason.iloc[0]
    assert "PAYLOAD" not in ok.fail_codes.iloc[0]
    vol = evaluate_pairs(fleet, _one_delivery(package_weight_kg=5.0, package_volume_l=200.0, distance_km=3.0), em)
    assert "VOLUME" in vol.fail_codes.iloc[0]


def test_battery_rule(catalog, em):
    d = _one_delivery(package_weight_kg=5.0, package_volume_l=10.0)
    d["distance_km"] = 8.0
    full = evaluate_pairs(_one_vehicle(catalog, soc=100.0), d, em)
    low = evaluate_pairs(_one_vehicle(catalog, soc=12.0), d, em)
    assert full.feasible.iloc[0] or "BATTERY" not in full.fail_codes.iloc[0]
    assert not low.feasible.iloc[0]
    assert "BATTERY" in low.fail_codes.iloc[0] or "SOC_FLOOR" in low.fail_codes.iloc[0]
    assert "kWh" in low.reason.iloc[0] or "SoC" in low.reason.iloc[0]
    # needed energy includes the reserve margin
    r = full.iloc[0]
    assert r.needed_kwh == pytest.approx(r.energy_kwh * (1 + config.RESERVE_MARGIN))


def test_assignment_never_reuses_vehicle(catalog, em):
    fleet = simulate_fleet(12, catalog, seed=7)
    dels = simulate_deliveries(30, seed=8)
    res = assign(evaluate_pairs(fleet, dels, em), dels, fleet)
    assert res.assignments.vehicle_id.is_unique
    assert res.assignments.delivery_id.is_unique
    assert len(res.assignments) + len(res.unassigned) == len(dels)
    assert (res.assignments.vehicle_id.isin(fleet[fleet.status == "available"].vehicle_id)).all()


def test_appointments_never_overlap(catalog, em):
    fleet = simulate_fleet(25, catalog, seed=3)
    fleet["current_soc_pct"] = 12.0                     # force many low-battery vehicles
    fleet["status"] = "available"
    dels = simulate_deliveries(10, seed=4)
    res = assign(evaluate_pairs(fleet, dels, em), dels, fleet)
    after = apply_assignments(fleet, res.assignments)
    alerts = compute_alerts(after, res.unassigned, dels, em)
    appts = schedule_appointments(alerts, build_chargers())
    assert len(appts) >= 10
    for _, g in appts.dropna(subset=["start_time"]).groupby("charger_id"):
        g = g.sort_values("start_time")
        assert (g.start_time.iloc[1:].values >= g.end_time.iloc[:-1].values).all()
    assert (appts.end_time.dropna() > appts.start_time.dropna()).all()
