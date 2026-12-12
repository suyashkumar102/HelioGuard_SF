"""Evaluate warning policies on frozen development folds without emitting advisories."""

from argparse import ArgumentParser
from datetime import timedelta
from itertools import product
import json
from pathlib import Path

from .development import HOUR, PIN, allowed, digest, forward_fold, issue_key, protocol, read_baseline, write_json
from .forward import INCUMBENT, ROOT, split_inputs
from .splits import utc
from .transitions import verified_stream
from .warning_evaluation import review_policies, score_timeline


def simulate(issue_ids, scores, *, cut: float, confirmation: int, cooldown: int, renew: bool, parse=allowed):
    """Return one causal warning state per decision issue, retaining score gaps."""
    if not 0 <= cut <= 1 or confirmation < 1 or cooldown < 0:
        raise ValueError("Invalid warning policy")
    previous = last_trigger = expires = None
    episode = None
    streak = 0
    triggered_in_streak = False
    for issue_id in issue_ids:
        stamp = parse(issue_id)
        if previous is not None and stamp <= previous:
            raise ValueError("Warning issues must be strictly chronological")
        gap = previous is not None and stamp - previous != HOUR
        score = scores.get(issue_id)
        qualifies = score is not None and score >= cut
        if gap or not qualifies:
            streak = 0
            triggered_in_streak = False
        if gap or score is None:
            episode = expires = None
        if expires is not None and stamp >= expires:
            episode = expires = None
        if qualifies:
            streak += 1
        ready = streak >= confirmation and episode is None and (renew or not triggered_in_streak)
        suppressed = bool(ready and last_trigger is not None and stamp - last_trigger < cooldown * HOUR)
        trigger = None
        renewal = False
        if ready and not suppressed:
            episode = f"preview:{issue_id}"
            renewal = triggered_in_streak
            triggered_in_streak = True
            last_trigger, expires, trigger = stamp, stamp + timedelta(hours=24), "start"
        previous = stamp
        yield {"issue_id": issue_id, "active": episode is not None, "episode_id": episode,
               "trigger": trigger, "renewal": renewal, "suppressed": suppressed}


def decision_inputs(source, fold, parent, name, manifest):
    predictions, matched = verified_stream(parent / name / "decision.jsonl", fold, "decision", manifest)
    eligible, _, _, _ = split_inputs(fold, "decision")
    keys = [issue_key(row) for row in eligible]
    scores = {key: row[INCUMBENT] for key, row in predictions.items()}
    verified = [issue_key(row) for row in matched]
    event_ids = {event for row in matched for event in row["label"]["event_ids"]}
    events = {event["event_id"]: event["onset_at_utc"]
              for edition in source.editions.values() for event in edition["events"] if event["event_id"] in event_ids}
    if set(events) != event_ids:
        raise ValueError("Missing verified issue event")
    return keys, scores, verified, events


def expiry_diagnostic(predictions, source):
    keys = sorted(key for key in predictions if "2025-12-24" <= key < "2025-12-28"
                  and source.issues[key]["flux_quiet"]["72"] is True)
    onset = utc("2025-12-27T01:38:00Z")
    starts = {}
    scores = {key: predictions[key]["selected"] for key in keys}
    for renew in (False, True):
        timeline = simulate(keys, scores, cut=.35, confirmation=2, cooldown=0, renew=renew, parse=utc)
        starts[str(renew).lower()] = [
            {"confirmed_utc": row["issue_id"], "expires_utc": (utc(row["issue_id"]) + 24 * HOUR).isoformat(),
             "covers_onset": utc(row["issue_id"]) < onset <= utc(row["issue_id"]) + 24 * HOUR}
            for row in timeline if row["trigger"] == "start" and utc(row["issue_id"]) < onset
        ]
    return {"scope": "regression example only", "onset_utc": onset.isoformat(), "renewal": starts}


def run(run_id: str, expected: str, output: Path):
    if not run_id.isalnum():
        raise ValueError("Invalid forward-run identifier")
    parent = ROOT / run_id
    if digest(parent / "manifest.json") != expected:
        raise ValueError("Forward manifest digest mismatch")
    manifest = json.loads((parent / "manifest.json").read_bytes())
    if manifest["protocol"] != PIN:
        raise ValueError("Unsupported forward protocol")
    cfg = protocol()
    design = cfg["warnings"]
    source, audit_predictions, _, _ = read_baseline()
    arms = {}
    support = {}
    scenarios = tuple(product(design["cuts"], design["confirmation_issues"], design["cooldown_hours"], (False, True)))
    output.mkdir(parents=True, exist_ok=False)
    for boundaries in cfg["folds"]:
        fold = forward_fold(source, boundaries)
        name = boundaries[-2]
        keys, probabilities, verified, events = decision_inputs(source, fold, parent, name, manifest)
        support[name] = {"attempts": len(keys), "scored": len(probabilities), "verified": len(verified), "events": len(events)}
        for cut, confirmation, cooldown, renew in scenarios:
            identity = f"{cut:.2f}/{confirmation}/{cooldown}/{int(renew)}"
            timeline = list(simulate(keys, probabilities, cut=cut, confirmation=confirmation, cooldown=cooldown, renew=renew))
            score = score_timeline(keys, verified, events, timeline)
            score.update(renewals=sum(row["renewal"] for row in timeline), suppressed_hours=sum(row["suppressed"] for row in timeline))
            arms.setdefault(identity, {})[name] = {k: v for k, v in score.items() if k != "matches"}
    decision = review_policies(arms, design, set(support))
    write_json(output / "report.json", {
        "scope": "research_preview", "parent_manifest_sha256": expected, "protocol": PIN, "folds": support,
        "policy_count": len(scenarios), "scenarios": arms, "decision": decision,
        "december_expiry": expiry_diagnostic(audit_predictions, source),
        "limitations": ["Decision periods can overlap across refits.", "New starts are matched once to a verified 24-hour onset.",
                        "Warning hours count visible active slots. Gaps end the displayed state.", "No approved notification budget."],
    })
    print(json.dumps({"policy_count": len(scenarios), "folds": support, "decision": decision,
                      "report_sha256": digest(output / "report.json")}))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    parser.add_argument("manifest_sha256")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    run(args.run_id, args.manifest_sha256, args.output)


if __name__ == "__main__":
    main()
