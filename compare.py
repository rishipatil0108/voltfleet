"""Before/after comparison: manual dispatcher baseline vs the optimised pipeline on identical simulated scenarios."""
from __future__ import annotations

import numpy as np
import pandas as pd

import config
from charging import build_chargers, compute_alerts, schedule_appointments
from dispatch import apply_assignments, assign, evaluate_pairs
from energy_model import get_model
from manual_baseline import manual_assign, manual_charging
from simulate import simulate_deliveries, simulate_fleet

METHODS = ("Manual", "Optimised")
KNEE = config.WEAR_KNEE_SOC_PCT


def _peak_share(appts: pd.DataFrame) -> float:
    """Share of charging energy delivered in the peak-tariff window."""
    if appts.empty:
        return 0.0
    tot = peak = 0.0
    for a in appts.itertuples():
        m = _minutes(a.start_time, a.end_time)
        if len(m) == 0:
            continue
        per = a.kWh_to_add / len(m)
        tot += a.kWh_to_add
        h = np.asarray(m.hour)
        peak += per * ((h >= config.PEAK_HOURS[0]) & (h < config.PEAK_HOURS[1])).sum()
    return 100.0 * peak / tot if tot else 0.0


def _metrics(asg: pd.DataFrame, appts: pd.DataFrame, n_del: int) -> dict:
    ok = asg[asg["outcome"] == "ok"] if len(asg) else asg
    kwh, cost = (appts["kWh_to_add"].sum(), appts["estimated_cost"].sum()) if len(appts) else (0.0, 0.0)
    return {
        "served_pct": 100.0 * len(ok) / max(n_del, 1),
        "failed_dispatches": int((asg["outcome"] != "ok").sum()) if len(asg) else 0,
        "avg_soc_left_pct": float(asg["soc_after_pct"].mean()) if len(asg) else np.nan,
        "below_knee": int((asg["soc_after_pct"] < KNEE).sum()) if len(asg) else 0,
        "energy_per_served_kwh": float(ok["energy_kwh"].sum() / len(ok)) if len(ok) else np.nan,
        "charge_kwh": float(kwh), "charge_cost_inr": float(cost),
        "inr_per_kwh": float(cost / kwh) if kwh else np.nan,
        "peak_share_pct": _peak_share(appts),
    }


def run_seed(catalog: pd.DataFrame, n_veh: int, n_del: int, seed: int, temp: float, em) -> dict:
    """Run both methods on the same fleet and deliveries."""
    fleet = simulate_fleet(n_veh, catalog, seed)
    dels = simulate_deliveries(n_del, seed + 1)
    pairs = evaluate_pairs(fleet, dels, em, temp)
    # manual
    m_asg, _ = manual_assign(pairs, dels, fleet, seed)
    m_after = apply_assignments(fleet, m_asg)
    m_app = manual_charging(m_after, build_chargers())
    # optimised
    res = assign(pairs, dels, fleet)
    o_asg = res.assignments.assign(outcome="ok", fail_codes="")
    o_after = apply_assignments(fleet, res.assignments)
    alerts = compute_alerts(o_after, res.unassigned, dels, em, temp_c=temp)
    o_app = schedule_appointments(alerts, build_chargers())
    o_app = o_app[o_app["charger_id"] != ""].dropna(subset=["start_time"])
    return {"metrics": {"Manual": _metrics(m_asg, m_app, n_del), "Optimised": _metrics(o_asg, o_app, n_del)},
            "fleet": fleet, "after": {"Manual": m_after, "Optimised": o_after}, "appts": {"Manual": m_app, "Optimised": o_app}}


# ----------------------------------------------------------------------------- charts (matplotlib, bar charts only)
import io
import re

from matplotlib.figure import Figure   # no pyplot: safe to use from the Flask server threads

PANELS = [("served_pct", "Deliveries served on time (%)", "higher is better"),
          ("failed_dispatches", "Failed dispatches (count)", "lower is better"),
          ("avg_soc_left_pct", "Avg SoC left after trip (%)", "higher is better"),
          ("below_knee", f"Trips ending below {KNEE:.0f}% SoC", "lower is better"),
          ("inr_per_kwh", "Charging cost (INR per kWh)", "lower is better"),
          ("peak_share_pct", "Charging energy in peak hours (%)", "lower is better")]
COL = {"Manual": "#d97706", "Optimised": "#0f766e"}


