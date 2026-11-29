"""Instrument plausibility hints. These findings carry no severity floor."""
from .config import config
from .evidence import finding, observed, runs


def advisories(rows):
    p = config("policy")
    hints = []
    for key in p["always_decisive"]:
        gaps = runs(rows, lambda r: not observed(r[key]))
        if any(len(g) >= p["gap_slots"] for g in gaps):
            hints.append(finding("sensor", key, "ROUTINE", f"{key} dropout; verify against the packet log."))
        length = 1
        for left, right in zip(rows, rows[1:]):
            length = length + 1 if observed(right[key]) and right[key] == left[key] else 1
            if length == p["flatline_samples"]:
                hints.append(finding("sensor", key, "ROUTINE",
                                     f"{key} flatline; compare with an independent sensor or operating state."))
                break
    for key, jump in p["spike_min_jump"].items():
        for before, middle, after in zip(rows, rows[1:], rows[2:]):
            a, b, c = before[key], middle[key], after[key]
            if not all(observed(v) for v in (a,b,c)):
                continue
            if abs(a-c) <= p["spike_neighbor_tolerance"][key] and min(abs(a-b), abs(c-b)) >= jump and (b-a)*(b-c) > 0:
                check = "the other thermal evidence" if key == "battery_temp" else "an independent voltage channel"
                hints.append(finding("sensor", key, "ROUTINE",
                                     f"{key} at T+{middle['t']} s: single-sample spike; verify against {check}."))
    for before, after in zip(rows, rows[1:]):
        if (before["solar_power"] > p["shadow_max_w"] >= after["solar_power"]
                and abs(after["bus_voltage"]-before["bus_voltage"]) <= p["physics_voltage_epsilon"]
                and abs(after["bus_current"]-before["bus_current"]) <= p["physics_current_epsilon"]):
            hints.append(finding("sensor", "solar_power", "ROUTINE",
                                 "Solar power fell without a voltage or current response; cross-check the array sensor."))
            break
    return hints
