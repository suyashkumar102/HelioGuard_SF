"""Collect genuine SWPC observations and issue one audited attempt per UTC hour."""

from argparse import ArgumentParser
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
from time import sleep

from helioguard.config import Settings
from helioguard.data.acquire import fetch_capture
from helioguard.data.events import SWPC_EVENTS_URL, read_edited_events
from helioguard.data.receipts import event_history_from_receipts, persist_once, record_capture, record_poll_failure
from helioguard.data.records import TARGET_ID, IssueContext
from helioguard.data.snapshots import InputSnapshot, seal_snapshot
from helioguard.data.xrs import SWPC_BASE, Observation, fetch_swpc, read_swpc
from helioguard.features import FeatureSpec
from helioguard.models import load_bundle
from helioguard.models.bundle import VerifiedBundle

from .issuance import RiskPolicy, issue_snapshot
from .read import iso_utc
from .storage import Ledger


LIVE_RUN_ID = "live-goes-xrs-v0"
EXPERIMENTAL_RUN_ID = "live-goes18-experimental-v1"


def issue_live_from_ledger(
    ledger: Ledger, *, issue_at: datetime, spec: FeatureSpec, bundle: VerifiedBundle | None,
    capture_root: Path, artifact_error: str = "missing_artifact", policy: RiskPolicy | None = None,
    events=(), run_id: str = LIVE_RUN_ID,
) -> dict:
    nominal = issue_at.replace(minute=0, second=0, microsecond=0)
    existing = ledger.issue_for_slot("live", run_id, iso_utc(nominal), TARGET_ID)
    if existing is not None:
        return existing
    issue = IssueContext(issue_id=f"{run_id}:{iso_utc(nominal)}", nominal_issue_at_utc=nominal,
                         issued_at_utc=issue_at, input_cutoff_utc=issue_at)
    max_window = max(spec.policy.quality_window_minutes, *(max(f.window_minutes or 0, f.background_minutes or 0)
                                                           for f in spec.features))
    context_minutes = max(60, max_window + spec.window_delay_minutes)
    start = issue_at.replace(second=0, microsecond=0) - timedelta(minutes=context_minutes)
    rows = ledger.observations_between(start, issue_at, cutoff=issue_at, limit=context_minutes * 4)
    if run_id == EXPERIMENTAL_RUN_ID:
        rows = [row for row in rows if row["availability_basis"] == "observed" and row["first_seen_at_utc"]]
    snapshot = seal_snapshot(InputSnapshot(
        snapshot_id="", source_manifest_id="swpc-primary-receipts-v0", availability_basis="observed",
        observations=tuple(Observation.model_validate(row) for row in rows), events=tuple(events),
    ))
    persist_once(capture_root / "snapshots" / f"{snapshot.snapshot_id.removeprefix('sha256:')}.json",
                 snapshot.model_dump_json().encode())
    ledger.register_run(run_id, TARGET_ID, "archive", observation_stream="live")
    return issue_snapshot(ledger, issue=issue, run_id=run_id, mode="live", snapshot=snapshot, spec=spec,
                          bundle=bundle, policy=policy, artifact_error=artifact_error)


