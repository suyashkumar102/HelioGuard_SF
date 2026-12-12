"""Replay the pinned scorer and briefing examples without touching the live ledger."""

from argparse import ArgumentParser
from contextlib import closing
import json
from math import fsum, isclose
from pathlib import Path
from statistics import median, quantiles
from time import perf_counter

from helioguard.data.records import IssueContext
from helioguard.data.snapshots import InputSnapshot, seal_snapshot
from helioguard.evaluation.development import digest, write_json
from helioguard.evaluation.splits import utc
from helioguard.features.temporal import SPEC, snapshot_features
from helioguard.models.live_transfer import load_experimental_bundle
from helioguard.service.briefing import QUESTIONS, briefing
from helioguard.service.cases import case_at, research_ledger
from helioguard.service.issuance import issue_from_features, issue_snapshot
from helioguard.service.live import EXPERIMENTAL_RUN_ID
from helioguard.service.read import envelope
from helioguard.service.storage import Ledger

PARENT = Path("artifacts/phase3/goes18-research-4e5f108087050724/manifest.json")
PARENT_SHA256 = "b3e4bb5fb61ee574c6cb82d952b6990baf717f124e4621c7b7075e621bd53931"
TRANSFER = Path("experiments/outputs/p45-live/compatibility-v2.json")
TRANSFER_SHA256 = "7383b0cae4b51886129f16613cd8494337ff0f32616c22235bb478392ed272ff"
SNAPSHOT_SHA256 = "4fe8e17b97c45289763e15f8ad9b2e7b66c59f1dece5c5a16aa2f780a383aa94"
ISSUE_ID = "live-goes18-experimental-v1:2026-12-11T17:00:00Z"
ISSUED_AT = "2026-12-11T17:24:30.709976Z"
FORECAST_ID = "fcst_232e41fb664340f99828fc2caef533bc"
TOLERANCE = 1e-9


def replay_live(input_root, snapshot_path):
    bundle = load_experimental_bundle(
        input_root / PARENT, parent_sha256=PARENT_SHA256, evidence_path=input_root / TRANSFER,
        evidence_sha256=TRANSFER_SHA256,
    )
    if digest(snapshot_path) != SNAPSHOT_SHA256:
        raise ValueError("Archived NOAA snapshot digest mismatch")
    snapshot = InputSnapshot.model_validate_json(snapshot_path.read_bytes())
    if snapshot.availability_basis != "observed" or seal_snapshot(snapshot).snapshot_id != snapshot.snapshot_id:
        raise ValueError("Archived NOAA snapshot identity mismatch")
    issue = IssueContext(issue_id=ISSUE_ID, nominal_issue_at_utc=utc("2026-12-11T17:00:00Z"),
                         issued_at_utc=utc(ISSUED_AT), input_cutoff_utc=utc(ISSUED_AT))
    with closing(Ledger()) as ledger:
        result = issue_snapshot(ledger, issue=issue, run_id=EXPERIMENTAL_RUN_ID, mode="live",
                                snapshot=snapshot, spec=SPEC, bundle=bundle)
    if (result["bundle_id"] != bundle.bundle_id or result["availability"] != "degraded"
            or result["reason"] != "partial_coverage"
            or not isclose(result["probability"], .09196678493394202, abs_tol=TOLERANCE, rel_tol=0)
            or not isclose(result["baseline"]["probability"], .3350182299605934, abs_tol=TOLERANCE, rel_tol=0)
            or result["policy_id"] is not None):
        raise ValueError("Archived live forecast did not reproduce")
    explanation = result["explanation"]
    reconstructed = explanation["base_value"] + fsum(c["value"] for c in explanation["contributions"])
    if (explanation["scale"] != "log_odds"
            or not isclose(reconstructed, explanation["output_value"], abs_tol=TOLERANCE, rel_tol=0)
            or not isclose(explanation["output_value"], -2.6026360283990275, abs_tol=TOLERANCE, rel_tol=0)):
        raise ValueError("Signed explanation does not reconstruct the raw margin")

    feature = snapshot_features(snapshot, issue, SPEC)
    missing = feature.model_copy(update={"values": dict(feature.values, floor_72h=None)})
    with closing(Ledger()) as ledger:
        abstention = issue_from_features(ledger, issue=issue, run_id="fixture-phase5-missing-input", mode="live",
                                         feature=missing, snapshot=snapshot, spec=SPEC, bundle=bundle)
    if (abstention["availability"] != "unavailable" or abstention["probability"] is not None
            or abstention["reason"] != "missing_model_inputs"):
        raise ValueError("Expected abstention on an intentionally omitted required feature")
    return {
        "source": "saved_receipt_replay", "snapshot_sha256": SNAPSHOT_SHA256, "original_forecast_id": FORECAST_ID,
        "latest_forecast_sample": envelope(forecast=dict(result, forecast_id="fixture-phase5-saved-noaa"),
                                           empty_reason=None),
        "abstention_fixture": {"fixture_only": True, "mutation": "omit floor_72h from archived feature row",
                               "response": envelope(forecast=dict(abstention, forecast_id="fixture-phase5-abstention"),
                                                    empty_reason=None)},
    }


def check_briefing():
    timings, cases = [], []
    for slug, expected_class in (("aug-07", "M3.9"), ("aug-02", "M2.9")):
        with closing(research_ledger()) as ledger:
            case = case_at(ledger, slug, None, scored=False)
            mature = case_at(ledger, slug, utc(case["review_at_utc"]), scored=True)
        expected_probability = f"HelioGuard {case['forecast']['probability']:.2%}"
        expected_persistence = f"XRS persistence {case['persistence_probability']:.2%}"
        outcome = mature["result"]["event"]
        expected_outcome = f"Verified {expected_class} flare at {outcome['onset_at_utc']}"
        if (briefing(case, "outcome")["facts"] or briefing(mature, "outcome")["facts"] != [expected_outcome]
                or briefing(case, "baseline")["facts"] != [expected_probability, expected_persistence]
                or briefing(case, "drivers")["facts"][0] != expected_probability):
            raise ValueError(f"Incorrect local briefing facts or maturity at {slug}")
        baseline = briefing(case, "baseline")
        for change in ({"caveat_ids": []}, {"ordered_fact_ids": ["unsupported_fact_id"]}):
            proposal = dict(baseline["plan"], **change)
            actual = briefing(case, "baseline", proposal)
            if actual != baseline:
                raise ValueError(f"Invalid briefing plan changed the fallback at {slug}")
        for _ in range(32):
            for intent in QUESTIONS:
                start = perf_counter()
                response = briefing(case, intent)
                timings.append((perf_counter() - start) * 1000)
                if response["source"] != "local_rules" or not response["caveats"]:
                    raise ValueError(f"Incorrect local briefing provenance at {slug}")
        cases.append({"slug": slug, "archived_probability": case["forecast"]["probability"],
                      "outcome_withheld_before_review": True, "class_after_review": expected_class})
    return {"cases": cases, "calls": len(timings), "render_p50_ms": median(timings),
            "render_p95_ms": quantiles(timings, n=100)[94], "scope": "local_renderer_only"}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--input-root", required=True, type=Path)
    parser.add_argument("--live-snapshot", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = {"live": replay_live(args.input_root, args.live_snapshot), "briefing": check_briefing()}
    write_json(args.output, result)
    print(json.dumps({"output": str(args.output), "sha256": digest(args.output),
                      "briefing": result["briefing"]}))


if __name__ == "__main__":
    main()
