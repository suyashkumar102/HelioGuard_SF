"""Construct development splits from issue metadata and matured outcomes."""

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from hashlib import sha256
import json

TARGET_ID = "goes_m1_onset_24h"
HORIZON = timedelta(hours=24)
ROLES = ("train", "selection", "calibration", "decision", "final_test")


def utc(value: str | datetime) -> datetime:
    timestamp = datetime.fromisoformat(value) if isinstance(value, str) else value
    if timestamp.utcoffset() != timedelta(0):
        raise ValueError("Expected an explicit UTC timestamp")
    return timestamp


def utc_text(timestamp: datetime) -> str:
    return utc(timestamp).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class TimeBlock:
    start: datetime
    end: datetime

    def __post_init__(self):
        if utc(self.start) >= utc(self.end):
            raise ValueError("A time block must have positive duration")

    def contains(self, timestamp: datetime) -> bool:
        return self.start <= timestamp < self.end


@dataclass(frozen=True)
class DevelopmentIssue:
    issue_id: str
    issued_at: datetime
    input_cutoff: datetime
    horizon_end: datetime
    mature_at: datetime | None
    outcome: int | None


def development_issue(issue: Mapping, label: Mapping | None) -> DevelopmentIssue:
    issued = utc(issue["issued_at_utc"])
    cutoff = utc(issue["input_cutoff_utc"])
    if issue["target_id"] != TARGET_ID or cutoff > issued:
        raise ValueError("Incompatible forecast target or input cutoff")
    end = issued + HORIZON
    if label is None:
        return DevelopmentIssue(issue["issue_id"], issued, cutoff, end, None, None)
    if (
        label["issue_id"] != issue["issue_id"]
        or label["target_id"] != TARGET_ID
        or utc(label["horizon_end_utc"]) != end
    ):
        raise ValueError("Outcome identity or horizon differs from the issue")
    state = label["state"]
    outcome = label["y"]
    if state not in {"verified", "pending", "unverifiable"}:
        raise ValueError("Unrecognized outcome state")
    if state != "verified":
        if outcome is not None:
            raise ValueError("Only verified outcomes may have a binary value")
        return DevelopmentIssue(issue["issue_id"], issued, cutoff, end, None, None)
    if type(outcome) is not int or outcome not in (0, 1) or label["mature_at_utc"] is None:
        raise ValueError("Verified outcomes require a binary label and maturity time")
    matured = utc(label["mature_at_utc"])
    if matured < end:
        raise ValueError("Outcome matured before the horizon closed")
    return DevelopmentIssue(issue["issue_id"], issued, cutoff, end, matured, outcome)


def mature_before(issue: DevelopmentIssue, cutoff: datetime) -> bool:
    return issue.horizon_end < cutoff and issue.mature_at is not None and issue.mature_at < cutoff


@dataclass(frozen=True)
class SplitManifest:
    split_id: str
    provenance: Mapping[str, str]
    blocks: Mapping[str, TimeBlock]
    roles: Mapping[str, tuple[DevelopmentIssue, ...]]
    eligible: Mapping[str, tuple[DevelopmentIssue, ...]]
    excluded: Mapping[str, Mapping[str, int]]
    final_issue_ids: tuple[str, ...]
    embargo_hours: int = 0

    def to_dict(self) -> dict:
        """Export membership and counts without embedding outcome rows."""
        result = {"schema_version": "0", "target_id": TARGET_ID, **self.provenance}
        result["split_id"] = self.split_id
        result["horizon_hours"] = 24
        if self.embargo_hours:
            result["embargo_hours_after_horizon"] = self.embargo_hours
        result["purge_rule"] = "horizon_end_and_label_maturity_strictly_before_role_end"
        result["blocks"] = {
            role: {"start_utc": utc_text(block.start), "end_utc": utc_text(block.end)}
            for role, block in self.blocks.items()
        }
        result["roles"] = {
            name: {
                "issue_ids": [row.issue_id for row in rows],
                "eligible_issue_ids": [row.issue_id for row in self.eligible[name]],
                "eligible_count": len(self.eligible[name]),
                "verified_count": len(rows),
                "prevalence": sum(row.outcome for row in rows) / len(rows) if rows else None,
                "excluded": dict(self.excluded[name]),
            }
            for name, rows in self.roles.items()
        }
        result["roles"]["final_test"] = {"issue_ids": list(self.final_issue_ids), "sealed": True}
        return result


