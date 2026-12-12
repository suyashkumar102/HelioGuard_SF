import pytest

from helioguard.service.storage import Ledger


def test_issue_is_idempotent_for_the_contract_key():
    ledger = Ledger()
    record = {
        "mode": "live",
        "run_id": "run-1",
        "nominal_issue_at_utc": "2026-01-01T00:00:00Z",
        "target_id": "m1-onset-24h",
        "probability": 0.0,
    }
    first = ledger.issue(record)
    second = ledger.issue(dict(record, probability=0.9, forecast_id="different"))
    assert second == first


def test_outcome_revisions_are_independently_versioned():
    ledger = Ledger()
    record = ledger.issue({
        "mode": "hindcast",
        "run_id": "run-1",
        "nominal_issue_at_utc": "2026-01-01T00:00:00Z",
        "target_id": "m1-onset-24h",
    })
    ledger.add_outcome_revision(record["forecast_id"], 1, {"state": "pending"})
    ledger.add_outcome_revision(record["forecast_id"], 2, {"state": "verified", "y": 1})
    with pytest.raises(Exception):
        ledger.add_outcome_revision(record["forecast_id"], 2, {"state": "verified", "y": 0})
