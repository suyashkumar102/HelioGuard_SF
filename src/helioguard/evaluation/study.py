"""Load a pinned, purged study and evaluate only its development partitions."""

from collections import Counter
from dataclasses import dataclass
from datetime import timedelta
from hashlib import sha256
import json

from helioguard.data.archive_development import _json
from helioguard.data.edition_study import OUTPUT, PROTOCOL, read_protocol
from helioguard.data.records import hourly_issues
from helioguard.features.temporal import SPEC, window_end
from helioguard.models.experiment import supported

from .splits import SplitManifest, build_manifest, utc


@dataclass
class Study:
    split: SplitManifest
    protocol: dict
    dataset: dict
    issues: dict
    editions: dict

    def rows(self, role: str):
        if role == "final_test":
            raise ValueError("Final test is sealed")
        return supported([self.issues[row.issue_id] for row in self.split.roles[role]])

    def support(self, role):
        rows = self.rows(role)
        nominal = self.split.blocks[role]
        ids = {key for row in rows for key in row["label"]["event_ids"]}
        days = {key[4:12] for key in ids}
        times = sorted(utc(row["issue"]["issued_at_utc"]) for row in rows if row["label"]["y"])
        return {
            "grid": int((nominal.end - nominal.start) / timedelta(hours=1)),
            "mature": len(self.split.roles[role]), "scored": len(rows),
            "positive": len(times), "distinct_onsets": len(ids), "distinct_onset_days": len(days),
            "positive_clusters_24h": int(bool(times)) + sum(
                right - left >= timedelta(days=1) for left, right in zip(times, times[1:])),
            "state_counts": dict(Counter(row["feature"]["quality"]["state"] for row in rows)),
            "excluded": dict(self.split.excluded[role]),
        }


def check_support(study):
    train = study.support("train")
    calibration = study.support("calibration")
    if (train["distinct_onsets"] < study.protocol["min_train_onsets"]
            or train["distinct_onset_days"] < study.protocol["min_train_event_days"]
            or calibration["distinct_onsets"] < study.protocol["min_calibration_onsets"]):
        raise ValueError("Insufficient event support for the study")
    for role in ("train", "selection", "calibration", "decision"):
        rows = study.rows(role)
        if {row["label"]["y"] for row in rows} != {0, 1}:
            raise ValueError(f"Both outcomes are required in {role}")
        end = study.split.blocks[role].end
        for row in rows:
            label = row["label"]
            if utc(label["mature_at_utc"]) >= end or utc(label["horizon_end_utc"]) + timedelta(hours=73) >= end:
                raise ValueError("Late or overlapping information at a role boundary")


def load_study(output=OUTPUT) -> Study:
    protocol, blocks = read_protocol()
    dataset = json.loads((output / "dataset.json").read_bytes())
    if (dataset["protocol_sha256"] != sha256(PROTOCOL.read_bytes()).hexdigest()
            or dataset["feature_sha256"] != sha256(SPEC.model_dump_json().encode()).hexdigest()):
        raise ValueError("Protocol or feature schema has changed since export")
    edition_body = (output / "editions.json").read_bytes()
    if sha256(edition_body).hexdigest() != dataset["editions_sha256"]:
        raise ValueError("Edition digest mismatch")
    rows = {}
    meta, labels = [], {}
    stop = blocks["final_test"].start
    grid = hourly_issues(blocks["train"].start, stop)
    digest = sha256()
    label_digest = sha256()
    with (output / "issues.jsonl").open("rb") as stream:
        for raw, expected in zip(stream, grid, strict=True):
            digest.update(raw)
            record = json.loads(raw)
            feature = record["feature"]
            if (record["issue"] != expected.model_dump(mode="json")
                    or feature["issue_id"] != expected.issue_id
                    or feature["input_cutoff_utc"] != record["issue"]["input_cutoff_utc"]
                    or feature["feature_schema_id"] != SPEC.feature_schema_id
                    or feature["quality_policy_id"] != SPEC.policy.quality_policy_id
                    or feature["snapshot_id"] != dataset["inputs"]["snapshot_id"]
                    or set(feature["values"]) != set(SPEC.feature_names)
                    or utc(record["available_through_utc"]) != window_end(expected)):
                raise ValueError("Issue identity, temporal cutoff or feature lineage mismatch")
            meta.append(record["issue"])
            labels[expected.issue_id] = record["label"]
            label_digest.update(_json(record["label"]))
            rows[expected.issue_id] = record
    if (digest.hexdigest() != dataset["issues_sha256"]
            or label_digest.hexdigest() != dataset["inputs"]["label_sha256"]):
        raise ValueError("Issue or label digest mismatch")
    meta.extend(item.model_dump(mode="json") for item in hourly_issues(stop, blocks["final_test"].end))
    manifest = build_manifest(meta, labels, blocks, dataset["inputs"],
                              embargo_hours=protocol["embargo_hours_after_horizon"])
    if (manifest.split_id != dataset["split_id"]
            or manifest.to_dict() != json.loads((output / "split.json").read_bytes())):
        raise ValueError("Split membership differs from the data export")
    study = Study(manifest, protocol, dataset, rows, json.loads(edition_body))
    check_support(study)
    return study
