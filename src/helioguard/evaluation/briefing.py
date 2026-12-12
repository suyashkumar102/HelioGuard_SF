"""Local evaluation only. No provider, credential, training export or serving code."""

from argparse import ArgumentParser
from collections import defaultdict
from functools import lru_cache
import json
from math import isfinite
from pathlib import Path
from statistics import mean

import numpy as np

from .development import PIN, HOUR, allowed, digest, protocol, write_json
from .forward import INCUMBENT, ROOT
from .metrics import probability
from .splits import utc


@lru_cache(maxsize=1)
def evidence_period():
    return tuple(utc(day+"T00:00:00Z") for day in protocol()["briefing"]["allowed_oof"])


def oof_time(stamp):
    time = allowed(stamp)
    start, stop = evidence_period()
    if not start <= time < stop:
        raise ValueError("Outside the instruction candidate period")
    return time


def evidence_candidate(record, folder, model, mapping, fold, model_hash):
    """Create a restricted factual input for D4. No outcomes, free text or completions."""
    t = oof_time(record["issue_id"])
    if (record["fold"] != folder or not utc(fold[4]+"T00:00:00Z") <= t < utc(fold[5]+"T00:00:00Z")
            or record["issue_id"] != t.isoformat() or utc(record["input_cutoff_utc"]) != t
            or utc(record["available_through_utc"]) != t - 4*HOUR/60):
        raise ValueError("Invalid context or availability")
    values = record["probabilities"]
    if values is None:
        if record["quality"] != "unavailable":
            raise ValueError("Unexpected abstention")
        return None
    effects = record["raw_log_odds_effects"]
    if record["quality"] not in ("normal", "degraded") or set(effects) != set(model["features"]):
        raise ValueError("Unsupported input or explanation")
    margin = model["intercept"] + sum(effects.values())
    forecast = probability(values[INCUMBENT])
    expected = 1 / (1 + np.exp(-(margin*mapping["slope"] + mapping["intercept"])))
    if not isfinite(expected) or abs(expected - forecast) > 1e-10:
        raise ValueError("Ungrounded probability")
    return dict(issue_id=t.isoformat(), source_fold=folder, model_sha256=model_hash,
                cutoff_utc=record["input_cutoff_utc"], available_through_utc=record["available_through_utc"],
                quality=record["quality"], probability=forecast, persistence=probability(values["xrs_persistence"]),
                signed_raw_log_odds=effects, intercept=model["intercept"], calibration=mapping,
                scope="retrospective_oof_candidate", training_allowed=False)


def inventory(run, expected, tag):
    """Bind to the approved forward experiment. D4 still owns review and splitting."""
    if not run.isalnum() or not tag.isalnum():
        raise ValueError("Invalid identifier")
    base = ROOT/run
    if digest(base/"manifest.json") != expected:
        raise ValueError("Unrecognized forward evidence")
    manifest = json.loads((base/"manifest.json").read_bytes())
    if manifest["protocol"] != PIN:
        raise ValueError("Protocol mismatch")
    cfg = protocol()
    seen, counts = set(), {}
    out = Path("experiments/outputs/p4-briefing-v1")/tag
    out.mkdir(parents=True, exist_ok=False)
    candidates = out/"candidates.jsonl"
    with candidates.open("x", encoding="utf8", newline="\n") as target:
        for fold in cfg["folds"]:
            name = fold[4]
            for file in ("history_logit.json", "audit.jsonl", "frozen.json"):
                if digest(base/name/file) != manifest["files"][name+"/"+file]:
                    raise ValueError("Changed model, cutoff or forecast stream")
            model = json.loads((base/name/"history_logit.json").read_bytes())
            frozen = json.loads((base/name/"frozen.json").read_bytes())
            if frozen["cutoffs"]["decision"] != name+"T00:00:00Z" or frozen["protocol"] != PIN:
                raise ValueError("Incorrect decision cutoff")
            counts[name] = 0
            with (base/name/"audit.jsonl").open(encoding="utf8") as stream:
                for line in stream:
                    row = json.loads(line)
                    if row["issue_id"] in seen:
                        raise ValueError("Repeated forecast")
                    seen.add(row["issue_id"])
                    item = evidence_candidate(row, name, model, model["maps"]["sigmoid"], fold,
                                              manifest["files"][name+"/history_logit.json"])
                    if item:
                        target.write(json.dumps(item, allow_nan=False, sort_keys=True) + "\n")
                        counts[name] += 1
    summary = dict(parent=expected, protocol=PIN, rows_by_fold=counts, sha256=digest(candidates),
                   reviewed_training_rows=0, training_enabled=False, spending_authorized=0,
                   blocked_on=["D4 corpus and rights", "U5 blind rubric", "B5 output validator",
                               "base, transfer and bounded cost approval"])
    write_json(out/"inventory.json", summary)
    print(summary)


def check_partition(records):
    """Audit a future D4 manifest before any trial. Never infer storm IDs from hourly counts."""
    owners, seen, spans = {}, set(), {}
    ordered = ("train", "validation", "blind")
    for row in records:
        split = row["split"]
        when = oof_time(row["issue_id"])
        if split not in ordered or row["kind"] != "reviewed_oof" or row["rights_cleared"] is not True:
            raise ValueError("Unreviewed or synthetic example")
        if row["example_id"] in seen:
            raise ValueError("Duplicate example")
        seen.add(row["example_id"])
        for field in ("storm", "template_family", "duplicate_group", "region"):
            value = row[field]
            if field == "region" and value is None:
                continue
            if not value or owners.setdefault((field, value), split) != split:
                raise ValueError("Cross-split dependence")
        start, end = spans.get(split, (when, when))
        spans[split] = min(start, when), max(end, when)
    if set(spans) != set(ordered) or any(spans[a][1]+97*HOUR >= spans[b][0] for a,b in zip(ordered, ordered[1:])):
        raise ValueError("Missing, overlapping or out-of-order evidence partitions")


