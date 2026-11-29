"""Change a copy of one trace so the operator can inspect a before/after decision."""
from math import isfinite
from .config import config

def inject(rows, family, magnitude):
    spec = config("faults")[family]
    changed = [dict(row) for row in rows]
    if not magnitude:
        return changed
    begin = spec["start"]
    count = round(spec["samples"] * magnitude) if family == "packet_gaps" else spec["samples"]
    for row in changed[begin:begin+count]:
        channel = spec["channel"]
        if family == "packet_gaps":
            row[channel] = None
            continue
        value = row.get(channel)
        if value is None or not isfinite(value):
            continue
        delta = spec["delta"] * magnitude
        row[channel] = int(value + round(delta)) if channel == "reset_counter" else round(value + delta, 3)
        if "pointing_delta" in spec and row.get("pointing_error") is not None:
            row["pointing_error"] += spec["pointing_delta"] * magnitude
    return changed
