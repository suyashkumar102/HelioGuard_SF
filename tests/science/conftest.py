from datetime import timedelta
import json
from pathlib import Path

import pytest

from helioguard.evaluation.splits import ROLES, TARGET_ID, TimeBlock, build_manifest, utc, utc_text


@pytest.fixture
def science_fixture():
    path = Path(__file__).resolve().parents[2] / "docs/team/fixtures/science_v0.json"
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def pilot():
    start = utc("2020-01-01T00:00:00Z")
    day = timedelta(days=1)
    hour = timedelta(hours=1)
    blocks = {role: TimeBlock(start + i * 6 * day, start + (i + 1) * 6 * day)
              for i, role in enumerate(ROLES)}
    provenance = {"feature_schema_id": "fixture-test-features", "snapshot_id": "fixture-snapshots",
                  "snapshot_sha256": "fixture-digest", "label_version": "fixture-labels",
                  "label_sha256": "fixture-label-digest"}
    issues, labels = {}, {}

    def add(key, time, outcome, maturity_offset=hour):
        issues[key] = {"issue_id": key, "target_id": TARGET_ID, "issued_at_utc": utc_text(time),
                       "input_cutoff_utc": utc_text(time)}
        labels[key] = {
            "target_id": TARGET_ID, "issue_id": key, "label_version": provenance["label_version"],
            "horizon_end_utc": utc_text(time + day), "state": "verified" if outcome is not None else "pending",
            "y": outcome, "mature_at_utc": utc_text(time + day + maturity_offset) if outcome is not None else None,
        }

    for role, block in blocks.items():
        for i in range(4):
            add(f"{role}-{i}", block.start + i * day, i % 2)
    add("train-exact-horizon", blocks["train"].end - day, 1)
    add("train-exact-maturity", blocks["train"].end - day - hour, 1)
    add("train-unknown", blocks["train"].start + hour, None)
    add("selection-unknown", blocks["selection"].start + hour, None)
    for key in tuple(labels):
        if key.startswith("final_test"):
            labels.pop(key)
    return issues, labels, blocks, provenance


@pytest.fixture
def splits(pilot):
    issues, labels, blocks, provenance = pilot
    return build_manifest(issues.values(), labels, blocks, provenance)
