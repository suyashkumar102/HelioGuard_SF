"""Read-only Phase 4 access to the approved Phase 3 development snapshot."""

from datetime import timedelta
from hashlib import sha256
import json
from pathlib import Path

from helioguard.data.edition_study import OUTPUT
from helioguard.models.bundle import load_bundle
from helioguard.models.experiment import HISTORY, supported
from helioguard.models.research_bundle import check_parity
from .splits import TimeBlock, build_manifest, utc
from .study import Study, check_support, load_study

CONFIG = Path("configs/science/p4-forward-v1.json")
PIN = "e924e9bd67fb2fbe9e88caa216ffcf28f684fd683a113a01e3954fa618e15a3e"
START = utc("2022-09-15T00:00:00Z")
REGRESSION = utc("2025-08-01T00:00:00Z")
STOP = utc("2026-01-01T00:00:00Z")
HOUR = timedelta(hours=1)


def digest(path):
    with path.open("rb") as stream:
        h = sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def protocol():
    raw = CONFIG.read_bytes()
    if sha256(raw).hexdigest() != PIN:
        raise ValueError("Unreviewed protocol or source allowlist")
    return json.loads(raw)


def check_files(pins):
    for name, expected in pins.items():
        path = Path(name)
        if (path.is_absolute() or ".." in path.parts
                or path.resolve() != Path.cwd().resolve() / path or digest(path) != expected):
            raise ValueError(f"Unapproved input or changed digest: {name}")


def allowed(time, *, regression=False):
    stamp = utc(time)
    if not START <= stamp < (STOP if regression else REGRESSION):
        raise ValueError("Outside the approved development interval")
    return stamp


def issue_key(record):
    stamp = allowed(record["issue"]["issued_at_utc"], regression=True)
    key = record["issue"]["issue_id"]
    if key != stamp.isoformat() or key != record["feature"]["issue_id"] or key != record["label"]["issue_id"]:
        raise ValueError("Mismatched issue, feature or label")
    return key


def coverage_check(study):
    ids = set()
    verified = 0
    for key, row in study.issues.items():
        if issue_key(row) != key:
            raise ValueError("Unexpected issue join")
        label = row["label"]
        if label["state"] == "verified":
            if bool(label["event_ids"]) != bool(label["y"]):
                raise ValueError("Event support disagrees with binary target")
            verified += 1
            ids.update(label["event_ids"])
    counts = (len(study.issues), verified, len(ids), len(study.split.final_issue_ids))
    if counts != (28896, 27816, 1678, 4344):
        raise ValueError("Unexpected development support or seal")
    return dict(zip(("issues", "verified", "onsets", "sealed_calendar_ids"), counts))


def read_baseline():
    """Authenticate bytes before parsing. No final label file is an allowed input."""
    cfg = protocol()
    pins = cfg["source_sha256"]
    check_files(pins)
    study = load_study()
    counts = coverage_check(study)
    frozen = json.loads((OUTPUT / "frozen-decision.json").read_bytes())
    artifact = json.loads((OUTPUT / "artifact.json").read_bytes())
    path = Path(artifact["manifest"])
    if (pins[path.as_posix()] != artifact["sha256"]
            or pins[(OUTPUT / "audit-predictions.jsonl").as_posix()] != artifact["predictions_sha256"]
            or pins[(OUTPUT / "verification.json").as_posix()] != artifact["verification_sha256"]
            or frozen["split_id"] != study.split.split_id):
        raise ValueError("Mismatched incumbent evidence")
    bundle = load_bundle(path, expected_sha256=artifact["sha256"])
    if (bundle.scope != "hindcast_only" or bundle.feature_names != HISTORY
            or tuple(frozen["feature_names"]) != HISTORY):
        raise ValueError("Incumbent schema or scope mismatch")
    predictions = {}
    with (OUTPUT / "audit-predictions.jsonl").open("rb") as stream:
        for line in stream:
            rec = json.loads(line)
            key = rec["issue_id"]
            if key in predictions or allowed(key, regression=True) < REGRESSION:
                raise ValueError("Duplicate or out-of-range audit prediction")
            predictions[key] = rec["probabilities"]
    issued = supported([study.issues[i.issue_id] for i in study.split.eligible["audit"]])
    if list(predictions) != [issue_key(row) for row in issued]:
        raise ValueError("Audit issuance coverage changed")
    parity = check_parity(study, bundle, {k: p["selected"] for k, p in predictions.items()})
    audit = study.support("audit")
    if (audit["scored"], audit["positive"], audit["distinct_onsets"]) != (3383, 1467, 151):
        raise ValueError("Audit join changed")
    return study, predictions, frozen, dict(counts, parity=parity, audit=audit, scope=bundle.scope,
                                            manifest_sha256=artifact["sha256"])


def forward_fold(source, boundaries):
    cfg = protocol()
    if boundaries not in cfg["folds"]:
        raise ValueError("Unregistered fold")
    times = [utc(day + "T00:00:00Z") for day in boundaries]
    if times[0] != START or times[-1] > REGRESSION:
        raise ValueError("Regression and final hours excluded")
    blocks = dict(zip(cfg["roles"], (TimeBlock(a, b) for a, b in zip(times, times[1:])), strict=True))
    blocks["final_test"] = source.split.blocks["final_test"]
    rows = {key: row for key, row in source.issues.items() if utc(key) < times[-1]}
    split = build_manifest([r["issue"] for r in rows.values()], {k: r["label"] for k, r in rows.items()},
                           blocks, source.dataset["inputs"], embargo_hours=cfg["embargo_after_horizon_hours"])
    # Only scored or eligible issues are used below. Never pass the regression catalog to fitting.
    fold = Study(split, source.protocol, source.dataset, rows, {})
    for role in cfg["roles"]:
        for issue in split.roles[role]:
            allowed(issue.issued_at)
            if (issue.horizon_end + 73 * HOUR >= blocks[role].end
                    or issue.mature_at is None or issue.mature_at >= blocks[role].end):
                raise ValueError("Invalid time boundary")
    return fold


def support_gate(fold):
    minimum = protocol()["support"]
    check_support(fold)
    for role in ("selection", "decision"):
        s = fold.support(role)
        if min(s["positive"], s["scored"] - s["positive"]) < minimum["selection_and_decision_min_each_class"]:
            raise ValueError(f"Insufficient class support for {role}")
    if not fold.rows("audit"):
        raise ValueError("Empty evaluation block")


def write_json(path, record):
    with path.open("x", encoding="utf8", newline="\n") as f:
        json.dump(record, f, sort_keys=True, separators=(",", ":"), allow_nan=False)
        f.write("\n")


def preflight():
    source, _, _, baseline = read_baseline()
    print(json.dumps(baseline))
    for boundaries in protocol()["folds"]:
        fold = forward_fold(source, boundaries)
        support_gate(fold)
        print(boundaries[-2], [(role, fold.support(role)["scored"], fold.support(role)["distinct_onset_days"])
                              for role in protocol()["roles"]])


if __name__ == "__main__":
    preflight()
