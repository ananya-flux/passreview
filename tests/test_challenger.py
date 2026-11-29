"""The held-out set is evaluation-only and has no path into the operational engine."""
from copy import deepcopy
import pytest

from passreview.challenger import evaluate_notes
from passreview.simulator import generate_passes


def test_repeatable_unseen_notes_and_majority_baseline():
    passes = generate_passes()
    result = evaluate_notes(passes)
    assert result == evaluate_notes(passes)
    assert result["test"]["n"] == result["model"]["n"] == result["baseline"]["n"] == 190
    assert result["test"]["shared_complete_wordings_with_training"] == 0
    assert result["training"]["excluded_empty"] > 0
    assert result["test"]["empty_notes"] > 0
    assert sum(sum(row.values()) for row in result["model"]["confusion_expected_by_predicted"].values()) == 190
    assert sum(result["model"]["distance_counts"].values()) == 190
    assert all(row["predicted"] == result["training"]["majority"]
               for row in result["predictions"] if row["no_known_words"])


def test_held_out_labels_and_all_telemetry_are_invisible_to_predictions():
    passes = generate_passes()
    changed = deepcopy(passes)
    for item in changed:
        item.pop("rows")
        item.pop("family")
        if item["split"] == "held_out":
            item["expected"] = "URGENT"
    first = [row["predicted"] for row in evaluate_notes(passes)["predictions"]]
    assert [row["predicted"] for row in evaluate_notes(changed)["predictions"]] == first


def test_shared_id_and_copied_note_rejected():
    original = generate_passes()
    train = next(p for p in original if p["split"] == "lexicon" and p["note"])
    test = next(p for p in original if p["split"] == "held_out")
    test["note"] = "   " + train["note"].upper() + "..."
    with pytest.raises(ValueError,match="wording"):
        evaluate_notes(original)
    test["id"] = train["id"]
    with pytest.raises(ValueError,match="unique"):
        evaluate_notes(original)
