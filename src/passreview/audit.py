"""Local append-only decisions. Hashes detect edits and broken links, not authorship."""
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import json
import os

from .config import ROOT, config

LOG = Path(os.environ.get("PASSREVIEW_AUDIT_DIR", ROOT / "data" / "audit")) / "review_log.jsonl"
GENESIS = "0" * 64


def digest(entry):
    payload = json.dumps(entry, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return sha256(payload.encode("utf-8")).hexdigest()


def read_log(path=LOG):
    path = Path(path)
    if not path.exists():
        return []
    # A blank or partial line is an error; silently skipping it could hide a change.
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream]


def validate(entries):
    previous = GENESIS
    for entry in entries:
        payload = {key: value for key, value in entry.items() if key != "hash"}
        if payload.get("previous_hash") != previous or digest(payload) != entry.get("hash"):
            return False
        previous = entry["hash"]
    return True


def verify_chain(path=LOG):
    try:
        return validate(read_log(path))
    except (ValueError, TypeError, AttributeError, OSError):
        return False


@contextmanager
def writer_lock(path):
    """Windows releases this one-byte file lock even when the writing process exits."""
    import msvcrt
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix(".lock").open("a+b") as file:
        if file.tell() == 0:
            file.write(b"0")
            file.flush()
        file.seek(0)
        msvcrt.locking(file.fileno(), msvcrt.LK_LOCK, 1)
        try:
            yield
        finally:
            file.seek(0)
            msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)


def append_review(pass_id, result, initials, decision, reason="", second_confirmation=False, path=LOG, source=None):
    path = Path(path)
    initials, reason = initials.strip(), reason.strip()
    if not initials or len(initials) > 12:
        raise ValueError("Enter operator initials (up to 12 characters).")
    if decision not in config("severity"):
        raise ValueError("Unknown operator disposition.")
    override = decision != result["severity"]
    if override and len(reason) < config("settings")["min_override_reason"]:
        raise ValueError("An override needs a reason of at least 10 characters.")
    if override and result["limit_driven"] and not second_confirmation:
        raise ValueError("Confirm the measured hard-limit crossing separately.")
    with writer_lock(path):
        entries = read_log(path)
        if not validate(entries):
            raise ValueError("Audit chain failed verification. Preserve the log for inspection.")
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(), "pass_id": pass_id, "initials": initials,
            "system_severity": result["severity"], "range": [result["low"], result["high"]],
            "flags": {"uncertain": result["uncertain"], "limit_driven": result["limit_driven"],
                      "conflicts": result["conflicts"]},
            "findings": result["findings"], "system_action": result["action"],
            "action": "Override" if override else "Confirm", "decision": decision, "reason": reason,
            "acknowledged_hard_limit": bool(override and result["limit_driven"] and second_confirmation),
            "previous_hash": entries[-1]["hash"] if entries else GENESIS,
        }
        if source is not None:
            record["source"] = {key:source[key] for key in ("id","title","note","rows")}
        record["hash"] = digest(record)
        with path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
    return record


def candidate_reviews(entries):
    """Export human disagreements for later independent adjudication."""
    if not validate(entries):
        raise ValueError("Verify the chain before exporting review candidates.")
    return [{"review_hash":row["hash"], "pass_id":row["pass_id"], "source":row.get("source"),
             "system_severity":row["system_severity"], "operator_disposition":row["decision"],
             "reason":row["reason"], "independent_label":None, "has_source":row.get("source") is not None}
            for row in entries if row["action"]=="Override"]
