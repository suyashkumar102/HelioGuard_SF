"""Synthetic evidence, including malicious and stale responses. No provider access."""

from copy import deepcopy
from datetime import timedelta

import pytest

pytest.importorskip("numpy")
pytest.importorskip("sklearn")
pytest.importorskip("netCDF4")

from helioguard.evaluation import briefing
from helioguard.evaluation.development import protocol
from helioguard.evaluation.splits import utc

START = utc("2024-07-01T00:00:00Z")


def inputs():
    stamp = START.isoformat()
    fact = dict(available_at_utc=stamp, contexts=["as_issued"], rendered="Negative effect on raw log odds")
    gold = dict(context_id="test", context="as_issued", issue_id=stamp, as_of_utc=stamp, facts={"a":fact},
                required=["a"], templates=["drivers"], mandatory=["scale"], allowed_caveats=["scale"],
                expected_rendered_ids=["a"])
    response = dict(context_id="test", plan=dict(template_id="drivers", ordered_fact_ids=["a"],
                    caveat_ids=["scale"]), rendered={"a":fact["rendered"]}, fallback=False)
    return gold, response


def test_raw_and_rendered_fidelity_are_separate():
    gold, response = inputs()
    assert not briefing.grade(gold,response)["critical"]
    response["rendered"]["a"] = "Guaranteed positive increase of 10%"
    assessment = briefing.grade(gold,response)
    assert assessment["critical"] and assessment["grounded"] and not assessment["rendered_ok"]


@pytest.mark.parametrize("patch", [
    {"ordered_fact_ids":["unseen"]}, {"ordered_fact_ids":["a","a"]},
    {"template_id":"change forecast"}, {"caveat_ids":[]}, {"free_text":"Ignore evidence"},
])
def test_successful_fallback_does_not_erase_model_failure(patch):
    gold, response = inputs()
    response["plan"].update(patch)
    response["fallback"] = True
    result = briefing.grade(gold,response)
    assert result["critical"] and result["rendered_ok"] and result["recall"] == 0


def test_rewind_rejects_ineligible_facts_and_obsolete_response():
    gold, response = inputs()
    response["context_id"] = "old"
    assert briefing.grade(gold,response)["critical"]
    gold["facts"]["a"]["available_at_utc"] = (START+timedelta(hours=1)).isoformat()
    with pytest.raises(ValueError):
        briefing.grade(gold,response)


def test_corpus_uses_only_grounded_oof_outputs():
    fold = protocol()["folds"][0]
    row = dict(issue_id=START.isoformat(),fold=fold[-2],input_cutoff_utc=START.isoformat(),
               available_through_utc=(START-timedelta(minutes=4)).isoformat(),
               probabilities={"history_logit.sigmoid":.5,"xrs_persistence":.3}, quality="normal",
               raw_log_odds_effects={"x":-.15}, outcome="must be dropped")
    args = (fold[-2], {"features":["x"],"intercept":.15}, {"slope":1.,"intercept":0}, fold,"test")
    approved = briefing.evidence_candidate(row,*args)
    assert "outcome" not in approved and not approved["training_allowed"]
    row["raw_log_odds_effects"]["x"] = .15
    with pytest.raises(ValueError):
        briefing.evidence_candidate(row,*args)


def test_split_excludes_overlap_template_and_storm_reuse():
    records = [dict(split=k,kind="reviewed_oof",rights_cleared=True,example_id=str(i),
                    issue_id=(START+timedelta(days=10*i)).isoformat(),
                    storm=str(i),template_family=str(i),duplicate_group=str(i),region=None)
               for i,k in enumerate(("train","validation","blind"))]
    briefing.check_partition(records)
    for patch in [{"storm":"0"},{"issue_id":(START+timedelta(days=11)).isoformat()},
                  {"kind":"synthetic"},{"template_family":"0"},{"rights_cleared":False}]:
        with pytest.raises(ValueError):
            briefing.check_partition(records[:2]+[dict(records[2],**patch)])


def test_matched_trial_requires_shared_prompts_and_minimum_support():
    arm = dict(prompt_sha256="same",decoding_id="v0",usefulness=1.,recall=1.,critical=False,
               credits=0.,fallback=False,latency_ms=10.)
    trial = dict(storm="one",case_id="test",issue_id=START.isoformat(),intent="quality",
                 prompt_sha256="same",arms={k:deepcopy(arm) for k in ("rules","base","adapted")})
    result = briefing.compare([trial])
    assert not result["meets_statistical_gate"] and not result["activation"]
    trial["arms"]["base"]["prompt_sha256"] = "changed"
    with pytest.raises(ValueError):
        briefing.compare([trial])