def fig_metrics(df: pd.DataFrame, n_seeds: int) -> Figure:
    """Six grouped bar panels: mean over scenarios, error bars = standard deviation."""
    fig = Figure(figsize=(13, 7))
    for ax, (k, title, note) in zip(fig.subplots(2, 3).ravel(), PANELS):
        mean = [df[df.method == m][k].mean() for m in METHODS]
        err = [df[df.method == m][k].std(ddof=0) for m in METHODS]
        ax.bar(METHODS, mean, yerr=err, capsize=5, color=[COL[m] for m in METHODS], width=0.6)
        for i, (v, e) in enumerate(zip(mean, err)):
            ax.text(i, v + e, f"{v:.1f}", ha="center", va="bottom", fontsize=9)
        ax.margins(y=0.15)
        ax.set_ylim(bottom=0)
        ax.set_title(title, fontsize=10)
        ax.set_xlabel(note, fontsize=8, color="gray")
    fig.suptitle(f"Manual dispatcher vs optimised dispatch - mean over {n_seeds} simulated scenario(s), error bars = std dev")
    fig.tight_layout()
    return fig


def _minutes(start, end) -> pd.DatetimeIndex:
    """One timestamp per minute in [start, end) - works on old and new pandas."""
    return pd.date_range(pd.Timestamp(start), pd.Timestamp(end) - pd.Timedelta(minutes=1), freq="1min")


def _hourly_kwh(appts: pd.DataFrame) -> np.ndarray:
    """Energy delivered (kWh) in each clock hour 0-23, summed over the sessions given."""
    out = np.zeros(24)
    for a in appts.itertuples():
        m = _minutes(a.start_time, a.end_time)
        if len(m):
            np.add.at(out, np.asarray(m.hour), a.kWh_to_add / len(m))
    return out


def fig_load(hourly: dict, n_seeds: int) -> Figure:
    """Grouped bars: average energy charged per clock hour, with the peak-tariff window shaded."""
    fig = Figure(figsize=(13, 4.2))
    ax = fig.subplots()
    x = np.arange(24)
    ax.axvspan(config.PEAK_HOURS[0] - 0.5, config.PEAK_HOURS[1] - 0.5, color="red", alpha=0.08,
               label=f"peak tariff ({config.PEAK_HOURS[0]}:00-{config.PEAK_HOURS[1]}:00)")
    for i, m in enumerate(METHODS):
        ax.bar(x + (i - 0.5) * 0.4, hourly[m], 0.4, label=m, color=COL[m])
    ax.set_xticks(x)
    ax.set_xticklabels([f"{h:02d}" for h in x], fontsize=8)
    ax.set_xlabel("Clock hour")
    ax.set_ylabel("Energy charged (kWh per hour)")
    ax.set_title(f"When the fleet charges - average of {n_seeds} scenario(s)")
    ax.legend()
    fig.tight_layout()
    return fig


def fig_soc(fleet: pd.DataFrame, after: dict, seed: int) -> Figure:
    """Per-vehicle grouped bars (before / manual / optimised) for vehicles dispatched by either method."""
    base = fleet.set_index("vehicle_id")["current_soc_pct"]
    end = {m: after[m].set_index("vehicle_id")["soc_after_pct"] for m in METHODS}
    moved = [v for v in base.index if any(end[m][v] != base[v] for m in METHODS)]
    fig = Figure(figsize=(13, 4.5))
    ax = fig.subplots()
    x = np.arange(len(moved))
    ax.bar(x - 0.27, [base[v] for v in moved], 0.27, label="before", color="#94a3b8")
    for i, m in enumerate(METHODS):
        ax.bar(x + i * 0.27, [max(end[m][v], 0) for v in moved], 0.27, label=f"{m} (end of trip)", color=COL[m])
    ax.axhline(KNEE, color="red", ls="--", lw=1, label=f"wear knee {KNEE:.0f}%")
    ax.set_xticks(x)
    ax.set_xticklabels(moved, rotation=90, fontsize=8)
    ax.set_ylabel("SoC (%)")
    ax.set_title(f"SoC of dispatched vehicles, scenario seed {seed} (bar at 0 = battery ran out)")
    ax.set_ylim(0, max(base[moved].max(), 100 if not moved else 0) * 1.18 if moved else 100)
    ax.legend(fontsize=8, ncol=4, loc="upper center")
    fig.tight_layout()
    return fig


