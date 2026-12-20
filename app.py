"""EV fleet dispatch (Bengaluru prototype) - single entry point.

  python app.py run     [--vehicles 20 --deliveries 30 --seed 42 --temp 30 --verbose --no-plot]   full pipeline + CSVs
  python app.py summary [--vehicles 10 --deliveries 6  --seed 42 --temp 30]                       parameters + selected vehicles
  python app.py serve   [--port 5000]                                                             live web dashboard
  python app.py export  [--vehicles 20 --deliveries 6 --seed 42 --temp 30]                        standalone dashboard.html
  python app.py compare [--vehicles 20 --deliveries 30 --seeds 20 --temp 30 --outdir output]      manual vs optimised charts
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import sys
from datetime import datetime
from functools import lru_cache
from pathlib import Path

import pandas as pd

import config
from charging import build_chargers, compute_alerts, schedule_appointments
from dispatch import apply_assignments, assign, evaluate_pairs, run_scenario
from energy_model import get_model
from simulate import load_catalog, simulate_deliveries, simulate_fleet

HERE = Path(__file__).resolve().parent
LOG = HERE / "output" / "dispatch_log.jsonl"


def quiet_catalog() -> pd.DataFrame:
    with contextlib.redirect_stdout(io.StringIO()):
        return load_catalog(config.CSV_PATH)


# ----------------------------------------------------------------------------- run (old main.py)
def plot_soc(fleet: pd.DataFrame, after: pd.DataFrame, path: str) -> None:
    """Bar chart of SoC per vehicle before and after assignment."""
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


def cmd_run(a: argparse.Namespace) -> int:
    os.makedirs(a.outdir, exist_ok=True)
    print("=" * 78 + "\nEV FLEET DISPATCH ASSISTANT - Bengaluru last-mile prototype (ALL operational data simulated)\n" + "=" * 78)
    catalog = load_catalog(config.CSV_PATH)
    fleet = simulate_fleet(a.vehicles, catalog, a.seed)
    deliveries = simulate_deliveries(a.deliveries, a.seed + 1)
    print(f"\nSimulated {len(fleet)} vehicles ({fleet.vehicle_class.value_counts().to_dict()}), "
          f"status mix {fleet.status.value_counts().to_dict()}")
    print(f"Simulated {len(deliveries)} deliveries (sizes {deliveries.size_class.value_counts().to_dict()}, "
          f"express {int((deliveries.sla_priority == 'express').sum())})")

    em = get_model(catalog, a.seed)
    m = em.metrics
    print("\nENERGY MODEL: ML residual trained on SYNTHETIC data only (no real telemetry exists).")
    print(f"  train/test = {m['n_train']}/{m['n_test']} | residual MAE {m['residual_mae_kwh_per_km']:.5f} kWh/km, "
          f"R2 {m['residual_r2']:.3f}")
    print(f"  consumption MAE: hybrid {m['mae_kwh_per_100km_hybrid']:.3f} vs physics-only "
          f"{m['mae_kwh_per_100km_physics_only']:.3f} kWh/100km (vs synthetic truth)")

    pairs = evaluate_pairs(fleet, deliveries, em, a.temp)
    result = assign(pairs, deliveries, fleet)
    asg, queue = result.assignments, result.unassigned
    print("\nASSIGNMENTS")
    for r in asg.itertuples():
        print("  " + r.explanation)
    print("\nREJECTIONS / QUEUE")
    for q in queue.itertuples():
        print(f"  {q.delivery_id}: {q.reason}")
    if a.verbose:
        print("\nPAIR-LEVEL REJECTIONS")
        for r in pairs[~pairs.feasible].itertuples():
            print(f"  {r.delivery_id} x {r.vehicle_id} ({r.model}): {r.reason}")

    after = apply_assignments(fleet, asg)
    alerts = compute_alerts(after, queue, deliveries, em, temp_c=a.temp)
    appts = schedule_appointments(alerts, build_chargers())
    print("\nLOW-BATTERY ALERTS")
    for r in alerts.itertuples():
        print(f"  {r.vehicle_id} ({r.model}) SoC {r.soc_after_assignment_pct:.0f}% | {r.trigger} | "
              f"pending {r.pending_deliveries or '-'} | priority {r.priority_score:.3f}")
    print("\nCHARGING APPOINTMENTS")
    for r in appts.itertuples():
        t0 = r.start_time.strftime("%d %b %H:%M") if pd.notna(r.start_time) else "-"
        t1 = r.end_time.strftime("%H:%M") if pd.notna(r.end_time) else "-"
        print(f"  {r.vehicle_id} -> {r.charger_id or '-'} {t0}-{t1} +{r.kWh_to_add} kWh INR {r.estimated_cost} | {r.reason}")

    from stations import assign_stations
    st = assign_stations(alerts, after, set(asg["vehicle_id"]) if len(asg) else set(), a.seed)
    print("\nPUBLIC CHARGING STATIONS (low-battery vehicles that were not dispatched; port availability simulated)")
    for r in st["plan"]:
        print(f"  {r['vehicle_id']} ({r['model']}) SoC {r['soc']:.0f}% -> " + (
            f"{r['station']} [{r['station_id']}] {r['dist_km']} km, ETA {r['eta_min']} min, +{r['kwh']} kWh INR {r['cost']}"
            if r["station_id"] else f"NOT ASSIGNED - {r['reason']}"))
    pd.DataFrame(st["plan"]).to_csv(f"{a.outdir}/station_assignments.csv", index=False)

    fleet.to_csv(f"{a.outdir}/fleet.csv", index=False)
    deliveries.to_csv(f"{a.outdir}/deliveries.csv", index=False)
    pairs.to_csv(f"{a.outdir}/feasibility_log.csv", index=False)
    asg.to_csv(f"{a.outdir}/assignments.csv", index=False)
    queue.to_csv(f"{a.outdir}/unassigned.csv", index=False)
    alerts.drop(columns=["deadlines_list"], errors="ignore").to_csv(f"{a.outdir}/alerts.csv", index=False)
    appts.to_csv(f"{a.outdir}/appointments.csv", index=False)
    if not a.no_plot:
        plot_soc(fleet, after, f"{a.outdir}/soc_before_after.png")

    print("\n" + "=" * 78 + "\nSUMMARY")
    print(f"  Assignment rate        : {len(asg)}/{len(deliveries)} = {len(asg) / max(len(deliveries), 1):.0%}")
    print(f"  Avg remaining SoC      : {asg.soc_after_pct.mean():.1f}% (assigned vehicles, after trip)" if len(asg) else "  Avg remaining SoC      : n/a")
    print(f"  Vehicles flagged       : {len(alerts)}")
    print(f"  Total charging cost    : INR {appts.estimated_cost.sum():.2f} ({appts.kWh_to_add.sum():.1f} kWh)")
    print(f"  Energy model MAE       : {m['mae_kwh_per_100km_hybrid']:.3f} kWh/100km "
          f"(residual {m['residual_mae_kwh_per_km']:.5f} kWh/km, R2 {m['residual_r2']:.3f}; SYNTHETIC data)")
    print(f"  Outputs written to     : {os.path.abspath(a.outdir)}/")
    return 0


# ----------------------------------------------------------------------------- summary
def build_dispatch_command(vehicle_id: str, delivery_id: str) -> dict:
    return {"command": "DISPATCH", "vehicle_id": vehicle_id, "delivery_id": delivery_id}


def cmd_summary(a: argparse.Namespace) -> int:
    pd.set_option("display.width", 200, "display.max_columns", 30)
    s = run_scenario(quiet_catalog(), a.vehicles, a.seed, a.temp, a.deliveries)
    m = s["meta"]
    print("=" * 90 + "\nPARAMETERS\n" + "=" * 90)
    print(f"Region: Bengaluru | now {m['now']} | temp {a.temp} C | seed {a.seed}")
    print(f"Depots   : {', '.join(m['depots'])}\nLocations: {', '.join(m['locations'])}")
    print(f"Rules    : reserve {m['reserve']:.0%}, min SoC after trip {m['minsoc']:.0f}%, road factor {m['road']}, "
          f"service {m['service']:.0f} min\nWeights  : {m['weights']}")
    print("\nFLEET")
    print(pd.DataFrame(s["fleet"]).to_string(index=False))
    print("\nDELIVERIES")
    print(pd.DataFrame(s["deliveries"])[["id", "depot", "drop", "size", "kg", "l", "km", "sla", "from", "to"]].to_string(index=False))
    print("\nSELECTED VEHICLE PER DELIVERY")
    for d in s["deliveries"]:
        x = d["sel"]
        print(f"{d['id']}  {d['depot']} -> {d['drop']}: " + (
            f"{x['v']}  {x['kwh']} kWh, SoC {x['soc0']}% -> {x['soc1']}%, slack {x['slack']} min, cost {x['cost']}"
            if x else f"NOT ASSIGNED - {d['queue']}"))
    print("\nDISPATCH COMMANDS (built, not sent)")
    for d in s["deliveries"]:
        if d["sel"]:
            print("  ", {**build_dispatch_command(d["sel"]["v"], d["id"]), "send": False})
    print(f"\nAssigned {s['assigned']}/{s['total']}")
    return 0


# ----------------------------------------------------------------------------- serve
def trigger_dispatch_command(vehicle_id: str, delivery_id: str) -> dict:
    """THE HOOK: replace the body with your real call (MQTT, REST to a fleet platform, SMS, ...).
    For now it appends the command to output/dispatch_log.jsonl."""
    cmd = {**build_dispatch_command(vehicle_id, delivery_id), "sent_at": datetime.now().isoformat(timespec="seconds")}
    LOG.parent.mkdir(exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(cmd) + "\n")
    return cmd


def cmd_serve(a: argparse.Namespace) -> int:
    from flask import Flask, abort, jsonify, request, send_file
    app = Flask(__name__)
    catalog = quiet_catalog()

    @lru_cache(maxsize=64)                                   # identical requests are answered instantly
    def cached(n_veh: int, n_del: int, seed: int, temp: float) -> dict:
        return run_scenario(catalog, n_veh, seed, temp, n_del)

    def num(name, default, lo, hi, cast=int):
        try:
            v = cast(request.args.get(name, default))
        except ValueError:
            v = default
        return max(lo, min(hi, v))

    @lru_cache(maxsize=16)
    def cached_compare(n_veh: int, n_del: int, seed: int, temp: float, n_seeds: int) -> dict:
        from compare import compare_json
        return compare_json(catalog, n_veh, n_del, n_seeds, temp, seed)

    @app.get("/api/compare")
    def compare_api():
        try:
            return jsonify(cached_compare(num("vehicles", 20, 1, 60), num("deliveries", 30, 1, 60), num("seed", 42, 0, 99999),
                                          num("temp", config.AMBIENT_TEMP_C, -5, 50, float), num("scenarios", 10, 1, 30)))
        except Exception as exc:                              # show the real reason in the dashboard and the terminal
            import traceback
            traceback.print_exc()
            return jsonify(error=f"{type(exc).__name__}: {exc}"), 500

    @app.get("/")
    def index():
        return send_file(HERE / "home.html")

    @app.get("/api/locations")
    def locations():
        pts = lambda d: [{"id": i + 1, "name": n, "lat": la, "lon": lo} for i, (n, (la, lo)) in enumerate(d.items())]
        return jsonify(depots=pts(config.DEPOTS), destinations=pts(config.LOCATIONS))

    @app.get("/img/<name>")
    def vehicle_image(name):
        f = HERE / "img" / name
        if f.suffix.lower() not in {".png", ".jpg", ".webp"} or not f.is_file():
            abort(404)
        return send_file(f)

    @app.get("/<name>")                                      # web files in the project folder only (never .py / .csv sources)
    def page(name):
        f = HERE / name
        if f.suffix.lower() not in {".html", ".css", ".js", ".png", ".jpg", ".svg", ".ico"} or not f.is_file():
            abort(404)
        return send_file(f)

    @app.get("/api/dispatch")
    def dispatch():
        return jsonify(cached(num("vehicles", 20, 1, 60), num("deliveries", 6, 1, 30), num("seed", 42, 0, 99999),
                              num("temp", config.AMBIENT_TEMP_C, -5, 50, float)))

    @app.post("/api/dispatch/send")
    def send():
        body = request.get_json(silent=True) or {}
        if not body.get("vehicle_id") or not body.get("delivery_id"):
            return jsonify(error="vehicle_id and delivery_id required"), 400
        return jsonify(trigger_dispatch_command(body["vehicle_id"], body["delivery_id"]))

    print(f"Open http://127.0.0.1:{a.port}")
    app.run(host="127.0.0.1", port=a.port, debug=False)
    return 0


# ----------------------------------------------------------------------------- export
def cmd_export(a: argparse.Namespace) -> int:
    cat = quiet_catalog()
    s = run_scenario(cat, a.vehicles, a.seed, a.temp, a.deliveries)
    from compare import compare_json
    s["compare"] = compare_json(cat, a.vehicles, a.deliveries, 5, a.temp, a.seed)
    html = (HERE / "index.html").read_text(encoding="utf-8").replace("null/*PRELOAD*/", json.dumps(s, separators=(",", ":")))
    out = HERE / "dashboard.html"
    out.write_text(html, encoding="utf-8")
    print(f"Standalone snapshot written: {out} ({len(html) // 1024} KB) - opens without a server, no Dispatch button")
    return 0


# ----------------------------------------------------------------------------- compare
def cmd_compare(a: argparse.Namespace) -> int:
    from compare import run_comparison
    os.makedirs(a.outdir, exist_ok=True)
    summary = run_comparison(quiet_catalog(), a.vehicles, a.deliveries, a.seeds, a.temp, a.outdir, a.seed, a.png)
    pd.set_option("display.width", 200)
    print(f"Manual dispatcher vs optimised dispatch - mean over {a.seeds} scenarios "
          f"({a.vehicles} vehicles, {a.deliveries} deliveries, {a.temp} C)\n")
    print(summary.round(2).to_string())
    print(f"\nCSVs written to {os.path.abspath(a.outdir)}/ (compare_*.csv)" + (" + compare_*.png" if a.png else ""))
    return 0


# ----------------------------------------------------------------------------- CLI
def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="EV fleet dispatch assistant (Bengaluru prototype)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p, veh, dels):
        p.add_argument("--vehicles", type=int, default=veh)
        p.add_argument("--deliveries", type=int, default=dels)
        p.add_argument("--seed", type=int, default=42)
        p.add_argument("--temp", type=float, default=config.AMBIENT_TEMP_C, help="ambient temperature C")

    p = sub.add_parser("run", help="full pipeline with alerts, charging and CSV outputs")
    common(p, 20, 30)
    p.add_argument("--outdir", default="output")
    p.add_argument("--verbose", action="store_true", help="print every pair-level rejection")
    p.add_argument("--plot", dest="no_plot", action="store_false", help="also save soc_before_after.png")
    p.set_defaults(no_plot=True)
    p.set_defaults(fn=cmd_run)
    p = sub.add_parser("summary", help="parameters and selected vehicle per delivery")
    common(p, 10, 6)
    p.set_defaults(fn=cmd_summary)
    p = sub.add_parser("serve", help="live web dashboard")
    p.add_argument("--port", type=int, default=5000)
    p.set_defaults(fn=cmd_serve)
    p = sub.add_parser("export", help="standalone dashboard.html snapshot")
    common(p, 20, 6)
    p.set_defaults(fn=cmd_export)
    p = sub.add_parser("compare", help="manual-dispatcher baseline vs optimised dispatch (charts + CSVs)")
    common(p, 20, 30)
    p.add_argument("--seeds", type=int, default=20, help="number of simulated scenarios (first one uses --seed)")
    p.add_argument("--png", action="store_true", help="also save the charts as PNG files (for reports/slides)")
    p.add_argument("--outdir", default="output")
    p.set_defaults(fn=cmd_compare)
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())
