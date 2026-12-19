"""End-to-end EV fleet dispatch prototype.

Usage:  python main.py --vehicles 20 --deliveries 30 --seed 42
"""
from __future__ import annotations

import argparse
import os
import sys

import pandas as pd

import config
from assignment import apply_assignments, assign
from charging import build_chargers, compute_alerts, schedule_appointments
from energy_model import HybridEnergyModel
from feasibility import evaluate_pairs
from simulate_deliveries import simulate_deliveries
from simulate_fleet import load_catalog, simulate_fleet


def plot_soc(fleet: pd.DataFrame, after: pd.DataFrame, path: str) -> None:
    """Bar chart of SoC per vehicle before and after assignment (after = on arrival back at depot)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    x = np.arange(len(fleet))
    fig, ax = plt.subplots(figsize=(12, 4.5))
    ax.bar(x - 0.2, fleet["current_soc_pct"], 0.4, label="before")
    ax.bar(x + 0.2, after["current_soc_pct"], 0.4, label="after assignment (back at depot)")
    ax.axhline(config.LOW_SOC_THRESHOLD_PCT, color="red", ls="--", lw=1, label="alert threshold")
    ax.set_xticks(x)
    ax.set_xticklabels(fleet["vehicle_id"], rotation=90, fontsize=8)
    ax.set_ylabel("SoC (%)")
    ax.set_title("State of charge per vehicle (simulated)")
    ax.legend()
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def main(argv: list[str] | None = None) -> int:
    """Run the full pipeline and write CSV outputs."""
    ap = argparse.ArgumentParser(description="EV fleet dispatch assistant (Pune last-mile prototype)")
    ap.add_argument("--vehicles", type=int, default=20)
    ap.add_argument("--deliveries", type=int, default=30)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--csv", default=config.CSV_PATH)
    ap.add_argument("--temp", type=float, default=config.AMBIENT_TEMP_C, help="ambient temperature C")
    ap.add_argument("--outdir", default="output")
    ap.add_argument("--verbose", action="store_true", help="print every pair-level rejection")
    ap.add_argument("--no-plot", action="store_true")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    os.makedirs(args.outdir, exist_ok=True)

    print("=" * 78 + "\nEV FLEET DISPATCH ASSISTANT - Pune last-mile prototype (ALL operational data simulated)\n" + "=" * 78)
    catalog = load_catalog(args.csv)
    fleet = simulate_fleet(args.vehicles, catalog, args.seed)
    deliveries = simulate_deliveries(args.deliveries, args.seed + 1)
    print(f"\nSimulated {len(fleet)} vehicles ({fleet.vehicle_class.value_counts().to_dict()}), "
          f"status mix {fleet.status.value_counts().to_dict()}")
    print(f"Simulated {len(deliveries)} deliveries (sizes {deliveries.size_class.value_counts().to_dict()}, "
          f"express {int((deliveries.sla_priority == 'express').sum())})")

    em = HybridEnergyModel(seed=args.seed)
    m = em.fit(catalog)
    print("\nENERGY MODEL: ML residual trained on SYNTHETIC data only (no real telemetry exists).")
    print(f"  train/test = {m['n_train']}/{m['n_test']} | residual MAE {m['residual_mae_kwh_per_km']:.5f} kWh/km, "
          f"R2 {m['residual_r2']:.3f}")
    print(f"  consumption MAE: hybrid {m['mae_kwh_per_100km_hybrid']:.3f} vs physics-only "
          f"{m['mae_kwh_per_100km_physics_only']:.3f} kWh/100km (vs synthetic truth)")

    pairs = evaluate_pairs(fleet, deliveries, em, args.temp)
    result = assign(pairs, deliveries, fleet)
    asg, queue = result.assignments, result.unassigned

    print("\nASSIGNMENTS")
    for a in asg.itertuples():
        print("  " + a.explanation)
    print("\nREJECTIONS / QUEUE")
    for q in queue.itertuples():
        print(f"  {q.delivery_id}: {q.reason}")
    if args.verbose:
        print("\nPAIR-LEVEL REJECTIONS")
        for r in pairs[~pairs.feasible].itertuples():
            print(f"  {r.delivery_id} x {r.vehicle_id} ({r.model}): {r.reason}")

    after = apply_assignments(fleet, asg)
    alerts = compute_alerts(after, queue, deliveries, em, temp_c=args.temp)
    appts = schedule_appointments(alerts, build_chargers())

    print("\nLOW-BATTERY ALERTS")
    for a in alerts.itertuples():
        print(f"  {a.vehicle_id} ({a.model}) SoC {a.soc_after_assignment_pct:.0f}% | {a.trigger} | "
              f"pending {a.pending_deliveries or '-'} | priority {a.priority_score:.3f}")
    print("\nCHARGING APPOINTMENTS")
    for a in appts.itertuples():
        t0 = a.start_time.strftime("%d %b %H:%M") if pd.notna(a.start_time) else "-"
        t1 = a.end_time.strftime("%H:%M") if pd.notna(a.end_time) else "-"
        print(f"  {a.vehicle_id} -> {a.charger_id or '-'} {t0}-{t1} +{a.kWh_to_add} kWh INR {a.estimated_cost} | {a.reason}")

    fleet.to_csv(f"{args.outdir}/fleet.csv", index=False)
    deliveries.to_csv(f"{args.outdir}/deliveries.csv", index=False)
    pairs.drop(columns=[]).to_csv(f"{args.outdir}/feasibility_log.csv", index=False)
    asg.to_csv(f"{args.outdir}/assignments.csv", index=False)
    queue.to_csv(f"{args.outdir}/unassigned.csv", index=False)
    alerts.drop(columns=["deadlines_list"], errors="ignore").to_csv(f"{args.outdir}/alerts.csv", index=False)
    appts.to_csv(f"{args.outdir}/appointments.csv", index=False)
    if not args.no_plot:
        plot_soc(fleet, after, f"{args.outdir}/soc_before_after.png")

    rate = len(asg) / max(len(deliveries), 1)
    print("\n" + "=" * 78 + "\nSUMMARY")
    print(f"  Assignment rate        : {len(asg)}/{len(deliveries)} = {rate:.0%}")
    print(f"  Avg remaining SoC      : {asg.soc_after_pct.mean():.1f}% (assigned vehicles, after trip)" if len(asg) else "  Avg remaining SoC      : n/a")
    print(f"  Vehicles flagged       : {len(alerts)}")
    print(f"  Total charging cost    : INR {appts.estimated_cost.sum():.2f} ({appts.kWh_to_add.sum():.1f} kWh)")
    print(f"  Energy model MAE       : {m['mae_kwh_per_100km_hybrid']:.3f} kWh/100km "
          f"(residual {m['residual_mae_kwh_per_km']:.5f} kWh/km, R2 {m['residual_r2']:.3f}; SYNTHETIC data)")
    print(f"  Outputs written to     : {os.path.abspath(args.outdir)}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