def build_manifest(
    issues: Iterable[Mapping],
    labels: Mapping[str, Mapping],
    blocks: Mapping[str, TimeBlock],
    provenance: Mapping[str, str],
    *, embargo_hours: int = 0,
) -> SplitManifest:
    """Build a split using only development labels. Final membership uses issue metadata."""
    required = ("feature_schema_id", "snapshot_id", "snapshot_sha256", "label_version", "label_sha256")
    if set(provenance) != set(required) or any(not provenance[key] for key in required):
        raise ValueError("Expected feature, snapshot and label provenance")
    roles = (*ROLES[:-1], "audit", "final_test") if "audit" in blocks else ROLES
    if type(embargo_hours) is not int or embargo_hours < 0:
        raise ValueError("Expected a nonnegative whole-hour embargo")
    if set(blocks) != set(roles) or any(
        blocks[left].end > blocks[right].start for left, right in zip(roles, roles[1:])
    ):
        raise ValueError("Expected ordered, disjoint role blocks")
    by_role = {name: [] for name in roles[:-1]}
    eligibility = {name: [] for name in roles[:-1]}
    excluded = {name: Counter() for name in roles[:-1]}
    final_ids = []
    seen = set()
    for issue in sorted(issues, key=lambda row: (utc(row["issued_at_utc"]), row["issue_id"])):
        item = development_issue(issue, None)
        if item.issue_id in seen:
            raise ValueError(f"Duplicate issue: {item.issue_id}")
        seen.add(item.issue_id)
        role = next((name for name in roles if blocks[name].contains(item.issued_at)), None)
        if role is None:
            continue
        if role == "final_test":
            final_ids.append(item.issue_id)
            continue
        label = labels.get(item.issue_id)
        if label is not None and label["label_version"] != provenance["label_version"]:
            raise ValueError("Label version differs from split provenance")
        row = development_issue(issue, label)
        end = blocks[role].end
        if row.horizon_end >= end:
            excluded[role]["horizon_overlap"] += 1
            continue
        if row.horizon_end + timedelta(hours=embargo_hours) >= end:
            excluded[role]["feature_embargo"] += 1
            continue
        if row.outcome is None:
            eligibility[role].append(row)
            excluded[role][(label.get("reason") or label["state"]) if label else "missing_label"] += 1
        elif not mature_before(row, end):
            eligibility[role].append(item)
            excluded[role]["late_maturity"] += 1
        else:
            eligibility[role].append(row)
            by_role[role].append(row)
    manifest = SplitManifest(
        "", dict(provenance), {role: blocks[role] for role in roles},
        {name: tuple(rows) for name, rows in by_role.items()},
        {name: tuple(rows) for name, rows in eligibility.items()}, excluded, tuple(final_ids), embargo_hours,
    )
    payload = json.dumps(manifest.to_dict(), sort_keys=True, separators=(",", ":"))
    return replace(manifest, split_id=sha256(payload.encode()).hexdigest())


def rolling_origin(
    manifest: SplitManifest, validation_blocks: Iterable[TimeBlock],
) -> list[tuple[tuple[DevelopmentIssue, ...], tuple[DevelopmentIssue, ...]]]:
    """Generate ordered selection folds with freshly purged expanding training sets."""
    selection = manifest.blocks["selection"]
    candidates = manifest.roles["train"] + manifest.roles["selection"]
    previous_end = selection.start
    folds = []
    for block in validation_blocks:
        if not previous_end <= block.start < block.end <= selection.end:
            raise ValueError("Validation folds must be ordered and inside selection")
        previous_end = block.end
        train = tuple(row for row in candidates if mature_before(row, block.start))
        valid = tuple(row for row in manifest.roles["selection"]
                      if block.contains(row.issued_at) and mature_before(row, block.end))
        folds.append((train, valid))
    return folds
