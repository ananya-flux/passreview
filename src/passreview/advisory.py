"""Optional interactive probes. Their outputs never enter the review policy."""
from functools import lru_cache
import re

from .config import config
from .engine import assess
from .evidence import align, observed
from .simulator import nominal_rows, quantize, stream


def transpose_one_pair(note):
    """Create a repeatable typo, retaining whitespace, punctuation and other words."""
    minimum = config("advisory")["min_typo_word_length"]
    pairs = []
    for match in re.finditer(r"[A-Za-z]+", note):
        if len(match.group()) >= minimum:
            for i in range(match.start(),match.end()-1):
                if note[i].lower() != note[i+1].lower():
                    pairs.append(i)
    if not pairs:
        return note
    i = stream("robustness", "spelling", note).choice(pairs)
    return note[:i] + note[i+1] + note[i] + note[i+2:]


def perturb_trace(rows):
    """Perturb only observed continuous readings. Event counts and time remain exact."""
    rng = stream("robustness", "trace-noise")
    bounds = config("advisory")["noise_bounds"]
    result = []
    for row in rows:
        changed = dict(row)
        for channel, bound in bounds.items():
            if observed(row.get(channel)):
                changed[channel] += rng.uniform(-bound, bound)
        result.append(changed)
    return result


def robustness(rows, note):
    """Compare simulated perturbations with the untouched original recommendation."""
    baseline = assess(rows,note)["severity"]
    typo = transpose_one_pair(note)
    perturbed = perturb_trace(rows)
    variants = [("Bounded measurement noise", perturbed, note)]
    if typo != note:
        variants.extend([("One spelling transposition", rows, typo),
                         ("Spelling plus measurement noise", perturbed, typo)])
    cases = []
    for name, sample, wording in variants:
        cases.append(dict(name=name, severity=assess(sample,wording)["severity"], note=wording))
    return dict(baseline=baseline, cases=cases, total=len(cases),
                stable_count=sum(case["severity"] == baseline for case in cases))


def features(rows):
    """Compute extrema only when every selected feature has enough measurements."""
    cfg = config("advisory")
    slots = align(rows)
    vector, incomplete = [], []
    for channel, method in cfg["features"].items():
        values = [r[channel] for r in slots if observed(r[channel])]
        if len(values)/len(slots) < cfg["min_feature_coverage"]:
            incomplete.append(channel)
        else:
            vector.append(min(values) if method == "min" else max(values))
    return vector, incomplete


@lru_cache(maxsize=1)
def reference_forest():
    """Train once on dedicated new nominal traces, independent of pass notes and labels."""
    from sklearn.ensemble import IsolationForest

    cfg = config("advisory")
    training = []
    for i in range(cfg["reference_contacts"]):
        rows = quantize(nominal_rows(stream("novelty-reference", i)))
        vector, missing = features(rows)
        if missing:
            raise ValueError("A nominal reference contact unexpectedly lacks measurements.")
        training.append(vector)
    model = IsolationForest(n_estimators=cfg["trees"], contamination=cfg["training_outlier_fraction"],
                            random_state=config("settings")["seed"], n_jobs=1)
    return model.fit(training)


def novelty(rows):
    vector, missing = features(rows)
    if missing:
        return {"score": None, "text": "Novelty score unavailable. Insufficient measurements for "
                                      + ", ".join(missing) + ". Review the observed evidence."}
    score = float(reference_forest().decision_function([vector])[0])
    observation = ("The feature combination is unusual relative to the simulated nominal contacts."
                   if score < 0 else "The feature combination falls inside the simulated nominal reference boundary.")
    return {"score": score, "text": observation + " The signed model margin is advisory. The explicit rules set urgency."}
