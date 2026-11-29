"""Assess one contact with three reproducible policies and a measured hard floor."""
from .config import config
from .conflict import detect_conflicts
from .context import describes_observed_dip, final_recovery
from .evidence import align, coverage, finding
from .limits import hard_limits
from .note_parser import active, parse_note
from .sensor_checks import advisories
from .trends import detect
from .uncertainty import envelope, rank


def note_findings(parsed, rows, context, reading):
    items = []
    for c in parsed["claims"]:
        kind, polarity = c["kind"], c["polarity"]
        text = f'Operator wrote "{c["quote"]}" ({c["tense"]}, {polarity}, {c["certainty"]}).'
        level, action = "ROUTINE", ""
        if active(c, reading):
            if kind == "reset" and polarity != "negative":
                level, action = "WATCH", "Check the reset counter / command log with the duty operator."
            elif kind == "recovery" and (polarity == "negative" or not final_recovery(rows)):
                level, action = "WATCH", "Confirm the final power state and reconcile the timing of the handover."
            elif kind in ("unknown", "sensor", "alarm", "symptoms") and polarity != "negative":
                if kind == "unknown":
                    level, action = "WATCH", "Clarify the quoted wording with the duty operator."
                elif kind == "sensor":
                    level, action = "WATCH", "Check the suspect sensor against an independent reading."
                elif not describes_observed_dip(c, context):
                    level, action = "WATCH", "Verify the operator observation against independent measurements and logs."
        items.append(finding("note", c["subsystem"], level, text, action))
    if not parsed["claims"]:
        items.append(finding("note", "handover", "WATCH", "The written handover is empty.",
                             "Request a handover from the duty operator."))
    return items


def candidate(hard, trends, contexts, coverage_findings, parsed, rows, reading, observed_eclipse=False):
    measured = hard + trends
    notes, conflicts = [], []
    if parsed is not None:
        # A stricter soft gate can eliminate a trend. The actual shadow and
        # observed recovery still corroborate the handover in this replay.
        corroborated = bool(contexts) or observed_eclipse
        notes = note_findings(parsed, rows, corroborated, reading)
        conflicts = detect_conflicts(parsed["claims"], measured, reading, corroborated, not coverage_findings)
    clash = [finding("conflict", "handover", "WATCH", "Conflict: " + name.replace("_", " ") + ".",
                     "Reconcile the written observation with the telemetry time and subsystem.")
             for name in conflicts]
    ordered = measured + coverage_findings + notes + clash + contexts
    level = max((f["level"] for f in ordered), key=rank, default="ROUTINE")
    actions = list(dict.fromkeys(f["action"] for f in ordered if f["level"] == level and f["action"]))
    if level == "REVIEW":
        actions.insert(0, config("severity")[level]["action"])
    return dict(level=level, findings=ordered, conflicts=conflicts,
                action=" ".join(dict.fromkeys(actions)) if actions else config("severity")[level]["action"])


def assess(rows, note, policy="P3"):
    """P3_NO_NOTE is the matched comparison that isolates the incremental text effect."""
    if policy not in {"P1", "P2", "P3", "P3_NO_NOTE"}:
        raise ValueError(f"Unknown assessment policy {policy}.")
    slots = align(rows)
    hard = hard_limits(slots)
    cfg = config("policy")
    full = policy.startswith("P3")
    parsed = parse_note(note) if policy == "P3" else None
    decisive = set(cfg["always_decisive"])
    if parsed and any(c["kind"] == "reset" and c["tense"] == "current" and
                      c["polarity"] != "negative" for c in parsed["claims"]):
        decisive.add("reset_counter")
    nominal_trends, nominal_context = detect(slots, use_context=full) if policy != "P1" else ([], [])
    if any(f["channel"] == "link_margin" for f in nominal_trends):
        decisive.add("pointing_error")
    detail, evidence = coverage(slots, decisive)
    if policy == "P1":
        evidence = []
    limited = [f["channel"] for f in evidence]
    nominal = candidate(hard, nominal_trends, nominal_context, evidence, parsed, slots, "normal")
    trials = [nominal]
    if full:
        interpretations = ["normal"]
        if parsed and any(c["certainty"] == "hedged" or c["polarity"] == "ambiguous" for c in parsed["claims"]):
            interpretations += ["ignore", "assert"]
        for fraction in (0.0, -cfg["sensitivity_fraction"], cfg["sensitivity_fraction"]):
            trends, contexts = (nominal_trends, nominal_context) if fraction == 0 else detect(slots, fraction, True)
            for reading in interpretations:
                if fraction == 0 and reading == "normal":
                    continue
                trials.append(candidate(hard, trends, contexts, evidence, parsed, slots, reading, bool(nominal_context)))
    conflicts = sorted({conflict for r in trials for conflict in r["conflicts"]})
    clarification = bool(parsed and parsed["needs_clarification"])
    low, high, reasons = envelope(trials, limited, clarification, conflicts)
    driver = next(r for r in trials if r["level"] == high)
    findings = list(nominal["findings"])
    if high != nominal["level"]:
        for f in driver["findings"]:
            if f["level"] == high and f not in findings:
                findings.append(finding("sensitivity", f["channel"], high, "Sensitivity run: " + f["text"], f["action"]))
    for clash in sorted(set(conflicts) - set(nominal["conflicts"])):
        findings.append(finding("conflict", "handover", "WATCH", "Sensitivity run conflict: " + clash + "."))
    if full:
        findings.extend(advisories(slots))
    if not findings or high == "ROUTINE":
        findings.append(finding("summary", "pass", "ROUTINE", "No measured condition requires escalation under this policy."))
    return dict(severity=high, low=low, high=high, nominal=nominal["level"], action=driver["action"],
                evidence_label="LIMITED" if limited else "SUPPORTED", uncertain=bool(reasons),
                uncertainty_reasons=reasons, limit_driven=bool(hard), findings=findings, coverage=detail,
                conflicts=conflicts, parsed=parsed or {}, policy=policy)
