"""Low-battery alerts, service-priority scoring and charging-appointment scheduling."""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

import config
from energy_model import HybridEnergyModel
from feasibility import evaluate_pairs


@dataclass(frozen=True)
class Charger:
    """A simulated charger."""
    charger_id: str
    type: str
    connector: str
    power_kw: float
    base_tariff: float


def build_chargers() -> list[Charger]:
    """Create the simulated charger bank from config."""
    return [Charger(**c) for c in config.CHARGERS]


def tariff_multiplier(hour: int) -> float:
    """Peak / off-peak multiplier for a clock hour."""
    for s, e, m in config.TARIFF_PERIODS:
        if (s <= hour < e) if s < e else (hour >= s or hour < e):
            return m
    return 1.0


def _tariff_cum(start: datetime, minutes: int) -> np.ndarray:
    """Cumulative tariff multiplier per minute from ``start`` (for O(1) cost of any interval)."""
    mult = np.array([tariff_multiplier((start + timedelta(minutes=i)).hour) for i in range(minutes)])
    return np.concatenate([[0.0], np.cumsum(mult)])


def compute_alerts(fleet_after: pd.DataFrame, unassigned: pd.DataFrame, deliveries: pd.DataFrame,
                   energy_model: HybridEnergyModel, now: datetime = config.SIM_START,
                   temp_c: float = config.AMBIENT_TEMP_C,
                   threshold: float = config.LOW_SOC_THRESHOLD_PCT) -> pd.DataFrame:
    """Flag vehicles and compute their service priority.

    Evaluated on the post-assignment fleet state (assigned vehicles are back at a depot).
    Only vehicles with status 'available' are considered (on_route / charging / maintenance are excluded).
    Trigger LOW_SOC: SoC < threshold. Trigger CANNOT_COVER: at least one queued delivery would be feasible
    at 100% SoC but is blocked now only by the battery rules (the 'likely deliveries' the vehicle cannot cover).
    priority = w_load*norm(kg,L) + w_dist*norm(km) + w_sla*urgency + w_soc*(1-SoC) (last term = tie-breaker).
    """
    cand = fleet_after[fleet_after["status"] == "available"].reset_index(drop=True)
    pend_map: dict[str, pd.DataFrame] = {v: pd.DataFrame() for v in cand["vehicle_id"]}
    q = deliveries[deliveries["delivery_id"].isin(unassigned["delivery_id"])]
    if len(cand) and len(q):
        now_p = evaluate_pairs(cand, q, energy_model, temp_c)
        full_p = evaluate_pairs(cand, q, energy_model, temp_c, soc_override=100.0)
        m = full_p.merge(now_p[["vehicle_id", "delivery_id", "feasible"]], on=["vehicle_id", "delivery_id"],
                         suffixes=("", "_now"))
        blocked = m[m["feasible"] & ~m["feasible_now"]]
        for vid, g in blocked.groupby("vehicle_id"):
            pend_map[vid] = g
    rows = []
    for v in cand.itertuples():
        low = v.current_soc_pct < threshold
        pend = pend_map[v.vehicle_id]
        if not (low or len(pend)):
            continue
        pd_rows = q[q["delivery_id"].isin(pend["delivery_id"])] if len(pend) else q.iloc[0:0]
        urg = 0.0
        for d in pd_rows.itertuples():
            mins = (d.time_window_end - now).total_seconds() / 60.0
            urg = max(urg, (1.0 if d.sla_priority == "express" else 0.5)
                      * (1 - float(np.clip(mins / config.URGENCY_HORIZON_MIN, 0, 1))))
        trig = "+".join(t for t, on in (("LOW_SOC", low), ("CANNOT_COVER_PENDING", len(pend) > 0)) if on)
        rows.append({
            "vehicle_id": v.vehicle_id, "model": v.model, "vehicle_class": v.vehicle_class,
            "soc_now_pct": round(v.soc_before_pct, 1), "soc_after_assignment_pct": round(v.current_soc_pct, 1),
            "trigger": trig, "n_pending": len(pend), "pending_deliveries": ",".join(pd_rows["delivery_id"]),
            "pending_kg": float(pd_rows["package_weight_kg"].sum()), "pending_l": float(pd_rows["package_volume_l"].sum()),
            "pending_km": float(pd_rows["distance_km"].sum()), "sla_urgency": urg,
            "ready_time": v.available_from, "connectors": v.connectors, "usable_kwh_full": v.usable_kwh_full,
            "deadlines_list": [v.available_from + timedelta(minutes=float(s)) for s in pend["slack_min"]] if len(pend) else [],
        })
    al = pd.DataFrame(rows)
    if al.empty:
        return al
    w = config.PRIORITY_WEIGHTS

    def norm(s: pd.Series) -> pd.Series:
        return s / s.max() if s.max() > 0 else s * 0.0

    load_n = 0.5 * norm(al["pending_kg"]) + 0.5 * norm(al["pending_l"])
    al["priority_score"] = (w["load"] * load_n + w["distance"] * norm(al["pending_km"]) + w["sla"] * al["sla_urgency"]
                            + w["soc_tiebreak"] * (1 - al["soc_after_assignment_pct"] / 100.0)).round(4)
    return al.sort_values("priority_score", ascending=False).reset_index(drop=True)


