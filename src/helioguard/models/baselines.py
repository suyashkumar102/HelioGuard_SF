"""Training climatology and point-in-time probabilistic persistence."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from math import isfinite
import re

from helioguard.evaluation.splits import SplitManifest, utc

CLIMATOLOGY = "climatology"
PERSISTENCE = "persistence_24h"


def recent_strong_activity(snapshot: Mapping, cutoff: datetime) -> bool | None:
    cutoff = utc(cutoff)
    start = cutoff - timedelta(hours=24)
    latest = {}
    for event in snapshot["events"]:
        onset, available = utc(event["onset_at_utc"]), utc(event["available_at_utc"])
        if not start < onset <= cutoff or available > cutoff:
            continue
        identity = (event["catalog_id"], event["event_id"])
        version = (available, event["revision"])
        if identity in latest and version == latest[identity][0] and event != latest[identity][1]:
            raise ValueError("Conflicting revisions of the same event")
        if identity not in latest or version > latest[identity][0]:
            latest[identity] = version, event
    unknown = snapshot["event_history_coverage"] != "verified"
    for _, event in latest.values():
        match = re.fullmatch(r"([ABCMX])([0-9]+(?:\.[0-9]+)?)", event["reported_class"] or "")
        if match is None:
            unknown = True
        elif match[1] in "MX" and (match[1] == "X" or float(match[2]) >= 1):
            return True
        elif event["activity_state"] != "settled":
            unknown = True
    return None if unknown else False


@dataclass(frozen=True)
class Baselines:
    split_id: str
    fit_cutoff: datetime
    train_issues: int
    climatology: float
    smoothing: float
    bucket_counts: tuple[int, int]
    bucket_positives: tuple[int, int]

    def predict(self, snapshot: Mapping | None, cutoff: datetime) -> dict[str, float | None]:
        cutoff = utc(cutoff)
        if cutoff < self.fit_cutoff:
            raise ValueError("Prediction cutoff precedes the training information boundary")
        state = recent_strong_activity(snapshot, cutoff) if snapshot is not None else None
        probability = None
        if state is not None:
            index = int(state)
            probability = (
                (self.bucket_positives[index] + self.smoothing * self.climatology)
                / (self.bucket_counts[index] + self.smoothing)
            )
        return {CLIMATOLOGY: self.climatology, PERSISTENCE: probability}


def fit_baselines(
    manifest: SplitManifest, snapshots: Mapping[str, Mapping], *, smoothing: float,
) -> Baselines:
    """Fit natural-prevalence estimates using only the manifest's training role."""
    train = manifest.roles["train"]
    if not train or not isfinite(smoothing) or smoothing <= 0:
        raise ValueError("Nonempty training support and positive smoothing are required")
    counts, positives = [0, 0], [0, 0]
    for row in train:
        snapshot = snapshots.get(row.issue_id)
        state = recent_strong_activity(snapshot, row.input_cutoff) if snapshot is not None else None
        if state is not None:
            counts[int(state)] += 1
            positives[int(state)] += row.outcome
    return Baselines(manifest.split_id, manifest.blocks["train"].end, len(train),
                     sum(row.outcome for row in train) / len(train), smoothing,
                     tuple(counts), tuple(positives))


def score_baselines(
    baselines: Baselines, issues: Iterable, snapshots: Mapping[str, Mapping],
) -> dict[str, dict[str, float | None]]:
    result = {CLIMATOLOGY: {}, PERSISTENCE: {}}
    for row in issues:
        for method, value in baselines.predict(snapshots.get(row.issue_id), row.input_cutoff).items():
            result[method][row.issue_id] = value
    return result
