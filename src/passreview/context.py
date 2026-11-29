"""Recognize a corroborated generation dip and observed recovery."""
import re

from .config import config
from .evidence import finding, observed


def describes_observed_dip(claim, corroborated):
    # A recovered dip cannot explain a continuing alarm about the power system.
    return (corroborated and claim["kind"] == "symptoms" and claim["subsystem"] == "power"
            and not claim["escalation"]
            and bool(re.search(r"\b(?:dipped|dip|sagged)\b", claim["quote"], re.I)))


def final_recovery(rows):
    rules = config("policy")
    return all(row["bus_voltage"] >= rules["recovery_min_v"] and
               row["solar_power"] >= rules["recovery_min_w"]
               for row in rows[-rules["recovery_slots"]:])


def eclipse_context(rows, voltage_gate):
    policy = config("policy")
    lows = [r for r in rows if observed(r["bus_voltage"]) and r["bus_voltage"] <= voltage_gate]
    if not lows or not final_recovery(rows):
        return None
    if not all(r["solar_power"] <= policy["shadow_max_w"] for r in lows):
        return None
    text = (f"SUPPRESSED because every low bus sample coincided with solar power at or below "
            f"{policy['shadow_max_w']:g} W and the last {policy['recovery_slots']} slots reached "
            f"{policy['recovery_min_v']:g} V and {policy['recovery_min_w']:g} W.")
    return finding("context", "bus_voltage", "ROUTINE", text)
