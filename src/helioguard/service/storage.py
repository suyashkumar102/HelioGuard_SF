"""Persistent, immutable issuance and point-in-time reads over SQLite."""

from collections.abc import Callable, Iterable
from contextlib import contextmanager
from datetime import UTC, datetime
import json
from pathlib import Path
import sqlite3
from typing import Any
from uuid import uuid4

from helioguard.data.labels import HORIZON, OutcomeLabel
from helioguard.data.records import IssueContext
from helioguard.data.xrs import Observation

from .read import clock_key, iso_utc, parse_utc


SCHEMA = """
CREATE TABLE IF NOT EXISTS forecasts (
    forecast_id TEXT PRIMARY KEY,
    mode TEXT NOT NULL,
    run_id TEXT NOT NULL,
    nominal_issue_at_utc TEXT NOT NULL,
    target_id TEXT NOT NULL,
    payload TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    issued_at_utc TEXT,
    UNIQUE (mode, run_id, nominal_issue_at_utc, target_id)
);
CREATE TABLE IF NOT EXISTS outcome_revisions (
    forecast_id TEXT NOT NULL REFERENCES forecasts(forecast_id),
    outcome_revision TEXT NOT NULL,
    payload TEXT NOT NULL,
    verified_at_utc TEXT NOT NULL,
    PRIMARY KEY (forecast_id, outcome_revision)
);
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    target_id TEXT NOT NULL,
    replay_kind TEXT NOT NULL,
    split_id TEXT NOT NULL,
    observation_stream TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS verification (
    run_id TEXT PRIMARY KEY REFERENCES runs(run_id),
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS observations (
    stream TEXT NOT NULL,
    sample TEXT NOT NULL,
    product TEXT NOT NULL,
    satellite TEXT NOT NULL,
    band TEXT NOT NULL,
    bucket_end TEXT NOT NULL,
    available TEXT NOT NULL,
    revision INTEGER NOT NULL,
    payload TEXT NOT NULL,
    PRIMARY KEY (stream, sample, product, satellite, band, available, revision)
);
CREATE TABLE IF NOT EXISTS advisories (
    advisory_id TEXT PRIMARY KEY,
    forecast_id TEXT NOT NULL REFERENCES forecasts(forecast_id),
    run_id TEXT NOT NULL,
    episode_id TEXT NOT NULL,
    policy_id TEXT NOT NULL,
    risk_level TEXT NOT NULL,
    triggered_at_utc TEXT NOT NULL,
    payload TEXT NOT NULL,
    UNIQUE (run_id, policy_id, episode_id, risk_level)
);
CREATE INDEX IF NOT EXISTS forecasts_by_mode_clock ON forecasts(mode, issued_at_utc DESC, forecast_id DESC);
CREATE INDEX IF NOT EXISTS forecasts_by_run_clock ON forecasts(run_id, issued_at_utc DESC, forecast_id DESC);
CREATE INDEX IF NOT EXISTS forecasts_by_clock ON forecasts(issued_at_utc DESC, forecast_id DESC);
CREATE INDEX IF NOT EXISTS advisories_by_forecast ON advisories(forecast_id, triggered_at_utc);
"""


def encode(payload: dict) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _payloads(rows: Iterable[sqlite3.Row]) -> list[dict]:
    return [json.loads(row["payload"]) for row in rows]


