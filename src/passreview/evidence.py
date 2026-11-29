"""Put observations on the contact clock and measure actual coverage."""
import math
from numbers import Real

from .config import config


def observed(value):
    return isinstance(value, Real) and not isinstance(value, bool) and math.isfinite(value)


def finding(kind, channel, level, text, action="", **detail):
    return dict(kind=kind, channel=channel, level=level, text=text, action=action, **detail)


def align(rows):
    """Use NaN for absent cells, including omitted rows. Never bridge a gap."""
    settings = config("settings")
    policy = config("policy")
    channels = policy["always_decisive"] + policy["optional"]
    slots = [{"t": i * settings["cadence"], **dict.fromkeys(channels, math.nan)}
             for i in range(settings["slots"])]
    seen = set()
    for row in rows:
        t = row.get("t")
        if not observed(t) or t % settings["cadence"] or t < 0 or t >= len(slots) * settings["cadence"] or t in seen:
            raise ValueError("Timestamps must be unique points on the configured pass clock.")
        seen.add(t)
        for key in channels:
            value = row.get(key)
            if value is None or (isinstance(value, Real) and math.isnan(value)):
                continue
            if not observed(value):
                raise ValueError(f"{key} must be finite or missing.")
            if key == "reset_counter" and (value < 0 or int(value) != value):
                raise ValueError("Reset counter must be a nonnegative integer or missing.")
            slots[int(t // settings["cadence"])][key] = value
    return slots


def runs(rows, predicate):
    """Return consecutive observations satisfying the predicate."""
    groups = []
    current = []
    for row in rows:
        if predicate(row):
            if not current:
                groups.append(current)
            current.append(row)
        else:
            current = []
    return groups


def coverage(rows, decisive):
    details, findings = {}, []
    policy = config("policy")
    for key in policy["always_decisive"] + policy["optional"]:
        gaps = runs(rows, lambda row: not observed(row[key]))
        missing = sum(len(gap) for gap in gaps)
        longest = max((len(gap) for gap in gaps), default=0)
        fraction = (len(rows) - missing) / len(rows)
        final_missing = not observed(rows[-1][key])
        limited = final_missing or longest >= policy["gap_slots"] or fraction < policy["min_coverage"]
        details[key] = dict(observed=len(rows) - missing, slots=len(rows), longest_gap=longest,
                            final_missing=final_missing, limited=limited, decisive=key in decisive)
        if limited and key in decisive:
            text = f"{key}: {len(rows)-missing}/{len(rows)} observed; longest gap {longest} slots."
            if final_missing:
                text += " Final reading missing."
            findings.append(finding("evidence", key, "WATCH", text,
                                    f"Obtain missing {key} readings or an independent check."))
    return details, findings