def poll_once(ledger: Ledger, spec: FeatureSpec, *, capture_root: Path, bundle: VerifiedBundle | None = None,
              policy: RiskPolicy | None = None, artifact_error: str = "missing_artifact",
              warm_start: bool = False, clock: Callable[[], datetime] | None = None,
              run_id: str = LIVE_RUN_ID) -> tuple[dict, list[str]]:
    """Poll both feeds and preserve their receipts independently of hourly issuance."""
    errors = []
    clock = clock or (lambda: datetime.now(UTC))
    started = clock()
    window = "7-day" if warm_start else "6-hour"
    xrs_url = f"{SWPC_BASE}/primary/xrays-{window}.json"
    try:
        capture = fetch_swpc(warm_start=warm_start)
    except (OSError, ValueError) as error:
        errors.append(str(error))
        record_poll_failure(capture_root, url=xrs_url, started_at=started, failed_at=clock(),
                            reason="feed_unavailable")
    else:
        rejection = None
        try:
            rows = read_swpc(capture)
        except ValueError as error:
            rejection = "invalid_payload"
            errors.append(str(error))
        if rejection is None:
            try:
                with ledger.transaction(write=True):
                    ledger.ingest_observations("live", rows)
                    record_capture(capture_root, capture)
            except ValueError as error:
                rejection = "conflicting_observations"
                errors.append(str(error))
        if rejection is not None:
            record_capture(capture_root, capture, state="rejected")
            record_poll_failure(capture_root, url=xrs_url, started_at=started, failed_at=clock(),
                                reason=rejection)

    started = clock()
    try:
        capture = fetch_capture(SWPC_EVENTS_URL)
    except (OSError, ValueError) as error:
        errors.append(f"Preliminary event history unavailable: {error}")
        record_poll_failure(capture_root, url=SWPC_EVENTS_URL, started_at=started, failed_at=clock(),
                            reason="feed_unavailable")
    else:
        try:
            read_edited_events(capture)
        except ValueError as error:
            errors.append(f"Preliminary event history unavailable: {error}")
            record_capture(capture_root, capture, state="rejected")
            record_poll_failure(capture_root, url=SWPC_EVENTS_URL, started_at=started, failed_at=clock(),
                                reason="invalid_payload")
        else:
            record_capture(capture_root, capture)

    current = clock()
    nominal = current.replace(minute=0, second=0, microsecond=0)
    existing = ledger.issue_for_slot("live", run_id, iso_utc(nominal), TARGET_ID)
    if existing is not None:
        return existing, errors
    events = event_history_from_receipts(capture_root, since=current - timedelta(days=7), through=current)
    result = issue_live_from_ledger(ledger, issue_at=current, spec=spec, bundle=bundle,
                                    capture_root=capture_root, artifact_error=artifact_error, policy=policy,
                                    events=events, run_id=run_id)
    return result, errors


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", type=Path)
    parser.add_argument("--features", type=Path, default=Path("configs/data/feature-v0.json"))
    parser.add_argument("--captures", type=Path, default=Path("data/raw/live"))
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--bundle-sha256")
    parser.add_argument("--experimental-compatibility", type=Path, help="Opt into experimental scoring using a paired-source report")
    parser.add_argument("--compatibility-sha256")
    parser.add_argument("--policy", type=Path)
    parser.add_argument("--poll-seconds", type=int, help="Repeat live collection at this interval")
    parser.add_argument("--verify-experimental", action="store_true", help="Check settled daily reports on startup and every UTC day")
    args = parser.parse_args()
    if args.poll_seconds is not None and args.poll_seconds < 30:
        parser.error("--poll-seconds must be at least 30")
    spec = FeatureSpec.model_validate_json(args.features.read_bytes())
    policy = RiskPolicy.model_validate_json(args.policy.read_bytes()) if args.policy else None
    bundle = None
    artifact_error = "missing_artifact"
    run_id = LIVE_RUN_ID
    default_ledger = Settings().ledger_path
    if args.experimental_compatibility is not None:
        if args.ledger is None or args.ledger.resolve() == default_ledger.resolve() or args.policy is not None:
            parser.error("Experimental forecasting requires a separate --ledger and omits advisory policy")
        if not all((args.bundle, args.bundle_sha256, args.compatibility_sha256)):
            parser.error("Experimental forecasting requires the parent bundle and both pinned digests")
        from helioguard.features.temporal import SPEC
        from helioguard.models.live_transfer import load_experimental_bundle

        run_id, spec = EXPERIMENTAL_RUN_ID, SPEC
        try:
            bundle = load_experimental_bundle(args.bundle, parent_sha256=args.bundle_sha256,
                                              evidence_path=args.experimental_compatibility,
                                              evidence_sha256=args.compatibility_sha256)
        except (OSError, ValueError, TypeError, KeyError, ArithmeticError) as error:
            artifact_error = "compatibility_evidence_invalid"
            print(json.dumps({"run_id": run_id, "error": str(error)}), flush=True)
    elif args.bundle is not None:
        if not args.bundle_sha256:
            parser.error("--bundle requires an operator-pinned --bundle-sha256")
        try:
            bundle = load_bundle(args.bundle, expected_sha256=args.bundle_sha256)
        except FileNotFoundError:
            pass
        except (ValueError, TypeError, KeyError, ArithmeticError):
            artifact_error = "schema_mismatch"
    if args.verify_experimental and run_id != EXPERIMENTAL_RUN_ID:
        parser.error("Prospective verification is limited to the experimental ledger")
    warm_start = True
    checked_day = None
    with closing(Ledger(args.ledger or default_ledger)) as ledger:
        while True:
            forecast, errors = poll_once(ledger, spec, capture_root=args.captures, bundle=bundle,
                                         policy=policy, artifact_error=artifact_error, warm_start=warm_start, run_id=run_id)
            print(json.dumps({"forecast_id": forecast["forecast_id"], "run_id": forecast["run_id"],
                              "availability": forecast["availability"], "reason": forecast["reason"],
                              "probability": forecast["probability"], "bundle_id": forecast["bundle_id"],
                              "errors": errors}), flush=True)
            if args.verify_experimental and checked_day != datetime.now(UTC).date():
                from .prospective import verify_pending

                report = verify_pending(ledger, run_id, args.captures / "verification", clock=lambda: datetime.now(UTC))
                checked_day = datetime.now(UTC).date()
                print(json.dumps({"prospective_verification": report}), flush=True)
            if args.poll_seconds is None:
                break
            # A long gap needs a warm retry before six-hour polls can cover it.
            warm_start = warm_start and bool(errors)
            sleep(args.poll_seconds)


if __name__ == "__main__":
    main()