def schedule_appointments(alerts: pd.DataFrame, chargers: list[Charger], now: datetime = config.SIM_START
                          ) -> pd.DataFrame:
    """Schedule flagged vehicles (highest priority first) into non-overlapping charger slots.

    Charge time = kWh / min(charger kW, vehicle max kW). Among slots that meet the vehicle's deadline, the
    cheapest (peak / off-peak aware) is chosen, ties -> earliest. If no slot meets the deadline the earliest
    finishing slot is used and flagged.
    """
    cols = ["vehicle_id", "charger_id", "start_time", "end_time", "kWh_to_add", "estimated_cost",
            "priority_score", "reason"]
    if alerts.empty:
        return pd.DataFrame(columns=cols)
    horizon = config.HORIZON_H * 60
    cum = _tariff_cum(now, horizon)
    busy: dict[str, list[tuple[int, int]]] = {c.charger_id: [] for c in chargers}
    buf, step = config.SLOT_BUFFER_MIN, config.SLOT_MIN
    out = []
    for a in alerts.itertuples():
        vconn = set(a.connectors.split("|"))
        comp = [c for c in chargers if c.connector in vconn]
        kwh = max((config.TARGET_SOC_PCT - a.soc_after_assignment_pct) / 100.0 * a.usable_kwh_full, 0.1)
        vmax = config.VEHICLE_MAX_CHARGE_KW[a.vehicle_class]
        ready = max(0, math.ceil((a.ready_time - now).total_seconds() / 60.0 / step) * step)
        dur = {c.charger_id: math.ceil(kwh / min(c.power_kw, vmax) * 60.0) for c in comp}
        if not comp:
            out.append(dict(zip(cols, [a.vehicle_id, "", pd.NaT, pd.NaT, round(kwh, 2), 0.0, a.priority_score,
                                       "no compatible charger"])))
            continue
        # deadline policy
        note = ""
        min_end = ready + min(dur.values())
        reachable = sorted(int((d - now).total_seconds() / 60.0) for d in a._asdict()["deadlines_list"]
                           if int((d - now).total_seconds() / 60.0) >= min_end)
        if a.n_pending and reachable:
            deadline, why = reachable[0], "deadline = latest finish that still serves earliest pending delivery"
        elif a.n_pending:
            deadline, why = horizon, "pending delivery windows unreachable -> charge ASAP"
        elif a.soc_after_assignment_pct < config.CRITICAL_SOC_PCT:
            deadline, why = ready + int(config.CRITICAL_DEADLINE_H * 60), "critical SoC -> must charge within 3 h"
        else:
            nxt = (now + timedelta(days=1)).replace(hour=config.NEXT_SHIFT_START[0], minute=config.NEXT_SHIFT_START[1])
            deadline, why = int((nxt - now).total_seconds() / 60.0), "ready for next shift (07:00)"
        cands = []
        for c in comp:
            d = dur[c.charger_id]
            for s in range(ready, horizon - d + 1, step):
                e = s + d
                if any(s < b + buf and e + buf > st for st, b in busy[c.charger_id]):
                    continue
                cost = c.base_tariff * kwh * (cum[e] - cum[s]) / (e - s)
                cands.append((c.charger_id, s, e, cost))
        if not cands:
            out.append(dict(zip(cols, [a.vehicle_id, "", pd.NaT, pd.NaT, round(kwh, 2), 0.0, a.priority_score,
                                       "no free slot in planning horizon"])))
            continue
        earliest = min(cands, key=lambda t: (t[1], t[3]))
        ok = [t for t in cands if t[2] <= deadline]
        if ok:
            best = min(ok, key=lambda t: (round(t[3], 2), t[1], t[0]))
        else:
            best = min(cands, key=lambda t: (t[2], t[3]))
            note = " | DEADLINE AT RISK: no slot finishes in time"
        cid, s, e, cost = best
        busy[cid].append((s, e))
        saving = earliest[3] - cost
        timing = ""
        if best[1] > earliest[1] and saving > 0.005:
            timing = f" | starts {(best[1] - earliest[1]) / 60:.1f} h after earliest slot (off-peak tariff / cheaper charger), saves INR {saving:.2f}"
        elif tariff_multiplier((now + timedelta(minutes=s)).hour) < 1.0:
            timing = " | off-peak start"
        out.append({
            "vehicle_id": a.vehicle_id, "charger_id": cid,
            "start_time": now + timedelta(minutes=s), "end_time": now + timedelta(minutes=e),
            "kWh_to_add": round(kwh, 2), "estimated_cost": round(cost, 2), "priority_score": a.priority_score,
            "reason": f"{a.trigger} (SoC {a.soc_after_assignment_pct:.0f}%); pending {a.n_pending} "
                      f"({a.pending_kg:.0f} kg); {why}{timing}{note}",
        })
    return pd.DataFrame(out, columns=cols)
