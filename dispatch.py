"""Dispatch core: vectorised feasibility filter, global assignment (Hungarian) and the shared run_scenario()."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment

import config
from energy_model import HybridEnergyModel, get_model
from simulate import hhmm, haversine_km, load_catalog, nearest_depots, simulate_deliveries, simulate_fleet

BATTERY_CODES = {"BATTERY", "SOC_FLOOR", "RETURN"}
NS = "datetime64[ns]"


# ============================================================================= feasibility
@dataclass
class PairPrep:
    """SoC-independent part of the pair evaluation (energy, distances, speeds). Reusable across SoC scenarios."""
    fleet: pd.DataFrame
    deliveries: pd.DataFrame
    e_dh: np.ndarray      # (V, D) kWh deadhead leg
    e_del: np.ndarray     # (V, D) kWh delivery leg
    e_ret: np.ndarray     # (V, D) kWh return leg (depends on the vehicle's consumption)
    dh_km: np.ndarray     # (V, D)
    ret_km: np.ndarray    # (D,)
    depot: np.ndarray     # (D,)
    speed: np.ndarray     # (V,)


def prepare_pairs(fleet: pd.DataFrame, deliveries: pd.DataFrame, energy_model: HybridEnergyModel,
                  temp_c: float = config.AMBIENT_TEMP_C) -> PairPrep:
    """Compute distances and leg energies for every vehicle x delivery pair (one batched model call)."""
    V, D = len(fleet), len(deliveries)
    col = lambda name: fleet[name].to_numpy(float)[:, None]          # (V,1)
    row = lambda name: deliveries[name].to_numpy(float)[None, :]     # (1,D)
    speed = np.minimum(fleet["vehicle_class"].map(config.AVG_SPEED_KMH).to_numpy(float),
                       fleet["max_speed_kmh"].to_numpy(float))
    dh_km = haversine_km(col("lat"), col("lon"), row("pickup_lat"), row("pickup_lon")) * config.ROAD_FACTOR
    depot, ret_km = nearest_depots(deliveries["drop_lat"].to_numpy(float), deliveries["drop_lon"].to_numpy(float))

    full = lambda a: np.broadcast_to(a, (V, D)).ravel()
    common = dict(base_e100=full(col("energy_kwh_per_100km")), payload_kg=full(col("payload_kg")),
                  avg_speed_kmh=full(speed[:, None]), temp_c=temp_c, soh_pct=full(col("soh_pct")))
    cur = full(col("current_load_kg"))
    w = full(row("package_weight_kg"))
    legs = pd.concat([
        pd.DataFrame({**common, "load_kg": cur, "gradient_pct": 0.0, "distance_km": np.maximum(dh_km.ravel(), 0.05)}),
        pd.DataFrame({**common, "load_kg": cur + w, "gradient_pct": full(row("route_gradient_pct")),
                      "distance_km": np.maximum(full(row("distance_km")), 0.05)}),
        pd.DataFrame({**common, "load_kg": 0.0, "gradient_pct": 0.0, "distance_km": np.maximum(full(ret_km[None, :]), 0.05)}),
    ], ignore_index=True)
    kwh = energy_model.predict(legs)["kwh_per_km"].to_numpy() * legs["distance_km"].to_numpy()
    n = V * D
    return PairPrep(fleet, deliveries, kwh[:n].reshape(V, D), kwh[n:2 * n].reshape(V, D),
                    kwh[2 * n:].reshape(V, D), dh_km, ret_km, depot, speed)


def evaluate_pairs(fleet: pd.DataFrame, deliveries: pd.DataFrame, energy_model: HybridEnergyModel,
                   temp_c: float = config.AMBIENT_TEMP_C, soc_override: float | None = None,
                   reserve_margin: float = config.RESERVE_MARGIN, min_soc_after: float = config.MIN_SOC_AFTER_PCT,
                   prep: PairPrep | None = None) -> pd.DataFrame:
    """Evaluate all vehicle-delivery pairs (vectorised).

    Rules (first failing rule gives ``reason``; all failing codes kept in ``fail_codes``): status, payload, volume,
    battery (energy*(1+margin) <= usable kWh), min SoC after trip, return leg to nearest depot, time window, shift.
    Pass ``prep`` (from prepare_pairs) to re-evaluate the same pairs at another SoC without recomputing energy.
    """
    p = prep or prepare_pairs(fleet, deliveries, energy_model, temp_c)
    f, d = p.fleet, p.deliveries
    V, D = len(f), len(d)
    c = lambda name: f[name].to_numpy(float)[:, None]
    r = lambda name: d[name].to_numpy(float)[None, :]

    soc = c("current_soc_pct") if soc_override is None else np.full((V, 1), float(soc_override))
    usable_full = (f["battery_kwh"].to_numpy(float) * f["soh_pct"].to_numpy(float) / 100.0)[:, None]
    usable_now = usable_full * soc / 100.0
    energy = p.e_dh + p.e_del
    needed = energy * (1 + reserve_margin)
    remaining = usable_now - energy
    soc_after = remaining / usable_full * 100.0
    soc_depot = (remaining - p.e_ret) / usable_full * 100.0
    speed = p.speed[:, None]
    trip_min = (p.dh_km + r("distance_km")) / speed * 60.0 + config.SERVICE_TIME_MIN
    ret_min = p.ret_km[None, :] / speed * 60.0
    start = pd.to_datetime(f["available_from"]).to_numpy().astype(NS)[:, None]
    finish = start + np.round(trip_min * 60e9).astype("int64").astype("timedelta64[ns]")
    wend = pd.to_datetime(d["time_window_end"]).to_numpy().astype(NS)[None, :]
    one_min = np.timedelta64(1, "m")
    slack = (wend - finish) / one_min
    shift_end = pd.to_datetime(f["shift_end_time"]).to_numpy().astype(NS)[:, None]
    shift_slack = (shift_end - (finish + np.round(ret_min * 60e9).astype("int64").astype("timedelta64[ns]"))) / one_min
    util = np.maximum(r("package_weight_kg") / c("payload_kg"), r("package_volume_l") / c("cargo_volume_l"))
    free_payload = c("payload_kg") - c("current_load_kg")
    ret_need = p.e_ret * (1 + reserve_margin)

    masks = {
        "STATUS": np.broadcast_to((f["status"] != "available").to_numpy()[:, None], (V, D)),
        "PAYLOAD": r("package_weight_kg") > free_payload,
        "VOLUME": r("package_volume_l") > c("cargo_volume_l"),
        "BATTERY": needed > usable_now,
        "SOC_FLOOR": soc_after < min_soc_after,
        "RETURN": remaining < ret_need,
        "TIME_WINDOW": finish > wend,
        "SHIFT": shift_slack < 0,
    }
    codes = list(masks)
    fail = np.stack([np.broadcast_to(masks[k], (V, D)) for k in codes])        # (8, V, D)
    feasible = ~fail.any(axis=0)

    reason = np.full(V * D, "feasible", dtype=object)
    fail_codes = np.full(V * D, "", dtype=object)
    status = f["status"].to_numpy()
    for vi, di in zip(*np.nonzero(~feasible)):
        msgs = []
        for k, code in enumerate(codes):
            if not fail[k, vi, di]:
                continue
            msgs.append((code, {
                "STATUS": lambda: f"rejected: vehicle status is '{status[vi]}'",
                "PAYLOAD": lambda: f"rejected: weight {d.package_weight_kg.iat[di]:.1f} kg exceeds payload {free_payload[vi, 0]:.1f} kg",
                "VOLUME": lambda: f"rejected: volume {d.package_volume_l.iat[di]:.0f} L exceeds cargo {f.cargo_volume_l.iat[vi]:.0f} L",
                "BATTERY": lambda: f"rejected: needs {needed[vi, di]:.2f} kWh, has {usable_now[vi, 0]:.2f} kWh usable",
                "SOC_FLOOR": lambda: f"rejected: would end at {soc_after[vi, di]:.1f}% SoC (minimum {min_soc_after:.0f}%)",
                "RETURN": lambda: f"rejected: return leg to {p.depot[di]} depot needs {ret_need[vi, di]:.2f} kWh, "
                                  f"only {max(remaining[vi, di], 0):.2f} kWh left after trip",
                "TIME_WINDOW": lambda: f"rejected: earliest finish {hhmm(pd.Timestamp(finish[vi, di]))} is after window end "
                                       f"{hhmm(pd.Timestamp(wend[0, di]))}",
                "SHIFT": lambda: f"rejected: shift ends {hhmm(pd.Timestamp(shift_end[vi, 0]))}, trip + return ends "
                                 f"{hhmm(pd.Timestamp(finish[vi, di] + np.timedelta64(int(round(ret_min[vi, di] * 60e9)), 'ns')))}",
            }[code]))
        i = vi * D + di
        reason[i] = msgs[0][1]()
        fail_codes[i] = ",".join(c_ for c_, _ in msgs)

    flat = lambda a: np.broadcast_to(a, (V, D)).ravel()
    return pd.DataFrame({
        "vehicle_id": np.repeat(f["vehicle_id"].to_numpy(), D), "delivery_id": np.tile(d["delivery_id"].to_numpy(), V),
        "model": np.repeat(f["model"].to_numpy(), D), "vehicle_class": np.repeat(f["vehicle_class"].to_numpy(), D),
        "feasible": feasible.ravel(), "reason": reason, "fail_codes": fail_codes,
        "energy_kwh": flat(energy), "return_kwh": flat(p.e_ret), "needed_kwh": flat(needed),
        "usable_kwh": flat(usable_now), "soc_before_pct": flat(soc),
        "soc_after_pct": flat(soc_after), "soc_at_depot_pct": flat(soc_depot),
        "trip_min": flat(trip_min), "return_min": flat(ret_min), "finish_time": pd.to_datetime(finish.ravel()),
        "slack_min": flat(slack), "load_util": flat(util), "deadhead_km": flat(p.dh_km),
        "delivery_km": flat(r("distance_km")), "return_km": flat(p.ret_km[None, :]),
        "return_depot": np.tile(p.depot, V),
    })


def only_battery_blocked(fail_codes: str) -> bool:
    """True if every failing rule is a battery-related one (so charging would unblock the pair)."""
    codes = {c for c in str(fail_codes).split(",") if c}
    return bool(codes) and codes <= BATTERY_CODES


# ============================================================================= assignment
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
    """Top-3 reasons the chosen vehicle won, and why the runner-up lost (see README for the two modes)."""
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
    """Solve the global one-vehicle-per-delivery assignment (infeasible cells cost BIG_COST and are dropped)."""
    sp = score_pairs(pairs, deliveries, weights)
    vids, dids = fleet["vehicle_id"].tolist(), deliveries["delivery_id"].tolist()
    vi, di = {v: i for i, v in enumerate(vids)}, {d: i for i, d in enumerate(dids)}
    by_d = {k: g for k, g in sp.groupby("delivery_id", sort=False)}          # one split instead of many filters

    cost = np.full((len(dids), len(vids)), config.BIG_COST)
    fz = sp[sp["feasible"]]
    bonus = np.where(fz["sla_priority"] == "express", config.EXPRESS_BONUS, 0.0)
    cost[fz["delivery_id"].map(di).to_numpy(), fz["vehicle_id"].map(vi).to_numpy()] = fz["total_cost"].to_numpy() - bonus
    rows, cols = linear_sum_assignment(cost)
    chosen = [(dids[r], vids[c]) for r, c in zip(rows, cols) if cost[r, c] < config.BIG_COST]
    taken = {v: d for d, v in chosen}
    chosen_d = {d for d, _ in chosen}

    out = []
    for d_id, v_id in chosen:
        sub = by_d[d_id]
        sub = sub[sub.feasible].sort_values("total_cost")
        win = sub[sub.vehicle_id == v_id].iloc[0]
        others = sub[sub.vehicle_id != v_id]
        runner = others.iloc[0] if len(others) else None
        swap_note = None
        if runner is not None and runner.total_cost < win.total_cost:
            h = taken.get(runner.vehicle_id)
            if h is None:
                swap_note = "it was not free"
            else:
                hd = by_d[h]
                back = hd[hd.vehicle_id == v_id]
                if len(back) and bool(back.iloc[0].feasible):
                    cur_h = hd[hd.vehicle_id == runner.vehicle_id].iloc[0].total_cost
                    delta = (runner.total_cost + back.iloc[0].total_cost) - (win.total_cost + cur_h)
                    swap_note = f"{runner.vehicle_id} serves {h}, and swapping would raise total cost by {delta:+.3f}"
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
        if d_id in chosen_d:
            continue
        sub = by_d[d_id]
        feas = sub[sub.feasible]
        if len(feas):
            holders = ", ".join(sorted(f"{v}" for v in feas.vehicle_id))
            reason = (f"queued: {len(feas)} feasible vehicle(s) ({holders}) all taken by other deliveries "
                      f"in the global optimum")
        else:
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
    """Fleet state after trips: assigned vehicles sit at the nearest depot with the SoC they arrive with."""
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


# ============================================================================= shared scenario runner
def _r(x, n=2):
    return round(float(x), n)


def run_scenario(catalog: pd.DataFrame, n_veh: int, seed: int, temp: float, n_del: int = 6) -> dict:
    """Run the whole pipeline once and return JSON-ready results (used by the web server, summary and export)."""
    from charging import build_chargers, compute_alerts, schedule_appointments   # lazy import: charging imports dispatch
    fleet = simulate_fleet(n_veh, catalog, seed)
    dels = simulate_deliveries(n_del, seed + 1)
    em = get_model(catalog, seed)
    pairs = evaluate_pairs(fleet, dels, em, temp)
    res = assign(pairs, dels, fleet)
    sp = res.scored_pairs
    # planned recharge of flagged vehicles after this dispatch (same logic as `app.py run`)
    after = apply_assignments(fleet, res.assignments)
    alerts = compute_alerts(after, res.unassigned, dels, em, temp_c=temp)
    appts = schedule_appointments(alerts, build_chargers())
    appts = appts[appts["charger_id"] != ""]
    c_kwh, c_cost = float(appts["kWh_to_add"].sum()), float(appts["estimated_cost"].sum())
    charging = {"cost": _r(c_cost), "kwh": _r(c_kwh), "vehicles": int(len(appts)),
                "inr_per_kwh": _r(c_cost / c_kwh) if c_kwh else 0.0}
    asg = {a.delivery_id: a for a in res.assignments.itertuples()}
    from stations import assign_stations                                              # lazy import: stations imports charging
    st = assign_stations(alerts, after, {a.vehicle_id for a in asg.values()}, seed)   # low-battery, non-dispatched -> stations
    queue = res.unassigned.set_index("delivery_id")["reason"].to_dict()
    cands_by_d = {k: g.sort_values(["feasible", "total_cost"], ascending=[False, True]) for k, g in sp.groupby("delivery_id")}
    out_d = []
    for d in dels.itertuples():
        a = asg.get(d.delivery_id)
        out_d.append({
            "id": d.delivery_id, "depot": d.pickup_depot, "drop": d.drop_location, "size": d.size_class,
            "kg": _r(d.package_weight_kg, 1), "l": _r(d.package_volume_l, 0), "km": _r(d.distance_km),
            "sla": d.sla_priority, "from": d.time_window_start.strftime("%H:%M"), "to": d.time_window_end.strftime("%H:%M"),
            "grad": _r(d.route_gradient_pct),
            "sel": None if a is None else {"v": a.vehicle_id, "kwh": _r(a.energy_kwh), "soc0": _r(a.soc_before_pct, 1),
                                           "soc1": _r(a.soc_after_pct, 1), "slack": _r(a.slack_min, 0),
                                           "cost": _r(a.total_cost, 3), "why": a.explanation},
            "queue": None if a is not None else queue[d.delivery_id],
            "cands": [{"v": c.vehicle_id, "m": c.model, "ok": bool(c.feasible), "why": c.reason.replace("rejected: ", ""),
                       "kwh": _r(c.energy_kwh), "soc1": _r(c.soc_after_pct, 1), "slack": _r(c.slack_min, 0),
                       "cost": _r(c.total_cost, 3)} for c in cands_by_d[d.delivery_id].itertuples()],
        })
    out_f = [{"id": v.vehicle_id, "model": v.model, "cls": v.vehicle_class, "status": v.status, "depot": v.depot,
              "soc": _r(v.current_soc_pct, 1), "soh": _r(v.soh_pct, 1), "kwh": _r(v.usable_kwh_now),
              "payload": _r(v.payload_kg, 0)} for v in fleet.itertuples()]
    return {"fleet": out_f, "deliveries": out_d, "assigned": len(asg), "total": len(dels), "charging": charging, "stations": st,
            "params": {"vehicles": n_veh, "deliveries": n_del, "seed": seed, "temp": temp},
            "meta": {"now": config.SIM_START.strftime("%d %b %Y %H:%M"), "depots": list(config.DEPOTS),
                     "locations": list(config.LOCATIONS), "reserve": config.RESERVE_MARGIN,
                     "minsoc": config.MIN_SOC_AFTER_PCT, "road": config.ROAD_FACTOR,
                     "service": config.SERVICE_TIME_MIN, "weights": config.ASSIGN_WEIGHTS}}
