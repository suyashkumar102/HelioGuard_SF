"""Synthetic clocks and scores. No data downloads or final observations."""

from hashlib import sha256
from datetime import timedelta
import json

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("sklearn")
pytest.importorskip("netCDF4")

from helioguard.evaluation import briefing, development, forward, transitions
from helioguard.evaluation.campaign import choose_mapping
from helioguard.evaluation.development import HOUR, allowed, issue_key, protocol
from helioguard.evaluation.diagnostics import _confirmed
from helioguard.evaluation.quiet import QuietOnset
from helioguard.evaluation.splits import utc
from helioguard.evaluation.warning_evaluation import (
    hourly_curve, paired_event_recall, review_policies, score_timeline,
)
from helioguard.models.experiment import HISTORY, fit_model
from helioguard.models.hazard import NAMES, fit_hazard, person_periods

T = utc("2024-07-01T00:00:00Z")


def row(i, y=0):
    stamp = (T + i * HOUR).isoformat()
    return {"issue": {"issued_at_utc": stamp, "issue_id": stamp},
            "feature": {"issue_id": stamp, "values": {name: float(i % 7) for name in NAMES}},
            "label": {"issue_id": stamp, "event_ids": [], "y": y}}


def test_protocol_is_locked_without_archives(tmp_path, monkeypatch):
    cfg = protocol()
    assert len(cfg["folds"]) == 4 and cfg["embargo_after_horizon_hours"] == 73
    assert cfg["warnings"]["minimum_event_recall"] is None
    assert all(boundaries[-1] <= cfg["regression_only"][0] for boundaries in cfg["folds"])
    with pytest.raises(ValueError, match="Unregistered"):
        development.forward_fold(None, cfg["folds"][0][:-1]+["2026-02-01"])
    bad = tmp_path/"protocol.json"
    bad.write_text("{}")
    monkeypatch.setattr(development, "CONFIG", bad)
    with pytest.raises(ValueError, match="Unreviewed"):
        development.read_baseline()


@pytest.mark.parametrize("stamp", ["2026-01-01T00:00:00Z", "2026-06-30T23:00:00Z", "2026-07-01T00:00:00Z"])
def test_forbidden_clocks_are_synthetic_strings_only(stamp):
    for gate in (allowed, briefing.oof_time, lambda s: allowed(s, regression=True)):
        with pytest.raises(ValueError):
            gate(stamp)
    with pytest.raises(ValueError):
        paired_event_recall({"x":stamp}, set(), set())


def test_regression_is_never_corpus():
    stamp = "2025-08-01T00:00:00Z"
    assert allowed(stamp, regression=True)
    with pytest.raises(ValueError):
        briefing.oof_time(stamp)
    with pytest.raises(ValueError):
        allowed(stamp)


