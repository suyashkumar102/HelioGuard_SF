"""Cross-workstream regressions for persisted API observations and replay."""

from contextlib import closing
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient
import pytest

from helioguard.api import create_app
from helioguard.config import Settings
from helioguard.data.xrs import Observation
from helioguard.service.read import iso_utc, parse_utc
from helioguard.service.storage import Ledger


FIXTURE = json.loads((Path(__file__).parents[2] / "docs/team/fixtures/api_v0.json").read_bytes())
ISSUE = FIXTURE["replay_as_issued"]["forecasts"][0]
RUN = ISSUE["run_id"]
START = parse_utc(ISSUE["issued_at_utc"])
TARGET = ISSUE["target_id"]


@pytest.fixture
def config(tmp_path):
    return Settings(_env_file=None, ledger_path=tmp_path / "ledger.sqlite",
                    web_root=None, allowed_origins=(), replay_context_hours=72)


def replay(client, at, view="as_issued", run=RUN):
    response = client.get(f"/api/v1/replays/{run}", params={"as_of": iso_utc(at), "view": view})
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    return response.json()


def fixture_observation(**changes):
    return Observation.model_validate(dict(FIXTURE["replay_as_issued"]["observations"][1], **changes))


def test_replay_filters_closure_receipts_issues_advisories_and_outcome_revisions(config):
    observation = fixture_observation()
    slot = observation.sample_at_utc
    new = observation.model_copy(update={"revision": 1, "available_at_utc": START + timedelta(minutes=50),
                                         "flux_w_m2": 5e-7, "quality_flags": ("electron_contamination",)})
    open_bucket = fixture_observation(sample_at_utc=iso_utc(START), bucket_end_utc=iso_utc(START + timedelta(minutes=1)),
                                      available_at_utc=iso_utc(START))
    late_bucket = fixture_observation(sample_at_utc=iso_utc(slot + timedelta(minutes=1)),
                                      bucket_end_utc=iso_utc(slot + timedelta(minutes=2)),
                                      available_at_utc=iso_utc(START + timedelta(minutes=30)))
    out_of_scope = fixture_observation(satellite_id="different-replay-stream")
    future = FIXTURE["replay_scored_after_maturity"]["forecasts"][1]
    advisory = dict(FIXTURE["replay_as_issued"]["advisories"][0],
                    triggered_at_utc=iso_utc(START + timedelta(minutes=25)))
    original = FIXTURE["replay_scored_after_maturity"]["outcomes"][0]
    verified = parse_utc(original["verified_at_utc"])
    correction = verified + timedelta(hours=2)
    corrected_label = dict(original["label"], y=0, event_ids=[], mature_at_utc=iso_utc(correction))
    with closing(Ledger(config.ledger_path)) as ledger:
        ledger.register_run(RUN, TARGET, "archive")
        ledger.put_observations(RUN, (observation, new, open_bucket, late_bucket))
        ledger.put_observations("other", (out_of_scope,))
        ledger.issue(ISSUE, advisory=advisory)
        ledger.issue(future)
        ledger.add_outcome_revision(ISSUE["forecast_id"], "001", original["label"], verified_at=verified)
        ledger.add_outcome_revision(ISSUE["forecast_id"], "1", corrected_label, verified_at=correction)
        with pytest.raises(ValueError, match="label maturity"):
            ledger.add_outcome_revision(ISSUE["forecast_id"], "too-early", corrected_label, verified_at=verified)

    with TestClient(create_app(config)) as client:
        early = replay(client, START + timedelta(seconds=20), "scored")
        assert [row["sample_at_utc"] for row in early["observations"]] == [iso_utc(slot)]
        assert early["observations"][0]["revision"] == 0
        assert [row["forecast_id"] for row in early["forecasts"]] == [ISSUE["forecast_id"]]
        assert early["advisories"] == early["outcomes"] == []
        after = replay(client, START + timedelta(minutes=59))
        assert len(after["observations"]) == 3
        assert after["observations"][0]["revision"] == 1
        assert after["observations"][0]["quality_flags"] == ["electron_contamination"]
        assert len(after["advisories"]) == 1
        assert replay(client, START + timedelta(hours=24, minutes=31), "scored")["outcomes"] == []
        assert replay(client, verified)["outcomes"] == []
        visible = replay(client, verified, "scored")["outcomes"]
        assert [(row["outcome_revision"], row["label"]["y"]) for row in visible] == [("001", 1)]
        revised = replay(client, correction, "scored")["outcomes"]
        assert [(row["outcome_revision"], row["label"]["y"]) for row in revised] == [("1", 0)]
        assert replay(client, START + timedelta(days=4), "scored")["forecasts"] == []
        assert client.get("/api/v1/replays/missing", params={"as_of": iso_utc(START)}).status_code == 404


