"""Reassess independent copies to expose the effect of changing evidence."""
from .config import config
from .engine import assess
from .evidence import align, observed


def compare_notes(rows, note_a, note_b):
    original, alternative = assess(rows, note_a), assess(rows, note_b)
    changes = []
    for key in ("severity", "low", "high", "evidence_label", "action", "conflicts"):
        if original[key] != alternative[key]:
            changes.append(f"{key.replace('_', ' ')}: {original[key]} -> {alternative[key]}")
    a = {f["text"] for f in original["findings"] if f["kind"] == "note"}
    b = {f["text"] for f in alternative["findings"] if f["kind"] == "note"}
    changes.extend("Removed: " + sentence for sentence in sorted(a-b))
    changes.extend("Added: " + sentence for sentence in sorted(b-a))
    return dict(original=original, alternative=alternative,
                changes=changes or ["Both notes produced the same evidence and decision."])


def counterfactuals(rows, note):
    """Smallest successful change among a finite set of transparent trials."""
    slots = align(rows)
    base = assess(slots, note)
    outcomes = []
    def trial(trace, text, description):
        result = assess(trace, text)
        if result["severity"] != base["severity"]:
            outcomes.append(f"{description} would change {base['severity']} to {result['severity']}.")
            return True
        return False

    trial(slots, "No resets observed.", "Replacing only the note with 'No resets observed'")
    trial(slots, "Repeated resets observed.", "Replacing only the note with 'Repeated resets observed'")
    p = config("policy")
    hits = [f for f in base["findings"] if f["kind"] == "limit"]
    for hit in hits:
        # Remove one suspected spike by substituting an observed adjacent sample in a rehearsal.
        index = next(i for i, r in enumerate(slots) if r["t"] == hit["t"])
        neighbors = [i for i in (index-1,index+1) if 0 <= i < len(slots)]
        for nearby in neighbors:
            value = slots[nearby][hit["channel"]]
            if not observed(value):
                continue
            copy = [dict(r) for r in slots]
            copy[index][hit["channel"]] = value
            if trial(copy, note, f"Replacing only {hit['channel']} at T+{hit['t']} s with its neighboring {value:g} reading"):
                break
    copy = [dict(r) for r in slots]
    end = copy[-p["recovery_slots"]:]
    edits = 0
    for r in end:
        for key, floor in (("bus_voltage",p["recovery_min_v"]), ("solar_power",p["recovery_min_w"])):
            if not observed(r[key]) or r[key] < floor:
                r[key] = floor
                edits += 1
    if edits:
        trial(copy, note, f"Establishing recovery in the final {p['recovery_slots']} slots ({edits} changed readings)")
    return list(dict.fromkeys(outcomes)) or ["None of the tested note, endpoint or single-sample changes altered the priority."]
