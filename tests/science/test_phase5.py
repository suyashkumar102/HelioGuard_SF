"""Exercise the Phase 5 lock and the research-only release decision."""

from pathlib import Path

import pytest

pytest.importorskip("numpy")
pytest.importorskip("sklearn")

from helioguard.evaluation.phase5 import DESIGN, load_design, review


def test_phase5_design_is_pinned(tmp_path):
    assert load_design(DESIGN)["confirmation"]["promotion"] is False
    changed = tmp_path / "design.json"
    changed.write_bytes(Path(DESIGN).read_bytes() + b" ")
    with pytest.raises(ValueError, match="design digest mismatch"):
        load_design(changed)


def test_phase5_claim_needs_paired_evidence_and_cannot_enable_serving():
    design = load_design(DESIGN)
    candidate = design["primary"]["candidate"]
    reference = design["primary"]["reference"]
    comparison = {
        candidate: {"brier_score": .18, "log_loss": .50},
        reference: {"brier_score": .19, "log_loss": .53},
    }
    results = {str(fold): {"metrics": comparison} for fold in range(4)}
    pair = {candidate: {"interval": [-.012, -.003]}}
    paired = {key: {"method_minus_reference": pair}
              for key in ("96h+0", "96h+48", "168h+0", "168h+84", "648h+0", "648h+324")}
    qualifying = review(results, comparison, paired, design)
    assert qualifying["merits_independent_confirmation"] is True
    assert qualifying["serving_decision"] == "retain_incumbent"
    assert qualifying["promotion"] is False

    paired["168h+0"] = {"method_minus_reference": {candidate: {"interval": [-.012, .001]}}}
    assert review(results, comparison, paired, design)["merits_independent_confirmation"] is False