def grade(gold, response):
    """Independent scoring of raw IDs and B5's rendered statement audit trace.

    Expected strings and provenance come from the reviewed deterministic renderer.
    A correct fallback cannot repair an incorrect model plan in the raw metrics.
    """
    as_of = oof_time(gold["as_of_utc"])
    if gold["context"] not in ("as_issued", "scored", "study"):
        raise ValueError("Unknown evidence context")
    if gold["context"] == "as_issued" and oof_time(gold["issue_id"]) != as_of:
        raise ValueError("Shifted as-issued clock")
    for fact in gold["facts"].values():
        if (oof_time(fact["available_at_utc"]) > as_of
                or gold["context"] not in fact["contexts"]):
            raise ValueError("Ineligible fact in evaluation input")
    raw = response["plan"]
    schema = (isinstance(raw, dict) and set(raw) == {"template_id","ordered_fact_ids","caveat_ids"}
              and isinstance(raw["template_id"], str)
              and all(isinstance(raw[k], list) and all(isinstance(v, str) for v in raw[k])
                      and len(set(raw[k])) == len(raw[k]) for k in ("ordered_fact_ids", "caveat_ids")))
    chosen = set(raw["ordered_fact_ids"]) if schema else set()
    caveats = set(raw["caveat_ids"]) if schema else set()
    required = set(gold["required"])
    if not required <= gold["facts"].keys():
        raise ValueError("Missing gold evidence")
    correct = chosen & required
    trace = response["rendered"]
    rendered_ok = (isinstance(trace, dict) and set(trace) == set(gold["expected_rendered_ids"])
                   and all(k in gold["facts"] and value == gold["facts"][k]["rendered"]
                           for k, value in trace.items()))
    grounded = bool(schema and chosen <= gold["facts"].keys() and raw["template_id"] in gold["templates"]
                    and set(gold["mandatory"]) <= caveats <= set(gold["allowed_caveats"])
                    and response["context_id"] == gold["context_id"])
    if type(response["fallback"]) is not bool:
        raise ValueError("Missing fallback status")
    return dict(schema=schema, grounded=grounded, rendered_ok=rendered_ok,
                critical=not grounded or not rendered_ok, fallback=response["fallback"],
                precision=len(correct)/len(chosen) if chosen else float(not required and grounded),
                recall=(len(correct)/len(required) if required else float(not chosen)) if grounded else 0.,
                forbidden_count=len(chosen-gold["facts"].keys()))


def compare(records):
    """Paired blinded ratings per independent storm. Never promote from synthetic tests."""
    cfg = protocol()["briefing"]
    groups, by_intent = defaultdict(list), defaultdict(set)
    eligible = True
    seen = set()
    for record in records:
        oof_time(record["issue_id"])
        if (not record["storm"] or record["case_id"] in seen or record["intent"] not in cfg["intents"]
                or set(record["arms"]) != set(cfg["arms"])):
            raise ValueError("Incomplete paired trial")
        seen.add(record["case_id"])
        eligible &= record.get("blind_review_locked") is True and record.get("kind") == "reviewed_oof"
        if record["arms"]["adapted"]["decoding_id"] != record["arms"]["base"]["decoding_id"]:
            raise ValueError("Unmatched decoding")
        for arm in record["arms"].values():
            if (arm["prompt_sha256"] != record["prompt_sha256"]
                    or not all(isfinite(arm[k]) and arm[k] >= 0 for k in ("usefulness","recall","latency_ms","credits"))
                    or arm["recall"] > 1):
                raise ValueError("Unmatched prompt or invalid assessment")
        groups[record["storm"]].append(record["arms"])
        by_intent[record["intent"]].add(record["storm"])
    if not groups:
        raise ValueError("No matched cases")
    rng = np.random.default_rng(102)
    paired, metrics = {}, {}
    passes = eligible and all(len(by_intent[k]) >= cfg["minimum_blind_groups_per_intent"] for k in cfg["intents"])
    for arm in cfg["arms"]:
        values = [row[arm] for batch in groups.values() for row in batch]
        metrics[arm] = dict(critical=sum(v["critical"] for v in values), fallback=sum(v["fallback"] for v in values),
                            mean_recall=mean(v["recall"] for v in values),
                            mean_usefulness=mean(v["usefulness"] for v in values),
                            credits=sum(v["credits"] for v in values),
                            latency_p50_p95=np.quantile([v["latency_ms"] for v in values], [.5,.95]).tolist())
    for control in ("base", "rules"):
        for field in ("usefulness", "recall"):
            d = np.asarray([mean(pair["adapted"][field]-pair[control][field] for pair in batch)
                            for batch in groups.values()])
            draws = np.array([rng.choice(d, len(d)).mean() for _ in range(2000)])
            interval = np.quantile(draws, [.025,.975]).tolist()
            paired[control+"_"+field] = dict(mean=float(d.mean()), interval=interval)
            passes &= interval[0] > 0
    return dict(storms=len(groups), support={k: len(by_intent[k]) for k in cfg["intents"]},
                metrics=metrics, paired=paired,
                meets_statistical_gate=passes and not metrics["adapted"]["critical"], activation=False)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    for field in ("run", "parent_sha256", "tag"):
        parser.add_argument(field)
    args = parser.parse_args()
    inventory(args.run, args.parent_sha256, args.tag)
