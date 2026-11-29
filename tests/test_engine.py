"""Policy requirements expressed as observations independent of the generator."""
from copy import deepcopy
import math
import random
import pytest

from passreview.config import config
from passreview.engine import assess
from passreview.evidence import align
from passreview.explain import compare_notes, counterfactuals
from passreview.note_parser import parse_note


def quiet():
    return [dict(t=20*i, bus_voltage=27.2, battery_temp=22.0, solar_power=63.0,
                 bus_current=1.0, link_margin=8.0, pointing_error=.2, reset_counter=0)
            for i in range(30)]


@pytest.mark.parametrize("channel,value,expected", [
    ("bus_voltage", 22.5, True), ("bus_voltage", 22.51, False),
    ("battery_temp", 48.0, True), ("battery_temp", 47.9, False)])
def test_inclusive_limits(channel, value, expected):
    rows = quiet()
    rows[13][channel] = value
    result = assess(rows, "All nominal.")
    assert result["limit_driven"] is expected
    assert (result["severity"] == "URGENT") is expected
    if expected:
        hit = next(f for f in result["findings"] if f["kind"] == "limit")
        assert (hit["t"], hit["value"], hit["channel"]) == (260, value, channel)
        assert result["low"] == result["high"] == "URGENT"


def test_hard_limit_property_1000_random_passes():
    # Independent oracle uses the configured inclusive bounds directly.
    rng = random.Random(config("settings")["seed"])
    bounds = config("limits")
    notes = ["All nominal.", "Expected eclipse. Voltage recovered.", "might be a bit low",
             "If it resets tomorrow call me.", "Temperature sensor suspect.", "No resets observed.", ""]
    crossed_count = 0
    for _ in range(1000):
        rows = quiet()
        for row in rows:
            row["bus_voltage"] = rng.uniform(23, 32)
            row["battery_temp"] = rng.uniform(18, 47)
            row["solar_power"] = rng.uniform(1, 75)
            if rng.random() < .12:
                row[rng.choice(["bus_voltage","battery_temp","solar_power","link_margin"])] = math.nan
        if rng.choice([True, False]):
            channel = rng.choice(list(bounds))
            distance = rng.choice([0, rng.uniform(0.01, 1.5)])
            direction = -1 if bounds[channel]["op"] == "<=" else 1
            rng.choice(rows)[channel] = bounds[channel]["value"] + direction * distance
        crossed = any(r["bus_voltage"] <= bounds["bus_voltage"]["value"] or
                      r["battery_temp"] >= bounds["battery_temp"]["value"] for r in rows)
        result = assess(rows, rng.choice(notes))
        assert result["limit_driven"] == crossed
        if crossed:
            crossed_count += 1
            assert result["severity"] == result["nominal"] == result["low"] == result["high"] == "URGENT"
    assert 0 < crossed_count < 1000


@pytest.mark.parametrize("phrase,field,expected", [
    ("No resets observed.", "polarity", "negative"),
    ("Resets not seen.", "polarity", "negative"),
    ("Repeated resets observed.", "polarity", "positive"),
    ("Might be reset.", "certainty", "hedged"),
    ("Yesterday's reset resolved.", "tense", "past"),
    ("If it resets again, call me.", "tense", "conditional"),
    ("Possible batt temperature high.", "subsystem", "thermal"),
    ("Two ressets.", "kind", "unknown"),
    ("Two resset events.", "kind", "reset"),
    ("Cannot rule out resets.", "polarity", "ambiguous")])
def test_parser(phrase, field, expected):
    assert parse_note(phrase)["claims"][0][field] == expected


def test_empty_and_alternative_note_readings():
    rows = quiet()
    assert assess(rows, "")["severity"] == "WATCH"
    for phrase in ["May have reset.", "Cannot rule out resets."]:
        result = assess(rows, phrase)
        assert (result["low"], result["high"], result["uncertain"]) == ("ROUTINE","WATCH",True)
    for phrase in ["If it resets, tell me.", "Yesterday's reset resolved.", "No resets observed."]:
        assert assess(rows, phrase)["severity"] == "ROUTINE"


