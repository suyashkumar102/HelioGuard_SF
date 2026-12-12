"""Prepare a local, quarantined editorial queue from authenticated forecast facts."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from .briefing import oof_time
from .development import HOUR, digest, write_json


def prepare(source: Path, expected: str, output: Path) -> dict:
    if digest(source) != expected:
        raise ValueError("Candidate inventory digest mismatch")
    boundaries = tuple(oof_time(day + "T00:00:00Z") for day in ("2024-10-01", "2025-01-01", "2025-04-01"))
    output.mkdir(parents=True, exist_ok=False)
    counts, seen = Counter(), set()
    with source.open(encoding="utf8") as rows, (output / "review.jsonl").open("x", encoding="utf8", newline="\n") as target:
        for raw in rows:
            row = json.loads(raw)
            stamp = row["issue_id"]
            issue = oof_time(stamp)
            if (stamp in seen or row["scope"] != "retrospective_oof_candidate" or row["training_allowed"] is not False
                    or oof_time(row["cutoff_utc"]) != issue):
                raise ValueError("Inconsistent candidate identity or eligibility")
            seen.add(stamp)
            if any(boundary - 97 * HOUR <= issue < boundary + 97 * HOUR for boundary in boundaries):
                counts["boundary_excluded"] += 1
                continue
            group = "reserved_review" if issue >= boundaries[2] else "editorial_review"
            selected_intent = ("drivers", "baseline", "quality", "outcome")[int(sha256(stamp.encode()).hexdigest(), 16) % 4]
            if selected_intent == "drivers":
                facts = {"probability": row["probability"], "signed_raw_log_odds": row["signed_raw_log_odds"]}
                caveats = ["retrospective", "raw_model_scale", "association_only"]
            elif selected_intent == "baseline":
                facts = {"probability": row["probability"], "xrs_persistence": row["persistence"]}
                caveats = ["retrospective", "baseline_is_comparator"]
            elif selected_intent == "quality":
                facts = {"quality": row["quality"], "cutoff_utc": row["cutoff_utc"], "available_through_utc": row["available_through_utc"]}
                caveats = ["retrospective", "reconstructed_availability"]
            else:
                facts = {}
                caveats = ["retrospective", "outcome_withheld"]
            target.write(json.dumps({
                "issue_id": stamp, "as_of_utc": stamp, "fold": row["source_fold"], "model_sha256": row["model_sha256"],
                "question": selected_intent, "facts": facts, "required_caveats": caveats, "review_group": group,
                "reviewed": False, "rights_cleared": False, "training_allowed": False,
            }, sort_keys=True, allow_nan=False) + "\n")
            counts[group] += 1
    summary = {"source_sha256": expected, "candidates_read": len(seen), "counts": dict(counts),
               "reviewed_training_rows": 0, "blind_groups_confirmed": 0,
               "review_sha256": digest(output / "review.jsonl"), "transfer_authorized": False}
    write_json(output / "report.json", summary)
    return summary


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("sha256")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(prepare(args.source, args.sha256, args.output)))


if __name__ == "__main__":
    main()
