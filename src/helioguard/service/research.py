"""Atomically publish a frozen, retrospective development run for replay."""

from argparse import ArgumentParser
from contextlib import closing
from datetime import timedelta
from hashlib import sha256
import json
from math import isclose
from pathlib import Path

from helioguard.config import Settings
from helioguard.data.edition_study import OUTPUT, read_tape
from helioguard.data.records import IssueContext, TARGET_ID
from helioguard.evaluation.splits import utc
from helioguard.evaluation.study import load_study
from helioguard.features import FeatureRow
from helioguard.features.temporal import SPEC
from helioguard.models import load_bundle
from .issuance import issue_from_features
from .storage import Ledger


def publish(output: Path, ledger: Ledger) -> dict:
    study = load_study(output)
    pointer = json.loads((output / "artifact.json").read_bytes())
    view_raw = (output / "verification.json").read_bytes()
    predictions_raw = (output / "audit-predictions.jsonl").read_bytes()
    if (sha256(view_raw).hexdigest() != pointer["verification_sha256"]
            or sha256(predictions_raw).hexdigest() != pointer["predictions_sha256"]):
        raise ValueError("Development evidence or prediction file was modified")
    view = json.loads(view_raw)
    run_id = view["run_id"]
    model_path = Path(pointer["manifest"])
    bundle = load_bundle(model_path, expected_sha256=pointer["sha256"])
    manifest = json.loads(model_path.read_bytes())
    if (bundle.scope != "hindcast_only" or not bundle.bundle_id.startswith(run_id + "-")
            or view["claim_state"] != "development" or view["split_id"] != study.split.split_id
            or manifest["split_id"] != study.split.split_id
            or manifest["training_data"]["data_digest"] != study.dataset["issues_sha256"]):
        raise ValueError("Artifact and study lineage must agree")
    scores = {row["issue_id"]: row["probabilities"]["selected"]
              for row in map(json.loads, predictions_raw.splitlines())}
    expected = {row.issue_id for row in study.split.eligible["audit"]
                if study.issues[row.issue_id]["feature"]["quality"]["state"] != "unavailable"}
    if set(scores) != expected:
        raise ValueError("Prediction grid differs from the supported audit grid")
    tape = read_tape()
    if tape.snapshot_id != study.dataset["inputs"]["snapshot_id"]:
        raise ValueError("Archive and study snapshot differ")
    block = study.split.blocks["audit"]
    grid = study.split.eligible["audit"]
    with ledger.transaction(write=True):
        existing = ledger.verification(run_id)
        if existing is not None:
            if view != existing:
                raise ValueError("The run ID is already published with different evidence")
            return {"run_id": run_id, "state": "already_published"}
        ledger.register_run(run_id, TARGET_ID, "hindcast", split_id=study.split.split_id)
        ledger.put_observations(run_id, tape.observations(block.start - timedelta(days=3), block.end))
        count = 0
        for item in grid:
            row = study.issues[item.issue_id]
            issue = IssueContext.model_validate(row["issue"])
            forecast = issue_from_features(ledger, issue=issue, run_id=run_id, mode="hindcast",
                                           feature=FeatureRow.model_validate(row["feature"]), spec=SPEC, bundle=bundle)
            estimate = forecast["probability"]
            if estimate is None:
                if item.issue_id in scores:
                    raise ValueError("Unexpected abstention while reconstructing issued probabilities")
            elif not isclose(scores[item.issue_id], estimate, rel_tol=0, abs_tol=1e-10):
                raise ValueError("Reconstructed forecast differs from the development run")
            if item.outcome is not None:
                label = row["label"]
                ledger.add_outcome_revision(forecast["forecast_id"], label["label_version"], label,
                                            verified_at=utc(label["mature_at_utc"]))
                count += 1
        ledger.publish_verification(view)
    return {"run_id": run_id, "attempted": len(grid), "issued": len(scores), "verified_labels": count}


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--ledger", type=Path, default=Settings().ledger_path)
    args = parser.parse_args()
    with closing(Ledger(args.ledger)) as ledger:
        print(json.dumps(publish(args.output, ledger)))
