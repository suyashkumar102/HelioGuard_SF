"""Synthetic verification and policy tests, plus the bundled historical replay contract."""

from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
import json

from fastapi.testclient import TestClient
import pytest

from helioguard.api import create_app
from helioguard.config import Settings
from helioguard.data.records import IssueContext
from helioguard.data.xrs import Capture
from helioguard.evaluation.warning_preview import simulate
from helioguard.models.live_transfer import load_experimental_bundle, qualification_failures
from helioguard.service.briefing import briefing
from helioguard.service.prospective import build_live_outcome, edition_review_time
from helioguard.service.read import iso_utc


def test_warning_simulation_has_no_backdating_and_rechecks_cooldown():
    start = datetime(2024, 8, 1, tzinfo=UTC)
    hours = [iso_utc(start + timedelta(hours=i)) for i in range(52)]
    scores = dict.fromkeys(hours, .35)
    fixed = list(simulate(hours, scores, cut=.35, confirmation=2, cooldown=0, renew=False))
    renewed = list(simulate(hours, scores, cut=.35, confirmation=2, cooldown=25, renew=True))
    assert [i for i, row in enumerate(fixed) if row["trigger"]] == [1]
    assert sum(row["active"] for row in fixed) == 24
    assert [i for i, row in enumerate(renewed) if row["trigger"]] == [1, 26, 51]
    assert renewed[25]["suppressed"] is True and renewed[26]["renewal"] is True
    scores.pop(hours[1])
    assert not any(row["active"] for row in simulate(hours[:3], scores, cut=.35, confirmation=2, cooldown=0, renew=True))


def test_prospective_outcomes_wait_for_observed_editions_and_preserve_correction_clock():
    first = date(2020, 8, 1)
    second = first + timedelta(days=1)
    issue_at = datetime(2020, 8, 1, 12, tzinfo=UTC)
    row = IssueContext(issue_id="synthetic", nominal_issue_at_utc=issue_at, issued_at_utc=issue_at,
                       input_cutoff_utc=issue_at).model_dump(mode="json")
    row["horizon_end_utc"] = iso_utc(issue_at + timedelta(days=1))

    def edition(day, onset, peak, end, reported, *, later=0):
        receipt = edition_review_time(day) + timedelta(hours=later)
        created = edition_review_time(day) - timedelta(hours=20)
        text = (f":Product: {day:%Y%m%d}events.txt\n:Created: {created:%Y %b %d %H%M} UT\n"
                f":Date: {day:%Y %m %d}\n1234 {onset} {peak} {end} G18 5 XRA 1-8A {reported}\n")
        return Capture("fixture:noaa", text.encode(), receipt, created)

    editions = {first: edition(first, "1100", "1105", "1110", "M9.0"),
                second: edition(second, "1200", "1205", "1210", "M1.2")}
    review = edition_review_time(second)
    assert build_live_outcome(row, editions, as_of=review - timedelta(seconds=1)) is None
    positive = build_live_outcome(row, editions, as_of=review)
    assert positive.state == "verified" and positive.y == 1 and positive.mature_at_utc == review
    editions[second] = edition(second, "1201", "1205", "1210", "M1.2", later=1)
    assert build_live_outcome(row, editions, as_of=review) is None
    corrected = build_live_outcome(row, editions, as_of=review + timedelta(hours=1))
    assert corrected.y == 0 and corrected.mature_at_utc == review + timedelta(hours=1)
    assert corrected.label_version != positive.label_version
    editions[second] = edition(second, "1201", "////", "1210", "M1.2")
    assert build_live_outcome(row, editions, as_of=review) is None


def test_transfer_checks_content_and_operating_support(tmp_path):
    report = tmp_path / "report.json"
    report.write_text("{}", encoding="utf8")
    with pytest.raises(ValueError, match="digest"):
        load_experimental_bundle(tmp_path / "unused.json", parent_sha256="unused", evidence_path=report,
                                 evidence_sha256="0" * 64)
    metrics = dict(paired_issues=23, archive_eligible_issues=24, paired_utc_days=1, paired_without_m_excursions=23,
                   p95_probability_delta=.002, max_probability_delta=.01, persistence_bin_disagreements=0,
                   selected_feature_null_disagreements=0)
    assert qualification_failures(metrics) == ("insufficient_paired_windows", "live_feature_unavailable_in_archive_eligible_window")


def test_briefing_rejects_forged_claim_and_respects_case_cursor(tmp_path):
    config = Settings(_env_file=None, ledger_path=tmp_path / "empty.sqlite")
    with TestClient(create_app(config)) as client:
        case = client.get("/api/v1/cases/aug-07").json()
        url = "/api/v1/cases/aug-07/briefing"
        assert client.get(url, params={"intent": "outcome"}).json()["facts"] == []
        early = client.get(url, params={"intent": "outcome", "view": "scored", "as_of": case["forecast"]["horizon_end_utc"]})
        assert early.json()["facts"] == []
        mature = client.get(url, params={"intent": "outcome", "view": "scored", "as_of": case["review_at_utc"]})
        assert "M3.9" in mature.json()["facts"][0]
        asserted = briefing(case, "baseline", {"template_id": "baseline", "ordered_fact_ids": ["persistence", "forecast_probability"],
                                              "caveat_ids": ["baseline", "retrospective"]})
        assert asserted["source"] == "validated_plan" and asserted["facts"][0].startswith("XRS persistence")
        proposal = dict(asserted["plan"], ordered_fact_ids=["persistence", "99.9% or M3.9"])
        assert briefing(case, "baseline", proposal)["source"] == "local_rules"
        assert briefing(case, "baseline", dict(asserted["plan"], caveat_ids=[]))["source"] == "local_rules"


def test_warning_preview_only_serves_operator_pinned_report(tmp_path):
    path = tmp_path / "report.json"
    payload = json.dumps({"scope": "research_preview", "policy_count": 264}).encode()
    path.write_bytes(payload)
    config = Settings(_env_file=None, warning_preview_path=path, warning_preview_sha256=sha256(payload).hexdigest())
    with TestClient(create_app(config)) as client:
        assert client.get("/api/v1/warning-preview").json()["report"]["policy_count"] == 264
        path.write_bytes(payload + b" ")
        assert client.get("/api/v1/warning-preview").status_code == 503