def test_pending_unknown_and_published_verification_survive_a_restart(config):
    body = FIXTURE["verification_response"]["verification"]
    with closing(Ledger(config.ledger_path)) as ledger:
        ledger.register_run(body["run_id"], body["target_id"], "hindcast", split_id=body["split_id"])
    path = f"/api/v1/verification/{body['run_id']}"
    with TestClient(create_app(config)) as first:
        pending = first.get(path).json()["verification"]
        assert pending["claim_state"] == "pending" and pending["split_id"] == body["split_id"]
        assert all(pending[key] is None for key in ("eligible_count", "issued_count", "verified_count", "positive_count"))
        assert first.get("/api/v1/verification/unknown").status_code == 404

    with closing(Ledger(config.ledger_path)) as ledger:
        ledger.publish_verification(body)
    with TestClient(create_app(config)) as restarted:
        assert restarted.get(path).json() == {"schema_version": "0", "verification": body}


def test_latest_and_keyset_history_read_durable_issues(config):
    later = FIXTURE["replay_scored_after_maturity"]["forecasts"][1]
    hindcast = dict(later, mode="hindcast", run_id="hindcast", forecast_id="hindcast-newest",
                    issued_at_utc="2020-01-01T14:00:00Z", horizon_end_utc="2020-01-02T14:00:00Z")
    with closing(Ledger(config.ledger_path)) as ledger:
        ledger.issue(ISSUE)
        ledger.issue(later)
        ledger.issue(hindcast)
        retry = ledger.issue(dict(ISSUE, nominal_issue_at_utc="2020-01-01T14:00:00+02:00", probability=0.95))
        assert retry == ISSUE

    with TestClient(create_app(config)) as client:
        assert client.get("/api/v1/forecasts/latest").json()["forecast"] == later
        first = client.get("/api/v1/forecasts", params={"limit": 1, "run_id": RUN}).json()
        assert first["items"] == [later] and first["next_cursor"]
        with closing(Ledger(config.ledger_path)) as ledger:
            ledger.issue(dict(later, forecast_id="newest", nominal_issue_at_utc="2020-01-01T15:00:00Z",
                              issued_at_utc="2020-01-01T15:00:00Z", horizon_end_utc="2020-01-02T15:00:00Z"))
        following = client.get("/api/v1/forecasts", params={
            "limit": 1, "run_id": RUN, "cursor": first["next_cursor"],
        }).json()
        assert following == {"schema_version": "0", "items": [ISSUE], "next_cursor": None}
        assert client.get("/api/v1/forecasts", params={"cursor": first["next_cursor"]}).status_code == 422


