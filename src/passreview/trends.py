"""Persistence, independent corroboration and a short linear projection."""
from itertools import combinations

from .config import config
from .context import eclipse_context
from .evidence import finding, observed, runs


def projection(group, channel, rule):
    """Fit only an ongoing uninterrupted run. R-squared guards against noisy fits."""
    p = config("policy")
    if len(group) < p["forecast_min_samples"] or channel not in config("limits"):
        return None
    times = [r["t"] for r in group]
    values = [r[channel] for r in group]
    xbar, ybar = sum(times)/len(times), sum(values)/len(values)
    xx = sum((x-xbar)**2 for x in times)
    yy = sum((y-ybar)**2 for y in values)
    xy = sum((x-xbar)*(y-ybar) for x, y in zip(times, values))
    if not yy or not xy or xy*xy/(xx*yy) < p["forecast_min_r2"]:
        return None
    slope = xy/xx
    limit = config("limits")[channel]["value"]
    if (rule["op"] == "<=" and slope >= 0) or (rule["op"] == ">=" and slope <= 0):
        return None
    seconds = (limit-values[-1])/slope
    if 0 < seconds <= p["forecast_seconds"]:
        return finding("projection", channel, "REVIEW",
                       f"Continuing the observed {channel} slope would reach its hard limit in {seconds:.0f} s.",
                       "Review the projected crossing with the subsystem engineer this shift.",
                       seconds=round(seconds, 2), slope=slope)
    return None


def detect(rows, fraction=0.0, use_context=False):
    p = config("policy")
    findings, episodes, contexts = [], [], []
    for channel, rule in p["soft"].items():
        threshold = rule["value"]*(1 + fraction)
        if rule["op"] == "<=":
            spans = runs(rows, lambda row: row[channel] <= threshold)
        else:
            spans = runs(rows, lambda row: row[channel] >= threshold)
        active = [g for g in spans if len(g) >= p["persistence"]]
        if active and channel == "bus_voltage" and use_context:
            suppressed = eclipse_context(rows, threshold)
            if suppressed:
                contexts.append(suppressed)
                continue
        for group in active:
            first, last = group[0]["t"], group[-1]["t"]
            episodes.append((channel, first, last))
            action = rule["action"]
            level = "WATCH"
            text = f"{channel} {rule['op']} {threshold:g} for {len(group)} samples at T+{first} through T+{last} s."
            if channel == "link_margin":
                high = runs(group, lambda r: r["pointing_error"] >= p["pointing_high_deg"])
                if any(len(g) >= p["persistence"] for g in high):
                    level = "REVIEW"
                    text += " High pointing error coincides with the fade."
                    action = "Check attitude/ADCS and antenna pointing with the subsystem engineer this shift."
                elif any(not observed(r["pointing_error"]) for r in group):
                    action = "Check station logs and obtain missing pointing measurements to localize the fade."
            detail = {"other_channel": "pointing_error"} if channel == "link_margin" and level == "REVIEW" else {}
            findings.append(finding("trend", channel, level, text, action, start=first, end=last, **detail))
            if last == rows[-1]["t"]:
                forecast = projection(group, channel, rule)
                if forecast:
                    findings.append(forecast)
    for (a, a0, a1), (b, b0, b1) in combinations(episodes, 2):
        if a != b and max(a0, b0) <= min(a1, b1):
            findings.append(finding("corroboration", a, "REVIEW",
                                    f"Independent {a} and {b} trends overlap at T+{max(a0, b0)} s.",
                                    "Review both subsystems this shift and prepare a contingency.",
                                    other_channel=b))
    counts = [r for r in rows if observed(r["reset_counter"])]
    # Do not infer a burst across a counter rollback or a wrap.
    if counts:
        baseline = previous = counts[0]["reset_counter"]
        for row in counts[1:]:
            count = row["reset_counter"]
            if count < previous:
                baseline = count
            if count-baseline >= p["reset_burst"]:
                findings.append(finding("reset", "reset_counter", "REVIEW",
                                        f"Reset counter increased by {count-baseline:g} by T+{row['t']} s.",
                                        "Check the reset counter and command log with the subsystem engineer this shift."))
                break
            previous = count
    return findings, contexts