def fig_svg(fig: Figure, salt: str) -> str:
    """Render a figure to an inline-embeddable <svg> string (no files, no images, text stays text)."""
    buf = io.StringIO()
    with matplotlib.rc_context({"svg.fonttype": "none", "svg.hashsalt": salt, "font.family": "sans-serif"}):
        fig.savefig(buf, format="svg")
    svg = buf.getvalue()
    svg = svg[svg.index("<svg"):]
    svg = re.sub(r"<style[^>]*>.*?</style>", "", svg, flags=re.S)          # matplotlib's global '*' rule would leak into the page
    return re.sub(r'(<svg[^>]*?)\swidth="[^"]*"\s+height="[^"]*"', r'\1 width="100%"', svg, count=1)


import matplotlib   # noqa: E402  (placed after helpers; Agg is only needed for PNG files)


def _collect(catalog: pd.DataFrame, n_veh: int, n_del: int, n_seeds: int, temp: float, first_seed: int):
    """Run both methods on n_seeds scenarios -> (per-seed metrics frame, first scenario details, mean hourly charging)."""
    em = get_model(catalog, first_seed)
    rows, first, hourly = [], None, {m: np.zeros(24) for m in METHODS}
    for s in range(first_seed, first_seed + n_seeds):
        r = run_seed(catalog, n_veh, n_del, s, temp, em)
        first = first or r
        for m in METHODS:
            rows.append({"seed": s, "method": m, **r["metrics"][m]})
            hourly[m] += _hourly_kwh(r["appts"][m]) / n_seeds
    return pd.DataFrame(rows), first, hourly


def run_comparison(catalog: pd.DataFrame, n_veh: int, n_del: int, n_seeds: int, temp: float, outdir: str,
                   first_seed: int = 42, png: bool = False) -> pd.DataFrame:
    """CLI: write compare_*.csv to ``outdir`` (and compare_*.png only when ``png`` is True)."""
    matplotlib.use("Agg")
    df, first, hourly = _collect(catalog, n_veh, n_del, n_seeds, temp, first_seed)
    df.to_csv(f"{outdir}/compare_per_seed.csv", index=False)
    summary = df.drop(columns="seed").groupby("method").mean().loc[list(METHODS)].T
    summary.to_csv(f"{outdir}/compare_summary.csv")
    if png:
        fig_metrics(df, n_seeds).savefig(f"{outdir}/compare_metrics.png", dpi=130)
        fig_load(hourly, n_seeds).savefig(f"{outdir}/compare_charger_load.png", dpi=130)
        fig_soc(first["fleet"], first["after"], first_seed).savefig(f"{outdir}/compare_soc.png", dpi=130)
    return summary


def compare_json(catalog: pd.DataFrame, n_veh: int, n_del: int, n_seeds: int, temp: float, first_seed: int = 42) -> dict:
    """Dashboard data: matplotlib charts as inline SVG strings plus a metrics table."""
    df, first, hourly = _collect(catalog, n_veh, n_del, n_seeds, temp, first_seed)
    mean = lambda k, m: _num(df[df.method == m][k].mean())
    labels = [("served_pct", "Deliveries served on time (%)"), ("failed_dispatches", "Failed dispatches"),
              ("avg_soc_left_pct", "Avg SoC left after trip (%)"), ("below_knee", f"Trips ending below {KNEE:.0f}% SoC"),
              ("energy_per_served_kwh", "Energy per served delivery (kWh)"), ("charge_kwh", "Energy charged (kWh)"),
              ("charge_cost_inr", "Charging cost (INR)"), ("inr_per_kwh", "Charging cost (INR/kWh)"),
              ("peak_share_pct", "Charging energy in peak hours (%)")]
    return {"n_seeds": n_seeds, "first_seed": first_seed,
            "table": [{"label": lab, "manual": mean(k, "Manual"), "optimised": mean(k, "Optimised")} for k, lab in labels],
            "figs": {"metrics": fig_svg(fig_metrics(df, n_seeds), "m"), "load": fig_svg(fig_load(hourly, n_seeds), "l"),
                     "soc": fig_svg(fig_soc(first["fleet"], first["after"], first_seed), "s")}}


def _num(x):
    x = float(x)
    return None if np.isnan(x) else round(x, 2)
