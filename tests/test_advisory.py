"""Optional probes stay deterministic and never modify the original decision."""
from copy import deepcopy
from passreview.advisory import novelty, perturb_trace, reference_forest, robustness
from passreview.config import config
from passreview.engine import assess
from passreview.simulator import demo_passes


def test_robustness_is_a_separate_rehearsal():
    demo = demo_passes()[1]
    original = deepcopy(demo)
    result = assess(demo["rows"],demo["note"])
    before = robustness(demo["rows"],demo["note"])
    assert before == robustness(demo["rows"],demo["note"])
    assert before["total"]==3 and before["baseline"]=="URGENT"
    assert before["stable_count"]==sum(c["severity"]=="URGENT" for c in before["cases"])
    assert any(c["note"] != demo["note"] for c in before["cases"])
    assert demo == original and assess(demo["rows"],demo["note"]) == result
    assert robustness(demo["rows"],"")["total"]==1


def test_bounded_jitter_preserves_clocks_gaps_and_counts():
    rows = demo_passes()[3]["rows"]
    copy = perturb_trace(rows)
    for a,b in zip(rows,copy):
        assert (a["t"],a["reset_counter"]) == (b["t"],b["reset_counter"])
        for key,bound in config("advisory")["noise_bounds"].items():
            if a[key] is None:
                assert b[key] is None
            else:
                assert abs(a[key]-b[key]) <= bound


def test_novelty_fit_is_lazy_reproducible_and_advisory():
    reference_forest.cache_clear()
    assert novelty([])["score"] is None
    assert reference_forest.cache_info().currsize == 0
    demo = demo_passes()[4]
    original = deepcopy(demo)
    result = assess(demo["rows"],demo["note"])
    first = novelty(demo["rows"])
    assert isinstance(first["score"],float) and "advisory" in first["text"]
    assert reference_forest.cache_info().currsize==1
    assert novelty(demo["rows"])==first
    reference_forest.cache_clear()
    assert novelty(demo["rows"])==first
    assert demo == original and assess(demo["rows"],demo["note"]) == result