def test_research_advisories_persist_confirm_resolve_and_deduplicate(config):
    run_id = "live-goes18-experimental-v1"
    cases = [(.31, "available"), (.38, "degraded"), (.41, "available"),
             (None, "unavailable"), (.39, "available"), (.45, "available")]
    with closing(Ledger(config.ledger_path)) as ledger:
        for index, (p, availability) in enumerate(cases):
            stamp = START + timedelta(hours=index)
            ledger.issue({
                **ISSUE, "run_id": run_id, "forecast_id": f"advisory-{index}", "issue_id": f"{run_id}:{index}",
                "nominal_issue_at_utc": iso_utc(stamp), "issued_at_utc": iso_utc(stamp),
                "horizon_end_utc": iso_utc(stamp + timedelta(hours=24)), "input_cutoff_utc": iso_utc(stamp),
                "probability": p, "availability": availability, "bundle_id": "fixture-bundle" if p is not None else None,
                "calibration_state": "validated" if p is not None else None,
                "reason": "stale_observations" if p is None else None,
                "quality": None,
            })
    path = f"/api/v1/live-history/{run_id}"
    with TestClient(create_app(config)) as client:
        data = client.get(path).json()
        events = data["research_advisories"]
        assert client.get(path).json()["research_advisories"] == events
        assert data["risk_by_forecast"]["advisory-1"]["change_pp"] == 7
        assert data["risk_by_forecast"]["advisory-3"]["level"] == "unavailable"
        assert [row["forecast_id"] for row in events if row["kind"] == "rising_probability"] == ["advisory-1"]
        assert any(row["kind"] == "stale_observations" and row["probability"] is None for row in events)
        sustained = next(row for row in events if row["kind"] == "sustained_risk")
        assert sustained["forecast_id"] == "advisory-2" and sustained["status"] == "resolved"
        assert sustained["resolved_at_utc"] == iso_utc(START + timedelta(hours=3))
    with TestClient(create_app(config)) as restarted:
        assert restarted.get(path).json()["research_advisories"] == events
    with closing(Ledger(config.ledger_path)) as ledger:
        assert ledger.connection.execute("SELECT COUNT(*) FROM research_advisories").fetchone()[0] == len(events)


def test_live_observations_select_latest_visible_revision_and_page_without_duplication(config):
    initial = fixture_observation()
    contaminated = initial.model_copy(update={
        "available_at_utc": START, "flux_w_m2": 9e-4, "quality_flags": ("electron_contamination",), "raw_ref": "revision",
    })
    available = "2020-01-01T11:59:58Z"
    other = fixture_observation(band="xrs_a", available_at_utc=available)
    with closing(Ledger(config.ledger_path)) as ledger:
        ledger.ingest_observations("live", (initial, other))
        ledger.ingest_observations("live", (contaminated, contaminated, initial))
        ledger.put_observations("live", (initial.model_copy(update={
            "revision": 9, "available_at_utc": datetime.now(UTC) + timedelta(days=1),
        }),))
        ledger.put_observations("archive", (fixture_observation(product_id="archive-only"),))

    with TestClient(create_app(config)) as client:
        params = {"start": "2020-01-01T11:58:00Z", "end": "2020-01-01T12:00:00Z", "limit": 1}
        first = client.get("/api/v1/observations", params=params).json()
        assert [row["band"] for row in first["items"]] == ["xrs_a"]
        second = client.get("/api/v1/observations", params={**params, "cursor": first["next_cursor"]}).json()
        assert [(row["band"], row["revision"]) for row in second["items"]] == [("xrs_b", 1)]
        assert second["items"][0]["quality_flags"] == ["electron_contamination"]
        assert second["next_cursor"] is None


