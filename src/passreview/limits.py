"""The only function that classifies observed hard-limit crossings."""
from .config import config
from .evidence import finding, observed


def hard_limits(rows):
    findings = []
    for channel, rule in config("limits").items():
        limit = rule["value"]
        for row in rows:
            value = row[channel]
            if not observed(value):
                continue
            crossed = value <= limit if rule["op"] == "<=" else value >= limit
            if crossed:
                text = (f"LIMIT-DRIVEN: {channel} {value:g} {rule['unit']} at T+{row['t']} s "
                        f"meets {rule['op']} {limit:g} {rule['unit']}.")
                findings.append(finding("limit", channel, "URGENT", text, rule["action"],
                                        t=row["t"], value=value, limit=limit, op=rule["op"]))
    return findings
