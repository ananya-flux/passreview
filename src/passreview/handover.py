"""Summarize reviewed and outstanding contacts without changing the decision engine."""
from collections import Counter

def summary(demos, entries, drift):
    latest = {entry["pass_id"]: entry for entry in entries}
    levels = Counter(item["severity"] for item in demos.values())
    lines = [f"Reviewed contacts: {len(latest)}. Recorded decisions: {len(entries)}.",
             "System priorities: " + ", ".join(f"{name} {levels[name]}" for name in ("ROUTINE","WATCH","REVIEW","URGENT"))]
    for key, item in demos.items():
        disposition = latest[key]["decision"] if key in latest else item["severity"]
        if disposition != "ROUTINE":
            lines.append(f"Open {disposition}: {key} - {item['action']}")
        if item["conflicts"]:
            lines.append(f"Evidence conflict for follow-up: {key} - " + ", ".join(item["conflicts"]))
    for entry in entries:
        if entry["action"] == "Override":
            lines.append(f"Override {entry['pass_id']}: {entry['system_severity']} -> {entry['decision']}. {entry['reason']}")
    for seq in drift["sequences"]:
        for flag in seq["flags"]:
            lines.append(f"Drift: {seq['id']} / {flag['channel']} from pass {flag['pass_no']}.")
    return "\n".join(lines)
