"""Central configuration: every weight, margin, threshold and placeholder assumption lives here."""
from __future__ import annotations

from datetime import datetime

# ----------------------------------------------------------------------------- global
SIM_START = datetime(2026, 12, 19, 9, 0)      # simulated "now" (dispatch time)
CSV_PATH = "EV_fleet_shortlist_2W_3W.csv"
AMBIENT_TEMP_C = 30.0                         # default ambient temperature (Bengaluru, scenario input)
ROAD_FACTOR = 1.3                             # road distance = haversine * ROAD_FACTOR

# ----------------------------------------------------------------------------- CSV gap filling
RANGE_SAFETY_FACTOR = 0.8                     # stated ranges are optimistic -> range*0.8, consumption/0.8
DEFAULT_MAX_SPEED_KMH = 50.0                  # used when max_speed_kmh is missing in the CSV

# PLACEHOLDER ASSUMPTIONS: payload_kg and cargo_volume_l are EMPTY in the CSV.
PLACEHOLDER_SPECS = {
    "class_defaults": {
        "e-2W": {"payload_kg": 15.0, "cargo_volume_l": 40.0},
        "e-3W": {"payload_kg": 500.0, "cargo_volume_l": 1500.0},
    },
    "model_overrides": {
        "Mahindra Treo Yaari SFT": {"payload_kg": 550.0, "cargo_volume_l": 1500.0},
        "E-ALFA": {"payload_kg": 450.0, "cargo_volume_l": 1400.0},
        "Piaggio Ape E-City": {"payload_kg": 500.0, "cargo_volume_l": 1500.0},
    },
}

# Realistic average urban speed by class (km/h); capped by each vehicle's max speed.
AVG_SPEED_KMH = {"e-2W": 25.0, "e-3W": 20.0}
SERVICE_TIME_MIN = 10.0                       # pickup + handover dwell time per delivery

# ----------------------------------------------------------------------------- fleet simulation
DEPOTS = {                                    # 3 Bengaluru hubs (lat, lon)
    "Whitefield": (12.9698, 77.7500),
    "Electronic City": (12.8452, 77.6602),
    "Yeshwanthpur": (13.0285, 77.5400),
}
# 6 predetermined delivery drop locations (lat, lon) - replaces random distances
LOCATIONS = {
    "Koramangala": (12.9352, 77.6245),
    "Indiranagar": (12.9784, 77.6408),
    "Jayanagar": (12.9250, 77.5938),
    "MG Road": (12.9756, 77.6066),
    "Malleshwaram": (13.0035, 77.5710),
    "HSR Layout": (12.9116, 77.6474),
}
DEPOT_JITTER_DEG = 0.004                      # ~1.3 km spread around a depot
STATUS_PROBS = {"available": 0.70, "on_route": 0.12, "charging": 0.10, "maintenance": 0.08}
SOC_MEAN, SOC_STD, SOC_MIN, SOC_MAX = 55.0, 25.0, 8.0, 100.0
SOH_RANGE = (80.0, 100.0)
SHIFT_END_HOURS = (17, 21)                    # shift end drawn between 17:00 and 21:30

# ----------------------------------------------------------------------------- delivery simulation
EXPRESS_PROB = 0.25
DELIVERY_MIX = {"small": 0.55, "medium": 0.28, "large": 0.17}
DELIVERY_SPECS = {                            # uniform ranges: weight kg, volume L, package count, target road km
    "small": {"weight": (0.5, 5.0), "volume": (2.0, 20.0), "count": (1, 3), "km": (1.5, 12.0)},
    "medium": {"weight": (6.0, 25.0), "volume": (25.0, 90.0), "count": (1, 5), "km": (2.0, 14.0)},
    "large": {"weight": (60.0, 380.0), "volume": (200.0, 1200.0), "count": (4, 20), "km": (3.0, 18.0)},
}
WINDOW_START_OFFSET_MIN = (0, 120)
WINDOW_LENGTH_MIN = {"standard": (90, 270), "express": (60, 120)}
GRADIENT_MEAN_STD = (0.3, 1.2)                # route gradient % (simulated)

# ----------------------------------------------------------------------------- feasibility rules
RESERVE_MARGIN = 0.20                         # energy_needed * (1 + margin) <= usable kWh
MIN_SOC_AFTER_PCT = 15.0                      # minimum SoC left after the trip (of usable capacity)

