"""Exercise the light console through HTTP request parsing without using the operator's log."""
from io import BytesIO
import json
from types import SimpleNamespace
import sys

import pytest
from passreview.config import ROOT, read_json

sys.path.insert(0, str(ROOT / "app"))
from console_server import Console, Handler, HEALTH


@pytest.fixture
def service(tmp_path):
    return Console(tmp_path / "review_log.jsonl")


class MemoryConnection:
    def __init__(self, request):
        self.request = BytesIO(request)
        self.response = bytearray()

    def makefile(self, mode, *args):
        return self.request

    def sendall(self, chunk):
        self.response.extend(chunk)


def request(service, path, body=None, headers=None, raw=None):
    method = "POST" if body is not None or raw is not None else "GET"
    payload = raw if raw is not None else json.dumps(body).encode() if body is not None else b""
    fields = {"Host": "127.0.0.1:8765", "Content-Type": "application/json", "Content-Length": str(len(payload))}
    fields.update(headers or {})
    lines = [f"{method} {path} HTTP/1.1", *(f"{key}: {value}" for key, value in fields.items())]
    connection = MemoryConnection(("\r\n".join(lines) + "\r\n\r\n").encode() + payload)
    Handler(connection, ("127.0.0.1", 1234), SimpleNamespace(console=service, server_port=8765))
    head, content = bytes(connection.response).split(b"\r\n\r\n", 1)
    result = json.loads(content) if b"application/json" in head else content.decode()
    return int(head.split()[1]), result


def test_bootstrap_and_read_routes(service):
    assert request(service, "/api/health") == (200, HEALTH)
    status, data = request(service, "/api/bootstrap")
    assert status == 200 and data["slots"] == 30 and data["cadence"] == 20
    passes = {item["id"]: item for item in data["passes"]}
    original = read_json(ROOT / "data/original_passes.json")
    assert list(passes) == [item["id"] for item in original] + [f"DEMO-{n}" for n in range(1, 7)]
    assert [item["assessment"]["severity"] for item in list(passes.values())[:4]] == ["ROUTINE", "URGENT", "WATCH", "ROUTINE"]
    for source in original:
        for old, new in zip(source["rows"], passes[source["id"]]["rows"], strict=True):
            assert [old.get(k) for k in ("t", "voltage", "temperature", "power", "link")] == [
                new[k] for k in ("t", "bus_voltage", "battery_temp", "solar_power", "link_margin")]
    assert "steps" not in data
    assert request(service, "/api/drift")[1]["sequences"]
    evaluation = request(service, "/api/evaluation")[1]
    assert set(evaluation["policies"]) == {"P1", "P2", "P3"} and evaluation["challenger"]["model"]
    assert request(service, "/api/history")[1] == {"entries": [], "candidates": [], "intact": True}


def test_static_routes_and_local_writes(service):
    assert "<title>Pass Review" in request(service, "/")[1]
    assert request(service, "/style.css?v=1")[0] == 200
    for path in ("/../data/audit/review_log.jsonl", "/app/console_server.py", "/api/unknown"):
        assert request(service, path)[0] == 404
    assert request(service, "/api/health", headers={"Host": "example.org:8765"})[0] == 403
    assert request(service, "/api/review", {}, headers={"Origin": "http://example.org"})[0] == 403
    assert request(service, "/api/review", {}, headers={"Sec-Fetch-Site": "cross-site"})[0] == 403
    assert request(service, "/api/review", {}, headers={"Content-Type": "text/plain"})[0] == 415
    for payload in (b'{', b'{"pass":0,"pass":1}', b'{"a":NaN}'):
        assert request(service, "/api/import", raw=payload)[0] == 400
    assert request(service, "/api/no-such-action", {})[0] == 404


def test_import_normalizes_and_rejects_malformed_sources(service):
    old = read_json(ROOT / "data/original_passes.json")[2]
    assert request(service, "/api/import", {"pass": old})[0] == 400
    imported = {**old, "id": "USER-1"}
    status, data = request(service, "/api/import", {"pass": imported})
    assert status == 200 and data["pass"]["assessment"]["severity"] == "WATCH"
    rows = data["pass"]["rows"]
    assert all("bus_voltage" in row and "voltage" not in row for row in rows)
    for bad in ([{"t": 0}, {"t": 0}], [{"t": 5}], [{"t": 0, "voltage": True}],
                [{"t": 0, "voltage": 27, "bus_voltage": 22}], [{"t": 0, "misspelling": 27}]):
        assert request(service, "/api/import", {"pass": {**imported, "rows": bad}})[0] == 400
    sparse = {**imported, "rows": [imported["rows"][3]]}
    restored = request(service, "/api/import", {"pass": sparse})[1]["pass"]["rows"]
    assert len(restored) == 30 and restored[0]["bus_voltage"] is None and restored[3]["bus_voltage"] is not None


def test_server_reassesses_and_preserves_human_record(service):
    source = {**service.sources["GS-102"], "assessment": {"severity": "ROUTINE"}}
    review = {"pass": source, "initials": "QA", "decision": "ROUTINE", "reason": "Independent follow-up logged."}
    assert request(service, "/api/review", review)[0] == 400
    assert request(service, "/api/review", {**review, "ack": "true"})[0] == 400
    assert request(service, "/api/review", {**review, "ack": True, "pass": {**source, "rows": []}})[0] == 400
    status, result = request(service, "/api/review", {**review, "ack": True})
    entry = result["record"]
    assert status == 200 and entry["system_severity"] == "URGENT" and entry["decision"] == "ROUTINE"
    assert entry["source"] == service.sources["GS-102"] and entry["acknowledged_hard_limit"]
    assert request(service, "/api/history")[1]["candidates"][0]["review_hash"] == entry["hash"]
    summary = request(service, "/api/handover", {"passes": list(service.sources.values())})[1]["summary"]
    assert "Override GS-102: URGENT -> ROUTINE" in summary and "GS-103" in summary
    service.audit_path.write_text(service.audit_path.read_text(encoding="utf-8").replace("QA", "AB"), encoding="utf-8")
    assert request(service, "/api/history")[1]["intact"] is False
    assert request(service, "/api/review", {**review, "ack": True})[0] == 400


def test_rehearsals_are_independent_of_source_and_history(service):
    source = service.sources["DEMO-3"]
    args = {"pass": source}
    compared = request(service, "/api/compare", {**args, "note": "Repeated resets observed."})[1]
    assert compared["original"]["severity"] == "ROUTINE" and compared["alternative"]["severity"] == "WATCH"
    injected = request(service, "/api/inject", {**args, "family": "bus_undervoltage_hard", "magnitude": 1})[1]
    assert injected["assessment"]["severity"] == "URGENT" and injected["rows"] != source["rows"]
    assert request(service, "/api/counterfactual", args)[1]["changes"]
    assert request(service, "/api/robustness", args)[1]["baseline"] == "ROUTINE"
    assert request(service, "/api/novelty", {"pass": {**source, "rows": []}})[1]["score"] is None
    assert request(service, "/api/history")[1]["entries"] == []