def test_same_origin_dashboard_and_optional_exact_cors(config, tmp_path):
    root = tmp_path / "dist"
    root.mkdir()
    (root / "index.html").write_text('<script src="/assets/dashboard.js"></script>')
    (root / "assets").mkdir()
    (root / "assets/dashboard.js").write_text("fetch('/api/v1/forecasts/latest')")
    integrated = config.model_copy(update={"web_root": root, "allowed_origins": ("http://localhost:5173",)})
    with TestClient(create_app(integrated)) as client:
        assert client.get("/live").text == '<script src="/assets/dashboard.js"></script>'
        assert client.get("/assets/dashboard.js").text == "fetch('/api/v1/forecasts/latest')"
        api_path = "/api/v1/forecasts/latest"
        assert client.get(api_path).json()["empty_reason"] == "no_forecast"
        assert client.get("/api/v1/unknown").status_code == 404
        allowed = client.get(api_path, headers={"Origin": "http://localhost:5173"})
        assert allowed.headers["access-control-allow-origin"] == "http://localhost:5173"
        assert "access-control-allow-origin" not in client.get(api_path, headers={"Origin": "http://localhost:9000"}).headers


def test_storage_failure_is_reported_as_service_unavailable(config):
    config.ledger_path.write_bytes(b"broken ledger")
    with TestClient(create_app(config)) as client:
        assert client.get("/health").status_code == 200
        response = client.get("/api/v1/forecasts/latest")
        assert response.status_code == 503 and response.json() == {"detail": "ledger unavailable"}


def test_issuance_rolls_back_if_its_advisory_fails(config):
    advisory = dict(FIXTURE["replay_as_issued"]["advisories"][0],
                    triggered_at_utc=iso_utc(START - timedelta(seconds=1)))
    with closing(Ledger(config.ledger_path)) as ledger:
        with pytest.raises(ValueError, match="24 hours"):
            ledger.issue(dict(ISSUE, horizon_end_utc="2020-01-01T14:00:00Z"))
        with pytest.raises(ValueError, match="follow its issue"):
            ledger.issue(ISSUE, advisory=advisory)
        assert ledger.forecast_history() == []
        ledger.issue(ISSUE)
        with pytest.raises(sqlite3.IntegrityError):
            ledger.issue(dict(ISSUE, nominal_issue_at_utc="2020-01-01T14:00:00Z"))


def test_initial_pr_ledger_migrates_without_discarding_issued_records(config):
    base_key = "2020-01-01T13:00:00+01:00"
    record = dict(ISSUE, nominal_issue_at_utc=base_key)
    outcome = FIXTURE["replay_scored_after_maturity"]["outcomes"][0]
    with closing(sqlite3.connect(config.ledger_path)) as connection:
        connection.executescript("""
            CREATE TABLE forecasts (
                forecast_id TEXT PRIMARY KEY, mode TEXT NOT NULL, run_id TEXT NOT NULL,
                nominal_issue_at_utc TEXT NOT NULL, target_id TEXT NOT NULL, payload TEXT NOT NULL,
                created_at_utc TEXT NOT NULL, UNIQUE (mode, run_id, nominal_issue_at_utc, target_id)
            );
            CREATE TABLE outcome_revisions (
                forecast_id TEXT NOT NULL REFERENCES forecasts(forecast_id), outcome_revision INTEGER NOT NULL,
                payload TEXT NOT NULL, verified_at_utc TEXT NOT NULL, PRIMARY KEY (forecast_id, outcome_revision)
            );
        """)
        connection.execute("INSERT INTO forecasts VALUES (?, ?, ?, ?, ?, ?, ?)", (
            record["forecast_id"], "live", RUN, base_key, TARGET, json.dumps(record), record["issued_at_utc"],
        ))
        connection.execute("INSERT INTO outcome_revisions VALUES (?, ?, ?, ?)", (
            record["forecast_id"], 1, json.dumps(outcome["label"]), outcome["verified_at_utc"],
        ))
        connection.commit()
    with closing(Ledger(config.ledger_path)) as upgraded:
        assert upgraded.issue(dict(ISSUE, probability=.8)) == record
    with TestClient(create_app(config)) as client:
        assert client.get("/api/v1/forecasts/latest").json()["forecast"] == record
        outcomes = replay(client, parse_utc(outcome["verified_at_utc"]), "scored")["outcomes"]
        assert outcomes[0]["outcome_revision"] == "1"