# ----------------------------------------------------------------------------- energy model
LOAD_SENSITIVITY = 0.35                       # +35 % consumption at full payload
V_OPT_KMH, SPEED_SENSITIVITY = 30.0, 0.25     # U-shaped speed effect around 30 km/h
COLD_BELOW_C, COLD_PER_C = 22.0, 0.008
HOT_ABOVE_C, HOT_PER_C = 32.0, 0.005
# "True world" used ONLY to generate synthetic training data (effects missing from the baseline):
TRUTH_GRADIENT_UP, TRUTH_GRADIENT_DOWN = 0.06, 0.03   # per % gradient (down = regen saving)
TRUTH_SOH_PER_PCT = 0.004                              # extra consumption per SoH % lost
TRUTH_STOPGO_AMP, TRUTH_STOPGO_DIST_KM = 0.12, 6.0     # stop-and-go overhead on short trips
TRUTH_NOISE_STD = 0.03                                 # multiplicative noise
ML_N_SAMPLES = 6000
ML_TEST_SIZE = 0.2
ML_PARAMS = {"n_estimators": 200, "max_depth": 3, "learning_rate": 0.08, "subsample": 0.9}

# ----------------------------------------------------------------------------- assignment
ENERGY_TARIFF_INR_PER_KWH = 9.0               # used to price trip energy in the assignment score
ASSIGN_WEIGHTS = {"battery": 0.30, "fit": 0.25, "energy_cost": 0.15, "wear": 0.15, "slack": 0.15}
WEAR_KNEE_SOC_PCT = 40.0                      # below this SoC after trip, deep-discharge penalty grows (quadratic)
SLACK_REF_MIN = 120.0                         # slack >= this earns zero slack cost
EXPRESS_SLACK_MULT = 1.5                      # slack matters more for express deliveries
EXPRESS_BONUS = 0.5                           # cost reduction so express wins contested vehicles
BIG_COST = 1e6                                # cost of infeasible pairs

# ----------------------------------------------------------------------------- alerts / charging
LOW_SOC_THRESHOLD_PCT = 30.0
CRITICAL_SOC_PCT = 15.0                       # critical vehicles must charge within CRITICAL_DEADLINE_H
CRITICAL_DEADLINE_H = 3.0
NEXT_SHIFT_START = (7, 0)                     # deadline for non-urgent vehicles: 07:00 next day
URGENCY_HORIZON_MIN = 360.0
PRIORITY_WEIGHTS = {"load": 0.4, "distance": 0.2, "sla": 0.4, "soc_tiebreak": 0.05}
TARGET_SOC_PCT = 90.0
VEHICLE_MAX_CHARGE_KW = {"e-2W": 3.3, "e-3W": 10.0}
SLOT_MIN = 15
SLOT_BUFFER_MIN = 5                           # plug-in/plug-out gap between sessions on a charger
HORIZON_H = 36
CHARGERS = [                                  # simulated charger bank (4 chargers, AC + DC mix)
    {"charger_id": "CH-1", "type": "AC", "connector": "Bharat AC001", "power_kw": 3.3, "base_tariff": 8.5},
    {"charger_id": "CH-2", "type": "AC", "connector": "LEV AC", "power_kw": 3.3, "base_tariff": 8.5},
    {"charger_id": "CH-3", "type": "AC", "connector": "Type-II AC", "power_kw": 7.4, "base_tariff": 10.0},
    {"charger_id": "CH-4", "type": "DC", "connector": "Bharat DC001", "power_kw": 15.0, "base_tariff": 14.0},
]
TARIFF_PERIODS = [                            # (start_hour, end_hour, multiplier); wraps past midnight
    (18, 22, 1.25),   # peak
    (22, 6, 0.75),    # off-peak
]

# ----------------------------------------------------------------------------- manual-dispatcher baseline (compare.py)
# Rules that imitate a fleet manager working by hand, without optimisation software.
MANUAL_MIN_SOC_PCT = 30.0                     # manager skips any vehicle that "looks" below this SoC (rule of thumb)
MANUAL_SOC_NOISE_PCT = 5.0                    # SoC the manager sees = true SoC + N(0, noise) (stale / eyeballed readings)
MANUAL_RANDOM_PICK_PROB = 0.15                # share of decisions where a not-nearest eligible vehicle is picked (human noise)
MANUAL_PLUG_SOC_PCT = 60.0                    # at end of shift the manager plugs in every vehicle below this SoC
MANUAL_URGENT_SOC_PCT = 20.0                  # vehicles below this are plugged in immediately instead of at shift end
PEAK_HOURS = (18, 22)                         # peak-tariff window used in the comparison metrics

# ----------------------------------------------------------------------------- public charging stations (low-battery routing)
# No live port data exists, so availability is SIMULATED (see stations.py): each port is free with this probability.
STATION_FREE_PORT_PROB = 0.55
STATION_REACH_MARGIN = 1.15                   # vehicle must hold energy_to_station * margin to be sent to a station
STATION_TARIFF_INR_PER_KWH = 18.0             # public-station price before the peak / off-peak multiplier
