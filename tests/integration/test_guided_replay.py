"""Exercise the shipped checkpoint with an empty local ledger and no network."""

from contextlib import closing
from datetime import timedelta
import sqlite3

from fastapi.testclient import TestClient
import pytest

from helioguard.api import create_app
from helioguard.config import Settings
from helioguard.service.cases import RUN, _unpack, research_ledger
from helioguard.service.read import parse_utc


@pytest.fixture
def app(tmp_path):
    return create_app(Settings(ledger_path=tmp_path / "empty.sqlite3", web_root=None, _env_file=None))


@pytest.mark.parametrize(("slug", "probability", "persistence", "onset", "flare"), [
    ("aug-07", 0.7917750484755661, 0.6980833000806389, "2025-08-07T10:40:00Z", "M3.9"),
    ("aug-02", 0.29009555269239656, 0.3350182299605934, "2025-08-03T13:50:00Z", "M2.9"),
])
def test_pinned_forecast_no_early_reveal(app, slug, probability, persistence, onset, flare):
    path = f"/api/v1/cases/{slug}"
    with TestClient(app) as client:
        response = client.get(path)
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        case = response.json()
        record = case["forecast"]
        assert record["probability"] == pytest.approx(probability)
        assert case["persistence_probability"] == pytest.approx(persistence)
        assert record["baseline"]["method"] != "xrs_persistence"
        assert record["run_id"] == RUN and record["mode"] == "hindcast"
        assert len(record["explanation"]["contributions"]) == 2
        assert len(case["observations"]) == 720
        issue = parse_utc(record["issued_at_utc"])
        cutoff = parse_utc(record["input_cutoff_utc"])
        assert cutoff <= issue and parse_utc(record["horizon_end_utc"]) == issue + timedelta(days=1)
        for sample in case["observations"]:
            assert parse_utc(sample["bucket_end_utc"]) <= parse_utc(sample["available_at_utc"]) <= cutoff
            assert sample["satellite_id"] == "GOES-18"
        review = parse_utc(case["review_at_utc"])
        policy = client.get(f"{path}/research-policy")
        assert policy.status_code == 200
        simulation = policy.json()
        assert simulation["forecast_id"] == record["forecast_id"]
        assert simulation["scored_hours"] > 0
        assert set(simulation["lanes"]) == {"fixed", "renew"}
        for lane in simulation["lanes"].values():
            assert all(parse_utc(window["start_utc"]) <= issue for window in lane["episodes"])
        assert onset not in policy.text and flare not in policy.text
        assert case["result"] is None
        assert client.get(path, params={"view": "scored"}).status_code == 422
        assert client.get(path, params={"as_of": (issue - timedelta(seconds=1)).isoformat()}).status_code == 422
        for cursor in (issue, issue + timedelta(days=1), review - timedelta(microseconds=1)):
            hidden = client.get(path, params={"view": "scored", "as_of": cursor.isoformat()})
            assert hidden.json() == case
            assert onset not in hidden.text and flare not in hidden.text and "event_ids" not in hidden.text
        scored = client.get(path, params={"view": "scored", "as_of": review.isoformat()}).json()
        result = scored.pop("result")
        assert dict(scored, result=None) == case
        assert result["event"]["onset_at_utc"] == onset and result["event"]["reported_class"] == flare
        assert result["outcome"]["verified_at_utc"] == case["review_at_utc"]
        assert result["outcome"]["forecast_id"] == record["forecast_id"]
        assert client.get(path, params={"as_of": review.isoformat()}).json() == case
        assert client.get(path).json() == case


def test_research_isolation_and_restart(app):
    for _ in range(2):
        with TestClient(app) as client:
            assert client.get("/api/v1/forecasts/latest").json()["forecast"] is None
            assert not client.get("/api/v1/forecasts").json()["items"]
            assert client.get("/api/v1/cases/unknown").status_code == 404
            assert client.get("/api/v1/verification/unknown").status_code == 404
            study = client.get(f"/api/v1/verification/{RUN}").json()["verification"]
            assert study["methods"]["selected"]["support_count"] == 3383
            assert study["quiet_summary"]["missed_onsets"] == 4
            assert study["methods"]["xrs_persistence"]["brier_score"] == pytest.approx(.21115, abs=.00001)
            response = client.get(f"/api/v1/replays/{RUN}", params={"as_of": "2025-08-07T03:00:00Z"})
            assert response.json()["forecasts"] and not response.json()["outcomes"]
    with closing(research_ledger()) as ledger, pytest.raises(sqlite3.OperationalError, match="readonly"):
        ledger.connection.execute("DELETE FROM cases")


def test_damaged_checkpoint_fails_closed(tmp_path):
    (tmp_path / "manifest.json").write_text('{"run":"wrong"}')
    with pytest.raises(ValueError, match="checksum"):
        _unpack(tmp_path, tmp_path / "unpacked.db")
    assert not (tmp_path / "unpacked.db").exists()
