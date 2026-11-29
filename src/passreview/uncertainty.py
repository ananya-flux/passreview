"""Summarize real sensitivity runs without interpreting them as probabilities."""
from .config import config


def rank(level):
    return config("severity")[level]["rank"]


def envelope(runs, limited, clarification, conflicts):
    low = min((r["level"] for r in runs), key=rank)
    high = max((r["level"] for r in runs), key=rank)
    reasons = []
    if high != low:
        reasons.append(f"Varying soft thresholds or note interpretation gives {low} through {high}.")
    if limited:
        reasons.append("Decisive evidence is incomplete: " + ", ".join(limited) + ".")
    if clarification:
        reasons.append("The written handover needs clarification.")
    if conflicts:
        reasons.append("The note and measurements disagree: " + ", ".join(conflicts) + ".")
    return low, high, reasons