class Ledger:
    def __init__(self, path: str | Path = ":memory:", *, read_only: bool = False) -> None:
        if read_only:
            self.connection = sqlite3.connect(
                Path(path).resolve().as_uri() + "?mode=ro&immutable=1",
                uri=True, isolation_level=None, check_same_thread=False,
            )
            self.connection.row_factory = sqlite3.Row
            return
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(path, timeout=5, isolation_level=None, check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        try:
            self.connection.execute("PRAGMA foreign_keys = ON")
            if self.connection.execute("PRAGMA user_version").fetchone()[0] == 0:
                self.connection.execute("PRAGMA journal_mode=WAL")
                with self.transaction(write=True):
                    if self.connection.execute("PRAGMA user_version").fetchone()[0] == 0:
                        self._initialize()
        except BaseException:
            self.close()
            raise

    def _initialize(self) -> None:
        # Upgrade ledgers created by the initial SQLite PR without changing their payloads.
        columns = {row["name"] for row in self.connection.execute("PRAGMA table_info(forecasts)")}
        if columns and "issued_at_utc" not in columns:
            self.connection.execute("ALTER TABLE forecasts ADD COLUMN issued_at_utc TEXT")
            forecasts = self.connection.execute("SELECT forecast_id, payload FROM forecasts").fetchall()
            for row in forecasts:
                timestamp = json.loads(row["payload"]).get("issued_at_utc")
                if timestamp is not None:
                    self.connection.execute("UPDATE forecasts SET issued_at_utc=? WHERE forecast_id=?",
                                            (clock_key(timestamp), row["forecast_id"]))
        revision_columns = {row["name"]: row["type"]
                            for row in self.connection.execute("PRAGMA table_info(outcome_revisions)")}
        legacy_outcomes = revision_columns.get("outcome_revision") == "INTEGER"
        if legacy_outcomes:
            self.connection.execute("ALTER TABLE outcome_revisions RENAME TO legacy_outcome_revisions")
        for statement in SCHEMA.split(";"):
            if statement.strip():
                self.connection.execute(statement)
        if legacy_outcomes:
            for row in self.connection.execute("SELECT * FROM legacy_outcome_revisions"):
                self.connection.execute(
                    "INSERT INTO outcome_revisions VALUES (?, ?, ?, ?)",
                    (row["forecast_id"], str(row["outcome_revision"]), row["payload"], clock_key(row["verified_at_utc"])),
                )
            self.connection.execute("DROP TABLE legacy_outcome_revisions")
        self.connection.execute("PRAGMA user_version=1")

    @contextmanager
    def transaction(self, *, write: bool = False):
        if self.connection.in_transaction:
            # A batch publication rolls back as a unit, including normal single-issue operations.
            self.connection.execute("SAVEPOINT nested_write")
            try:
                yield
            except BaseException:
                self.connection.execute("ROLLBACK TO nested_write")
                raise
            finally:
                self.connection.execute("RELEASE nested_write")
            return
        self.connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        try:
            yield
            self.connection.commit()
        except BaseException:
            self.connection.rollback()
            raise

    def close(self) -> None:
        self.connection.close()

    def register_run(self, run_id: str, target_id: str, replay_kind: str, *, split_id: str = "pending",
                     observation_stream: str | None = None) -> None:
        if replay_kind not in {"archive", "hindcast", "illustration"}:
            raise ValueError("Invalid replay kind")
        values = (run_id, target_id, replay_kind, split_id, observation_stream or run_id)
        self.connection.execute("INSERT INTO runs VALUES (?, ?, ?, ?, ?) ON CONFLICT(run_id) DO NOTHING", values)
        run = self.connection.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
        if tuple(run) != values:
            raise ValueError("Run metadata already exists with different provenance")

    def run(self, run_id: str) -> dict | None:
        row = self.connection.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
        if row is not None:
            return dict(row)
        # Original ledgers may already contain a run without explicit registration.
        forecast = self.connection.execute(
            "SELECT target_id, mode FROM forecasts WHERE run_id=? ORDER BY issued_at_utc DESC LIMIT 1", (run_id,),
        ).fetchone()
        if forecast is None:
            return None
        return {
            "run_id": run_id, "target_id": forecast["target_id"], "split_id": "pending",
            "replay_kind": {"hindcast": "hindcast", "illustration": "illustration"}.get(forecast["mode"], "archive"),
            "observation_stream": "live" if forecast["mode"] == "live" else run_id,
        }

    def issue_for_slot(self, mode: str, run_id: str, nominal: str, target_id: str) -> dict | None:
        stamp = parse_utc(nominal)
        row = self.connection.execute(
            "SELECT payload FROM forecasts WHERE mode=? AND run_id=? AND nominal_issue_at_utc=? AND target_id=?",
            (mode, run_id, iso_utc(stamp), target_id),
        ).fetchone()
        if row is not None:
            return json.loads(row["payload"])
        # Offset-bearing nominal keys written by the initial ledger remain idempotent.
        legacy = self.connection.execute(
            """SELECT nominal_issue_at_utc, payload FROM forecasts
               WHERE mode=? AND run_id=? AND target_id=? AND julianday(nominal_issue_at_utc)=julianday(?)""",
            (mode, run_id, target_id, nominal),
        )
        return next((json.loads(item["payload"]) for item in legacy
                     if parse_utc(item["nominal_issue_at_utc"]) == stamp), None)

    def issue(self, record: dict[str, Any], *, advisory: dict | None = None,
              advisory_factory: Callable[[dict], dict | None] | None = None) -> dict[str, Any]:
        stored = dict(record, forecast_id=record.get("forecast_id") or f"fcst_{uuid4().hex}")
        for field in ("nominal_issue_at_utc", "issued_at_utc", "input_cutoff_utc", "horizon_end_utc"):
            if field in stored:
                stored[field] = iso_utc(parse_utc(stored[field]))
        key = (stored["mode"], stored["run_id"], stored["nominal_issue_at_utc"], stored["target_id"])
        issued = clock_key(stored["issued_at_utc"]) if "issued_at_utc" in stored else None
        if issued is not None:
            issue = IssueContext.model_validate(stored)
            if parse_utc(stored["horizon_end_utc"]) != issue.issued_at_utc + HORIZON:
                raise ValueError("Forecast horizon must be 24 hours from actual issuance")
            if stored["mode"] not in {"live", "hindcast", "illustration"}:
                raise ValueError("Invalid forecast mode")
        with self.transaction(write=True):
            existing = self.issue_for_slot(*key)
            if existing is not None:
                return existing
            self.connection.execute(
                """INSERT INTO forecasts
                   (forecast_id, mode, run_id, nominal_issue_at_utc, target_id, payload, created_at_utc, issued_at_utc)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (stored["forecast_id"], *key, encode(stored), clock_key(datetime.now(UTC)), issued),
            )
            if advisory_factory is not None:
                advisory = advisory_factory(stored)
            if advisory is not None:
                self._add_advisory(stored, advisory)
        return stored

    def _add_advisory(self, forecast: dict, advisory: dict) -> None:
        triggered = clock_key(advisory["triggered_at_utc"])
        if triggered < clock_key(forecast["issued_at_utc"]) or advisory["policy_id"] != forecast["policy_id"]:
            raise ValueError("Advisory must follow its issue and use the same policy")
        advisory = dict(advisory, forecast_id=forecast["forecast_id"])
        self.connection.execute(
            """INSERT INTO advisories VALUES (?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(run_id, policy_id, episode_id, risk_level) DO NOTHING""",
            (advisory["advisory_id"], forecast["forecast_id"], forecast["run_id"], advisory["episode_id"],
             advisory["policy_id"], forecast["risk_level"], triggered, encode(advisory)),
        )

    def forecast_history(self, *, run_id: str | None = None, mode: str | None = None, start: datetime | None = None,
                         cutoff: datetime | None = None, before: tuple[str, str] | None = None,
                         limit: int = 200) -> list[dict]:
        conditions = ["issued_at_utc IS NOT NULL"]
        args: list[Any] = []
        for clause, value in (
            ("run_id=?", run_id), ("mode=?", mode),
            ("issued_at_utc>=?", clock_key(start) if start is not None else None),
            ("issued_at_utc<=?", clock_key(cutoff) if cutoff is not None else None),
        ):
            if value is not None:
                conditions.append(clause)
                args.append(value)
        if before is not None:
            conditions.append("(issued_at_utc, forecast_id) < (?, ?)")
            args.extend(before)
        return _payloads(self.connection.execute(
            f"SELECT payload FROM forecasts WHERE {' AND '.join(conditions)}"
            " ORDER BY issued_at_utc DESC, forecast_id DESC LIMIT ?", (*args, limit),
        ))

    def _insert_observation(self, stream: str, row: Observation) -> None:
        key = (stream, clock_key(row.sample_at_utc), row.product_id, row.satellite_id, row.band)
        version = (clock_key(row.available_at_utc), row.revision)
        payload = row.model_dump_json()
        existing = self.connection.execute(
            """SELECT payload FROM observations
               WHERE (stream, sample, product, satellite, band, available, revision)=(?, ?, ?, ?, ?, ?, ?)""",
            key + version,
        ).fetchone()
        if existing is not None:
            if Observation.model_validate_json(existing["payload"]) != row:
                raise ValueError("Conflicting measurements for one observation revision")
            return
        self.connection.execute("INSERT INTO observations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                (*key, clock_key(row.bucket_end_utc), *version, payload))

    def put_observations(self, stream: str, observations: Iterable[Observation]) -> None:
        with self.transaction(write=True):
            for observation in observations:
                self._insert_observation(stream, observation)

    def ingest_observations(self, stream: str, observations: Iterable[Observation]) -> None:
        """Append measured changes from chronological live polls and preserve first receipt."""
        with self.transaction(write=True):
            for row in observations:
                current = self.connection.execute(
                    """SELECT payload FROM observations WHERE (stream, sample, product, satellite, band)=(?, ?, ?, ?, ?)
                       ORDER BY revision DESC, available DESC LIMIT 1""",
                    (stream, clock_key(row.sample_at_utc), row.product_id, row.satellite_id, row.band),
                ).fetchone()
                if current is not None:
                    previous = Observation.model_validate_json(current["payload"])
                    if row.available_at_utc < previous.available_at_utc:
                        continue
                    same = all(getattr(row, field) == getattr(previous, field) for field in (
                        "flux_w_m2", "quality_flags", "native_quality_code", "bucket_end_utc", "availability_basis",
                    ))
                    if same:
                        continue
                    if row.available_at_utc == previous.available_at_utc:
                        raise ValueError("Conflicting live measurements within one receipt")
                    row = row.model_copy(update={"revision": previous.revision + 1})
                self._insert_observation(stream, row)

    def observations_between(self, start: datetime, end: datetime, *, cutoff: datetime, stream: str = "live",
                             after: tuple[str, str, str, str] = ("", "", "", ""), limit: int = 1500) -> list[dict]:
        return _payloads(self.connection.execute(
            """WITH ranked AS (
                   SELECT *, row_number() OVER (
                       PARTITION BY sample, product, satellite, band ORDER BY revision DESC, available DESC
                   ) AS rank
                   FROM observations WHERE stream=? AND sample>=? AND sample<? AND bucket_end<=? AND available<=?
                       AND (sample, product, satellite, band) > (?, ?, ?, ?)
               )
               SELECT payload FROM ranked WHERE rank=1 ORDER BY sample, product, satellite, band LIMIT ?""",
            (stream, clock_key(start), clock_key(end), clock_key(cutoff), clock_key(cutoff), *after, limit),
        ))

    def add_outcome_revision(self, forecast_id: str, revision: str | int, payload: dict[str, Any],
                             *, verified_at: datetime | None = None) -> None:
        verified_at = verified_at or datetime.now(UTC)
        if verified_at.utcoffset() is None:
            raise ValueError("Verification timestamp must include a UTC offset")
        forecast = self.connection.execute("SELECT payload FROM forecasts WHERE forecast_id=?", (forecast_id,)).fetchone()
        if forecast is None:
            raise ValueError("Outcome has no issued forecast")
        record = json.loads(forecast["payload"])
        if "issue_id" in record:
            label = OutcomeLabel.model_validate(payload)
            if (label.issue_id, label.target_id, label.horizon_end_utc) != (
                record["issue_id"], record["target_id"], parse_utc(record["horizon_end_utc"]),
            ):
                raise ValueError("Outcome does not match its issued forecast")
            if label.mature_at_utc is not None and verified_at < label.mature_at_utc:
                raise ValueError("Outcome verification cannot precede label maturity")
            payload = label.model_dump(mode="json")
        self.connection.execute("INSERT INTO outcome_revisions VALUES (?, ?, ?, ?)",
                                (forecast_id, str(revision), encode(payload), clock_key(verified_at)))

    def outcomes_at(self, forecasts: list[dict], cutoff: datetime) -> list[dict]:
        if not forecasts:
            return []
        known = {row["forecast_id"]: row for row in forecasts}
        rows = self.connection.execute(
            f"""WITH ranked AS (
                    SELECT *, row_number() OVER (
                        PARTITION BY forecast_id ORDER BY verified_at_utc DESC, rowid DESC
                    ) AS rank FROM outcome_revisions WHERE verified_at_utc<=?
                        AND forecast_id IN ({','.join('?' for _ in known)})
                )
                SELECT * FROM ranked WHERE rank=1 ORDER BY verified_at_utc, forecast_id""",
            (clock_key(cutoff), *known),
        )
        outcomes = []
        for row in rows:
            record = known[row["forecast_id"]]
            payload = json.loads(row["payload"])
            if "horizon_end_utc" not in record or "mature_at_utc" not in payload:
                continue
            label = OutcomeLabel.model_validate(payload)
            true_horizon = parse_utc(record["issued_at_utc"]) + HORIZON
            if (label.issue_id, label.target_id, label.horizon_end_utc) != (
                record["issue_id"], record["target_id"], parse_utc(record["horizon_end_utc"]),
            ) or label.horizon_end_utc != true_horizon:
                continue
            if label.state == "pending" or label.mature_at_utc is None or label.mature_at_utc > cutoff:
                continue
            outcomes.append({
                "forecast_id": row["forecast_id"], "outcome_revision": row["outcome_revision"],
                "verified_at_utc": iso_utc(parse_utc(row["verified_at_utc"])), "label": label.model_dump(mode="json"),
            })
        return outcomes

    def advisories_at(self, forecast_ids: list[str], cutoff: datetime) -> list[dict]:
        if not forecast_ids:
            return []
        return _payloads(self.connection.execute(
            f"""SELECT payload FROM advisories WHERE triggered_at_utc<=?
                AND forecast_id IN ({','.join('?' for _ in forecast_ids)})
                ORDER BY triggered_at_utc, advisory_id""",
            (clock_key(cutoff), *forecast_ids),
        ))

    def latest_advisories(self, run_id: str, policy_id: str, cutoff: datetime, episode_id: str) -> tuple[dict | None, dict | None]:
        previous = self.connection.execute(
            """SELECT payload FROM advisories WHERE run_id=? AND policy_id=? AND triggered_at_utc <= ?
                AND json_extract(payload, '$.state')='recorded' ORDER BY triggered_at_utc DESC LIMIT 1""",
            (run_id, policy_id, clock_key(cutoff)),
        ).fetchone()
        episode = self.connection.execute(
            """SELECT payload, risk_level FROM advisories WHERE run_id=? AND policy_id=? AND episode_id=? AND triggered_at_utc <= ?
                ORDER BY CASE risk_level WHEN 'critical' THEN 2 ELSE 1 END DESC LIMIT 1""",
            (run_id, policy_id, episode_id, clock_key(cutoff)),
        ).fetchone()
        return (json.loads(previous["payload"]) if previous else None,
                dict(json.loads(episode["payload"]), risk_level=episode["risk_level"]) if episode else None)

    def publish_verification(self, view: dict) -> None:
        run = self.run(view["run_id"])
        if run is None or (view["target_id"], view["split_id"]) != (run["target_id"], run["split_id"]):
            raise ValueError("Verification must match a registered run and split")
        self.connection.execute("INSERT INTO verification VALUES (?, ?)", (view["run_id"], encode(view)))

    def verification(self, run_id: str) -> dict | None:
        row = self.connection.execute("SELECT payload FROM verification WHERE run_id=?", (run_id,)).fetchone()
        return json.loads(row["payload"]) if row else None
