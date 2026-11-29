"""Regression checks for reproducibility, isolation of note effects, and cohort membership."""
from collections import Counter
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
sys.path.insert(0,str(ROOT/"scripts"))
from evaluate import compute_metrics
from passreview.config import config, read_json
from passreview.simulator import demo_passes, generate_passes, drift_sequences
from passreview.drift import analyze_sequence


def test_seeded_data_are_reproducible_and_cover_every_family():
    original=generate_passes()
    assert original==generate_passes()
    assert len({p["id"] for p in original})==len(original)
    counts=Counter((p["family"],p["split"]) for p in original)
    assert len(counts)==2*len(config("scenarios")["families"])
    assert set(counts.values())=={10}
    assert sum(p["cohort"]=="core" for p in original)==340
    assert sum(p["cohort"]=="extension" for p in original)==40
    assert sum(p["misleading"] for p in original)==46
    assert all(p["rows"][-1]["t"]==580 and len(p["rows"])==30 for p in original)


def test_data_transformations_agree_with_their_physical_intent():
    eclipse,_,_,_,spike,_=demo_passes()
    rows=eclipse["rows"]
    shadow=[r for r in rows if r["solar_power"]<8]
    sun=[r for r in rows if r["solar_power"]>25]
    assert min(r["bus_current"] for r in shadow)>max(r["bus_current"] for r in sun)
    assert max(r["bus_voltage"] for r in shadow)<min(r["bus_voltage"] for r in sun)
    assert sum(r["battery_temp"]==50 for r in spike["rows"])==1


def test_metrics_match_independent_run_on_regenerated_data(tmp_path, monkeypatch):
    import evaluate
    import json
    saved=evaluate.ROOT
    (tmp_path/"data").mkdir()
    (tmp_path/"tests").mkdir()
    original=(saved/"tests"/"challenge_cases.json").read_bytes()
    (tmp_path/"tests"/"challenge_cases.json").write_bytes(original)
    def fresh():
        for key,builder in [("passes",generate_passes),("demos",demo_passes),("sequences",drift_sequences)]:
            (tmp_path/"data"/f"{key}.json").write_text(json.dumps(builder(),allow_nan=False),encoding="utf-8")
        return compute_metrics()
    monkeypatch.setattr(evaluate,"ROOT",tmp_path)
    first=fresh()
    assert first==fresh()
    assert first["note_effect"]["changed"]==sum(first["note_effect"][key] for key in ("toward","away","tied"))


def test_drift_detection_does_not_read_truth_to_generate_flags():
    for sequence in drift_sequences():
        altered={**sequence,"onset":None,"channel":"healthy"}
        original=analyze_sequence(sequence)
        assert analyze_sequence(altered)["flags"]==original["flags"]
        for flag in original["flags"]:
            prefix={**sequence,"passes":sequence["passes"][:flag["pass_no"]]}
            assert flag in analyze_sequence(prefix)["flags"]
