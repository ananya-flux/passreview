"""Compare current note claims with independently measured exceptions."""
from .note_parser import active
from .context import describes_observed_dip

SUBSYSTEM = {"bus_voltage": "power", "solar_power": "power", "bus_current": "power",
             "battery_temp": "thermal", "link_margin": "link", "pointing_error": "attitude",
             "reset_counter": "avionics"}


def detect_conflicts(claims, measured, reading, corroborated_eclipse, adequate_coverage):
    actual = {SUBSYSTEM.get(f["channel"]) for f in measured}
    actual.update(SUBSYSTEM[f["other_channel"]] for f in measured if f.get("other_channel") in SUBSYSTEM)
    serious = any(f["level"] in ("REVIEW", "URGENT") for f in measured)
    conflicts = set()
    for claim in claims:
        if not active(claim, reading) or claim["polarity"] == "negative":
            continue
        kind, subsystem = claim["kind"], claim["subsystem"]
        if serious and kind == "calm":
            conflicts.add("note_too_calm")
        if describes_observed_dip(claim, corroborated_eclipse):
            continue
        alarmed = kind in ("symptoms", "sensor", "alarm") or claim["escalation"]
        if alarmed and not measured and adequate_coverage:
            conflicts.add("note_too_alarmed")
        if actual and subsystem not in actual and subsystem != "unspecified" and (alarmed or kind == "reset"):
            conflicts.add("wrong_subsystem")
    return sorted(conflicts)