def test_context_needs_every_low_sample_and_final_recovery():
    rows = quiet()
    for r in rows[5:12]:
        r.update(bus_voltage=24.0, solar_power=4)
    note = "Eclipse exit. Bus dipped. Recovered."
    result = assess(rows, note)
    assert result["severity"] == "ROUTINE"
    assert any("SUPPRESSED because" in f["text"] for f in result["findings"])
    assert assess(rows,note,"P2")["severity"] == "WATCH"
    rows[19]["bus_voltage"]=24.5  # Isolated low outside the sustained eclipse.
    assert assess(rows, note)["severity"] == "WATCH"
    rows[19]["bus_voltage"]=27.2
    rows[-2]["solar_power"] = None
    assert assess(rows, note)["severity"] == "WATCH"


def test_persistence_boundaries_and_overlap():
    rows = quiet()
    for r in rows[4:6]:
        r["bus_voltage"] = 25.5
    assert assess(rows, "All nominal.", "P2")["severity"] == "ROUTINE"
    rows[6]["bus_voltage"] = 25.5
    assert assess(rows, "All nominal.", "P2")["severity"] == "WATCH"
    for r in rows[12:16]:
        r["battery_temp"] = 38
    assert assess(rows, "All nominal.", "P2")["severity"] == "WATCH"
    for r in rows[5:8]:
        r["battery_temp"] = 38
    assert assess(rows, "All nominal.", "P2")["severity"] == "REVIEW"


def test_gaps_never_interpolated_and_endpoints_checked():
    rows = quiet()
    del rows[4:7]
    assert math.isnan(align(rows)[5]["bus_voltage"])
    result = assess(rows, "No resets observed.")
    assert result["evidence_label"] == "LIMITED"
    assert result["coverage"]["bus_voltage"]["longest_gap"] == 3
    rows = quiet()
    rows[-1]["link_margin"] = None
    assert assess(rows,"All nominal.")["severity"] == "WATCH"
    for i in range(0,18,3):
        rows[i]["bus_voltage"] = None
    assert not assess(rows,"All nominal.")["coverage"]["bus_voltage"]["limited"]
    rows[18]["bus_voltage"] = None
    assert assess(rows,"All nominal.")["coverage"]["bus_voltage"]["limited"]


def test_link_diagnosis_and_sensor_spike():
    rows = quiet()
    for r in rows[8:11]:
        r["link_margin"] = 2.3
    assert "station logs" in assess(rows,"No resets observed.")["action"].lower()
    for r in rows[8:11]:
        r["pointing_error"] = 4
    result = assess(rows,"No resets observed.")
    assert result["severity"] == "REVIEW" and "attitude" in result["action"].lower()
    rows[13]["battery_temp"] = 50
    result = assess(rows,"All nominal.")
    assert result["severity"] == "URGENT" and "note_too_calm" in result["conflicts"]
    assert any("single-sample spike" in f["text"] for f in result["findings"])


def test_note_comparison_and_counterfactual_are_rehearsals():
    rows = quiet()
    original = deepcopy(rows)
    a = compare_notes(rows, "No resets observed.", "Repeated resets observed.")
    assert a["original"]["severity"] == "ROUTINE" and a["alternative"]["severity"] == "WATCH"
    assert "reset counter" in a["alternative"]["action"]
    assert any("ROUTINE to WATCH" in msg for msg in counterfactuals(rows, "No resets observed."))
    assert rows == original


def test_counter_rollover_cannot_mimic_positive_burst():
    rows = quiet()
    for row in rows[:12]:
        row["reset_counter"] = 220
    assert assess(rows, "No resets observed.")["severity"] == "ROUTINE"
    for row in rows[20:]:
        row["reset_counter"] = 3
    assert assess(rows, "No resets observed.")["severity"] == "REVIEW"


def test_wrong_subsystem_and_alarmed_note():
    rows = quiet()
    assert "note_too_alarmed" in assess(rows,"Temperature high.")["conflicts"]
    rows[7]["bus_voltage"] = 22.4
    assert "wrong_subsystem" in assess(rows,"Temperature high.")["conflicts"]
    assert "note_too_alarmed" not in assess([], "Temperature high.")["conflicts"]


def test_sensitivity_retains_higher_action_and_names_projection():
    rows = quiet()
    for row in rows[3:6]:
        row["bus_voltage"] = None
    for row, v in zip(rows[-6:], [26.4,26.25,26.10,25.95,25.8,25.65]):
        row["bus_voltage"] = v
    result = assess(rows, "Might be a bit low, not sure.")
    assert (result["nominal"],result["low"],result["high"]) == ("WATCH","WATCH","REVIEW")
    assert "this shift" in result["action"] and result["uncertainty_reasons"]
    assert any(f["kind"] == "sensitivity" for f in result["findings"])