def test_digest_and_immutable_output(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "out.json"
    development.write_json(path, {"x":1})
    development.check_files({"out.json":development.digest(path)})
    with pytest.raises(ValueError):
        development.check_files({"out.json":"wrong"})
    with pytest.raises(FileExistsError):
        development.write_json(path, {"x":2})


def test_cross_identity_and_duplicate_denied():
    wrong = row(2)
    wrong["label"]["issue_id"] = "elsewhere"
    with pytest.raises(ValueError):
        issue_key(wrong)
    with pytest.raises(ValueError, match="Duplicate"):
        forward.report([row(1),row(1)], {"climatology":[.1,.1]}, {})
    with pytest.raises(ValueError):
        forward.block_differences([row(1),row(0)], {}, {})


def test_paired_resampling_preserves_gaps_and_alignment():
    rows = [row(24*9*i, i % 2) for i in range(8)]
    p = {forward.INCUMBENT:[.5]*8,"other":[.25]*8}
    result = forward.block_differences(rows,p,protocol())
    assert len(result) == 6 and result == forward.block_differences(rows,p,protocol())
    assert result["168h+0"]["blocks"] == 8
    assert result["168h+84"]["method_minus_reference"]["other"]["delta"] == pytest.approx(.0625)
    assert result["648h+0"]["method_minus_reference"]["other"]["interval"] is None


def test_single_class_does_not_imply_perfect_discrimination():
    report = forward.report([row(0,1),row(1,1)],{"climatology":[.7,.7]}, {})
    assert report["climatology"]["average_precision"] is report["climatology"]["roc_auc"] is None


def test_tolerance_and_dual_loss_gate():
    scores = {"history_logit":{"brier_score":.2019}, "full_logit":{"brier_score":.2008},
              "lightgbm_7":{"brier_score":.20}}
    assert forward.select(scores,.002) == "history_logit"
    scores["history_logit"]["brier_score"] = .208
    assert forward.select(scores,.002) == "full_logit"
    # Better Brier, much worse log loss on an extreme miss.
    method, scores = choose_mapping([1,1,1,1], {"identity":[.45]*4,"sigmoid":[1.,1.,1.,.0001]})
    assert scores["sigmoid"]["brier_score"] < scores["identity"]["brier_score"]
    assert method == "identity"


def test_fit_transform_and_reload_parity(tmp_path):
    train = [row(i,i%2) for i in range(26)]
    train[0]["feature"]["values"][HISTORY[0]] = None
    fit = fit_model("history_logit",train,102)
    future = [row(60), row(61)]
    future[-1]["feature"]["values"][HISTORY[0]] = 1e5
    assert max(fit.centers) < 7
    maps = {"identity":{}, "sigmoid":{"slope":.8,"intercept":-.1}}
    forward.save_estimator(tmp_path, fit, maps)
    pred = forward.calibrate(fit.margin(future),maps)
    forward.reload_check(tmp_path,fit,future,pred)
    path = tmp_path/"history_logit.json"
    model = json.loads(path.read_text())
    model["features"].reverse()
    path.write_text(json.dumps(model))
    with pytest.raises(ValueError,match="ordering"):
        forward.reload_check(tmp_path,fit,future,pred)


def test_registered_output_is_content_addressed():
    from pathlib import Path
    evidence = json.loads(Path("configs/science/p4-evidence-v1.json").read_bytes())
    assert evidence["protocol_sha256"] == sha256(development.CONFIG.read_bytes()).hexdigest()
    assert len(evidence["forecast_sha256"]) == 8
    assert sum(f["matched"] for f in evidence["folds"]) == 7680
    assert [f["quarter"] for f in evidence["folds"]] == [f[-2] for f in protocol()["folds"]]


def test_exposure_and_boundary_censoring():
    assert person_periods([6,6.01,None,24],[6,7,11,24]) == [
        (0,0,1),(1,0,0),(1,1,1),(2,0,0),(3,0,0),(3,1,0),(3,2,0),(3,3,1)]
    for lead in (0,2,25):
        with pytest.raises(ValueError):
            person_periods([lead],[1])


def test_hazard_censor_and_reload():
    rows = [row(i) for i in range(36)]
    h = fit_hazard(rows,[None,12,3]*12,[24,12,3]*12,.1)
    probs = h.predict(rows)
    assert all(0 <= p <= 1 for p in probs)
    clone = type(h)(**{k:np.array(v) for k,v in h.parameters().items()})
    assert probs == clone.predict(rows)
    with pytest.raises(ValueError):
        fit_hazard(rows,[None]*36,[24]*36,.1)


def test_quiet_past_knowledge_and_target_separation():
    entries = {"a":{"usable":True, "available_at_utc":T.isoformat()},
               "b":{"usable":False, "available_at_utc":T.isoformat()}}
    assert transitions.visible_catalog(entries,T) == {}
    assert list(transitions.visible_catalog(entries,T+HOUR)) == ["a"]
    sample = row(1,1)
    sample["label"]["event_ids"] = ["ongoing-cluster"]
    alternate, leads = transitions.conditional([sample],{})
    assert leads == [None] and alternate[0]["label"]["y"] == 0
    assert sample["label"]["y"] == 1
    first = {"ongoing-cluster": QuietOnset("ongoing-cluster",T+25*HOUR)}
    assert transitions.first_lead(sample,first) == 24


def test_expired_episode_is_not_a_fresh_warning():
    rows = [row(i) for i in range(29)]
    scores = [.61]*29
    warnings = _confirmed(rows, scores, .35)
    assert len(warnings)==1 and warnings[0].horizon_end == T+25*HOUR
    event = QuietOnset("late",T+27*HOUR+timedelta(minutes=38))
    report = transitions.episode_summary(rows,scores,.35,{issue_key(r) for r in rows},{"late":event})
    assert report["missed_onsets"] == report["false_warning_count"] == 1
    assert (event.onset_at-warnings[0].horizon_end).total_seconds()/60 == 158


def test_confirmation_lead_and_missing_hour_reset():
    rows = [row(i) for i in (0,2,3)]
    keys = {issue_key(r) for r in rows}
    event = QuietOnset("x",T+5*HOUR)
    args = (rows,[.5]*3,.35,keys,{"x":event})
    assert transitions.episode_summary(*args,lead=1)["median_lead_hours"] == 2
    late = transitions.episode_summary(*args,lead=3)
    assert late["too_late"] == 1 and late["detected_onsets"] == 0
    assert transitions.episode_summary(*args,exclude={issue_key(rows[-1])})["detected_onsets"] == 0


def test_hourly_curve_and_confirmed_episode_are_distinct():
    rows = [row(i,1) for i in range(3)]
    keys = [issue_key(r) for r in rows]
    curve = hourly_curve(rows,[.35]*3,[.35])[0]
    assert (curve["warning_hours"],curve["adjacent_positive_hours"]) == (3,2)
    trace = [dict(issue_id=k, active=True, episode_id="a", trigger=kind)
             for k,kind in zip(keys, ["start","repeat","escalation"])]
    result = score_timeline(keys,keys,{"one":T+HOUR,"two":T+2*HOUR},trace)
    assert result["hits"] == result["misses"] == 1 and result["repeats"] == 2
    assert result["lead_minutes"] == 60
    assert score_timeline(keys,keys[1:],{},trace)["unresolved"] == 1
    with pytest.raises(ValueError, match="verified exposure"):
        score_timeline(keys,keys,{"later":T+30*HOUR},trace)
    trace[2]["trigger"]="start"
    with pytest.raises(ValueError):
        score_timeline(keys,keys,{},trace)


def test_policy_must_clear_every_fold():
    a = dict(event_recall=.8, false_per_day=.2, hours_per_day=5., misses=1, false_episodes=1,
             warning_hours=6, repeats=0, unresolved=0)
    arms = {"one":{"a":a,"b":dict(a,event_recall=.1)}}
    assert review_policies(arms,{},{"a","b"})["reason"] == "unapproved_budget"
    budget = dict(minimum_event_recall=.7, maximum_false_episodes_per_day=.4, maximum_warning_hours_per_day=8)
    assert review_policies(arms,budget,{"a","b"})["candidate"] is None
    arms["one"]["b"] = a
    assert review_policies(arms,budget,{"a","b"})["candidate"] == "one"
