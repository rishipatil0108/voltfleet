"""Global vehicle-to-delivery assignment (Hungarian algorithm) with score breakdowns and explanations."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment

import config

COMPONENTS = ["battery", "fit", "energy_cost", "wear", "slack"]
LABELS = {"battery": "battery left", "fit": "load fit", "energy_cost": "energy cost",
          "wear": "battery wear", "slack": "deadline slack"}


@dataclass
class AssignmentResult:
    """Container for the assignment output."""
    assignments: pd.DataFrame
    unassigned: pd.DataFrame
    scored_pairs: pd.DataFrame


def score_pairs(pairs: pd.DataFrame, deliveries: pd.DataFrame,
                weights: dict[str, float] = config.ASSIGN_WEIGHTS) -> pd.DataFrame:
    """Add normalised cost components (0 = best, 1 = worst) and the weighted total to every pair.

    battery: 1 - SoC left after trip; fit: 1 - load utilisation (oversized vehicle = high cost);
    energy_cost: trip INR / max trip INR over feasible pairs; wear: 0.5*depth-of-discharge + 0.5*knee penalty;
    slack: 1 - slack/SLACK_REF (x EXPRESS_SLACK_MULT for express).
    """
    p = pairs.merge(deliveries[["delivery_id", "sla_priority"]], on="delivery_id", how="left")
    feas = p["feasible"]
    p["energy_inr"] = p["energy_kwh"] * config.ENERGY_TARIFF_INR_PER_KWH
    max_inr = p.loc[feas, "energy_inr"].max() if feas.any() else 1.0
    dod = (p["soc_before_pct"] - p["soc_after_pct"]).clip(0, 100) / 100.0
    knee = ((config.WEAR_KNEE_SOC_PCT - p["soc_after_pct"]).clip(lower=0) / config.WEAR_KNEE_SOC_PCT) ** 2
    mult = np.where(p["sla_priority"] == "express", config.EXPRESS_SLACK_MULT, 1.0)
    p["c_battery"] = 1.0 - (p["soc_after_pct"] / 100.0).clip(0, 1)
    p["c_fit"] = 1.0 - p["load_util"].clip(0, 1)
    p["c_energy_cost"] = p["energy_inr"] / max_inr
    p["c_wear"] = 0.5 * dod + 0.5 * knee
    p["c_slack"] = (1.0 - (p["slack_min"] / config.SLACK_REF_MIN).clip(0, 1)) * mult
    for k in COMPONENTS:
        p[f"w_{k}"] = weights[k] * p[f"c_{k}"]
    p["total_cost"] = p[[f"w_{k}" for k in COMPONENTS]].sum(axis=1)
    return p


def _fmt(k: str, r: pd.Series) -> str:
    return {"battery": f"{r.soc_after_pct:.0f}% SoC left", "fit": f"{r.load_util * 100:.0f}% load utilisation",
            "energy_cost": f"INR {r.energy_inr:.2f} energy", "wear": f"wear {r.c_wear:.2f}",
            "slack": f"{r.slack_min:.0f} min slack"}[k]


def explain(win: pd.Series, runner: pd.Series | None, others: pd.DataFrame, swap_note: str | None) -> str:
    """Top-3 reasons the chosen vehicle won, and why the runner-up lost.

    If the chosen vehicle beats the runner-up outright, reasons are the biggest weighted-score gaps head-to-head.
    If the runner-up is individually cheaper, the global optimum overrode it: reasons are then the chosen
    vehicle's biggest strengths versus the average alternative, and ``swap_note`` explains the displacement.
    """
    head = f"{win.delivery_id} -> {win.vehicle_id} ({win.model}) cost {win.total_cost:.3f}"
    if runner is None:
        return head + " | only feasible vehicle for this delivery"
    head_to_head = runner.total_cost >= win.total_cost
    if head_to_head:
        adv = {k: runner[f"w_{k}"] - win[f"w_{k}"] for k in COMPONENTS}
        ref = runner
        basis = "vs runner-up"
    else:
        adv = {k: others[f"w_{k}"].mean() - win[f"w_{k}"] for k in COMPONENTS}
        ref = None
        basis = "vs average alternative"
    ranked = [k for k in sorted(adv, key=adv.get, reverse=True) if adv[k] > 0.002][:3]
    if not ranked:
        why = "no single component stands out (near-identical alternatives)"
    else:
        def other_val(k: str) -> str:
            if ref is not None:
                return _fmt(k, ref)
            return _fmt(k, others.iloc[(others[f"w_{k}"] - others[f"w_{k}"].mean()).abs().argmin()])
        why = "; ".join(f"{i + 1}) {LABELS[k]}: {_fmt(k, win)} vs {other_val(k)} ({adv[k]:+.3f})"
                        for i, k in enumerate(ranked))
    if head_to_head:
        gaps = {k: runner[f"w_{k}"] - win[f"w_{k}"] for k in COMPONENTS}
        worst = max(gaps, key=gaps.get)
        lost = (f"runner-up {runner.vehicle_id} ({runner.model}) lost: cost {runner.total_cost:.3f} vs "
                f"{win.total_cost:.3f}, mainly on {LABELS[worst]}")
    else:
        lost = (f"runner-up {runner.vehicle_id} ({runner.model}) scores better alone ({runner.total_cost:.3f}) "
                f"but lost in the global optimum: {swap_note}")
    return f"{head} | why it won ({basis}): {why} | {lost}"


def assign(pairs: pd.DataFrame, deliveries: pd.DataFrame, fleet: pd.DataFrame,
           weights: dict[str, float] = config.ASSIGN_WEIGHTS) -> AssignmentResult:
    """Solve the global one-vehicle-per-delivery assignment.

    Infeasible pairs cost BIG_COST; pairs that the solver is forced onto an infeasible cell are dropped,
    leaving those deliveries queued with a reason. Express deliveries get a cost bonus so they win contested vehicles.
    """
    sp = score_pairs(pairs, deliveries, weights)
    vids, dids = fleet["vehicle_id"].tolist(), deliveries["delivery_id"].tolist()
    vi, di = {v: i for i, v in enumerate(vids)}, {d: i for i, d in enumerate(dids)}
    cost = np.full((len(dids), len(vids)), config.BIG_COST)
    for r in sp[sp["feasible"]].itertuples():
        bonus = config.EXPRESS_BONUS if r.sla_priority == "express" else 0.0
        cost[di[r.delivery_id], vi[r.vehicle_id]] = r.total_cost - bonus
    rows, cols = linear_sum_assignment(cost)
    chosen = [(dids[r], vids[c]) for r, c in zip(rows, cols) if cost[r, c] < config.BIG_COST]
    taken = dict((v, d) for d, v in chosen)

    out = []
    for d_id, v_id in chosen:
        sub = sp[(sp.delivery_id == d_id) & sp.feasible].sort_values("total_cost")
        win = sub[sub.vehicle_id == v_id].iloc[0]
        others = sub[sub.vehicle_id != v_id]
        runner = others.iloc[0] if len(others) else None
        swap_note = None
        if runner is not None and runner.total_cost < win.total_cost:
            h = taken.get(runner.vehicle_id)
            back = sp[(sp.delivery_id == h) & (sp.vehicle_id == v_id)]
            if h is None:
                swap_note = "it was not free"
            elif len(back) and bool(back.iloc[0].feasible):
                cur_h = sp[(sp.delivery_id == h) & (sp.vehicle_id == runner.vehicle_id)].iloc[0].total_cost
                delta = (runner.total_cost + back.iloc[0].total_cost) - (win.total_cost + cur_h)
                swap_note = (f"{runner.vehicle_id} serves {h}, and swapping would raise total cost by {delta:+.3f}")
            else:
                why_not = back.iloc[0].reason.replace("rejected: ", "") if len(back) else "not feasible"
                swap_note = f"{runner.vehicle_id} is needed for {h}, which {v_id} cannot serve ({why_not})"
        text = explain(win, runner, others, swap_note)
        row = {"delivery_id": d_id, "vehicle_id": v_id, "model": win.model, "vehicle_class": win.vehicle_class,
               "sla_priority": win.sla_priority, "total_cost": win.total_cost}
        row.update({f"cost_{k}": win[f"w_{k}"] for k in COMPONENTS})
        row.update({f"raw_{k}": win[f"c_{k}"] for k in COMPONENTS})
        row.update({"energy_kwh": win.energy_kwh, "soc_before_pct": win.soc_before_pct,
                    "soc_after_pct": win.soc_after_pct, "soc_at_depot_pct": win.soc_at_depot_pct,
                    "finish_time": win.finish_time, "slack_min": win.slack_min, "return_min": win.return_min,
                    "return_depot": win.return_depot, "runner_up": runner.vehicle_id if runner is not None else "",
                    "explanation": text})
        out.append(row)
    assignments = pd.DataFrame(out)

    queue = []
    for d_id in dids:
        if d_id in {c[0] for c in chosen}:
            continue
        sub = sp[sp.delivery_id == d_id]
        feas = sub[sub.feasible]
        if len(feas):
            holders = ", ".join(sorted(f"{v}" for v in feas.vehicle_id))
            reason = (f"queued: {len(feas)} feasible vehicle(s) ({holders}) all taken by other deliveries "
                      f"in the global optimum")
        else:
            first = sub["reason"].str.replace(r"rejected: ", "", regex=True)
            kinds = sub["fail_codes"].str.split(",").str[0].value_counts()
            parts = ", ".join(f"{n}x {c}" for c, n in kinds.items())
            near = sub[sub.fail_codes.str.contains("BATTERY")].copy()
            ex = ""
            if len(near):
                near["short"] = near["needed_kwh"] - near["usable_kwh"]
                b = near.sort_values("short").iloc[0]
                ex = f" | closest battery miss: {b.vehicle_id} ({b.reason.replace('rejected: ', '')})"
            reason = f"queued: no feasible vehicle (first failing rule per vehicle: {parts}){ex}"
        queue.append({"delivery_id": d_id, "reason": reason})
    return AssignmentResult(assignments, pd.DataFrame(queue, columns=["delivery_id", "reason"]), sp)


def apply_assignments(fleet: pd.DataFrame, assignments: pd.DataFrame) -> pd.DataFrame:
    """Return the fleet state after trips: assigned vehicles sit at the nearest depot with reduced SoC.

    ``available_from`` becomes finish time + return time; SoC is the SoC on arrival at the depot.
    """
    after = fleet.copy()
    after["available_from"] = after["available_from"].astype(object)
    after["soc_before_pct"] = after["current_soc_pct"]
    after["soc_after_pct"] = after["current_soc_pct"]
    for a in assignments.itertuples():
        i = after.index[after.vehicle_id == a.vehicle_id][0]
        after.loc[i, "soc_after_pct"] = a.soc_after_pct
        after.loc[i, "current_soc_pct"] = max(a.soc_at_depot_pct, 0.0)
        after.at[i, "available_from"] = (pd.Timestamp(a.finish_time) + pd.Timedelta(minutes=a.return_min)).ceil("min")
        lat, lon = config.DEPOTS[a.return_depot]
        after.loc[i, "lat"], after.loc[i, "lon"] = lat, lon
    return after
