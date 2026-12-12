"""Exploratory first-onset evaluation on development folds. No D3 release or promotion."""

from argparse import ArgumentParser
from datetime import timedelta
import json
from pathlib import Path
from statistics import median

import numpy as np
from threadpoolctl import threadpool_limits

from helioguard.models.experiment import fit_model, outcomes, supported
from helioguard.models.hazard import NAMES, fit_hazard
from .development import (PIN, HOUR, allowed, check_files, digest, forward_fold, issue_key,
                          protocol, read_baseline, write_json)
from .diagnostics import _confirmed, _first_events, threshold_for
from .forward import INCUMBENT, ROOT, block_differences, split_inputs
from .metrics import probability_metrics
from .quiet import quiet_episode_report
from .splits import utc
from .warning_evaluation import hourly_curve, paired_event_recall, review_policies

DESIGN = Path("configs/science/p4-transition-v2.json")
DAY = timedelta(days=1)


def verified_stream(path, fold, role, manifest):
    if role not in ("decision", "audit") or digest(path) != manifest["files"][f"{path.parent.name}/{path.name}"]:
        raise ValueError("Unapproved forecast stream")
    eligible, issued, matched, _ = split_inputs(fold, role)
    emitted = {issue_key(r) for r in issued}
    p = {}
    with path.open(encoding="utf8") as stream:
        for line, row in zip(stream, eligible, strict=True):
            data = json.loads(line)
            key = issue_key(row)
            allowed(key)
            if (data["issue_id"] != key or data["fold"] != path.parent.name
                    or (data["probabilities"] is not None) != (key in emitted)):
                raise ValueError("Wrong issuance order, fold or mask")
            if key in emitted:
                p[key] = data["probabilities"]
    return p, matched


def visible_catalog(editions, end):
    return {d: v for d, v in editions.items() if v["usable"] and utc(v["available_at_utc"]) < end}


def covered(catalog, stamp, hours):
    return all((stamp - DAY*j).date().isoformat() in catalog for j in range(-1, hours//24+1))


def ongoing(catalog, stamp):
    return any(utc(e["onset_at_utc"]) <= stamp <= utc(e["end_at_utc"])
               for offset in (-1, 0) for e in catalog[(stamp + offset*DAY).date().isoformat()]["events"])


def first_lead(row, first):
    stamp = allowed(issue_key(row))
    leads = [(first[key].onset_at - stamp)/HOUR for key in row["label"]["event_ids"] if key in first]
    if any(not 0 < lead <= 24 for lead in leads):
        raise ValueError("Invalid first-onset label")
    return min(leads, default=None)


def conditional(rows, first):
    leads = [first_lead(r, first) for r in rows]
    return [dict(r, label=dict(r["label"], y=int(lead is not None)))
            for r, lead in zip(rows, leads, strict=True)], leads


def cohort(fold, role, editions, hours):
    catalog = visible_catalog(editions, fold.split.blocks[role].end)
    first = _first_events(catalog, hours)
    raw = fold.rows(role)
    quiet = [row for row in raw if row["flux_quiet"][str(hours)] is True]
    assessed = [r for r in quiet if covered(catalog, utc(issue_key(r)), hours)]
    return catalog, first, assessed


def episode_summary(rows, p, cut, verified, events, lead=0, exclude=None):
    alerts = _confirmed(rows, p, cut)
    if exclude:
        alerts = [a for a in alerts if a.issue_id not in exclude]
    # An onset must still be in the original 24-hour horizon. Do not shift the forecast.
    result = quiet_episode_report(list(events.values()), alerts, eligible_issue_ids={issue_key(r) for r in rows},
                                  verified_issue_ids=verified, covered_quiet_days=len(verified)/24)
    if lead:
        # With >=24 h silence, at most one qualifying first event lies in a horizon.
        late = [m for m in result["matches"] if m["lead_hours"] < lead]
        result["too_late"] = len(late)
        result["matches"] = [m for m in result["matches"] if m["lead_hours"] >= lead]
        result["missed_event_ids"].extend(m["event_id"] for m in late)
        result["detected_onsets"] -= len(late)
        result["missed_onsets"] += len(late)
        result["median_lead_hours"] = median(m["lead_hours"] for m in result["matches"]) if result["matches"] else None
    return result


def choose_cuts(issued, scores, verified, events, design, reference_cut):
    reference = episode_summary(issued, scores[INCUMBENT], reference_cut, verified, events)
    chosen = {INCUMBENT: reference_cut}
    for method, p in scores.items():
        if method == INCUMBENT:
            continue
        ranks = []
        for cut in design["grid"]:
            result = episode_summary(issued, p, cut, verified, events)
            if result["false_warning_count"] <= reference["false_warning_count"]:
                ranks.append((result["detected_onsets"], -result["false_warning_count"], cut))
        chosen[method] = max(ranks)[-1] if ranks else 1.
    return chosen


def score_quiet(fold, editions, streams, hours, design, cfg, output, change):
    train, leads = [], []
    for role in ("train", "selection"):
        _, first, assessed = cohort(fold, role, editions, hours)
        target, durations = conditional(assessed, first)
        train.extend(target)
        leads.extend(durations)
    if len(set(outcomes(train))) < 2:
        return {"withheld": "training has insufficient conditional support"}
    hazard = fit_hazard(train, leads, [24]*len(train), design["penalty_C"])
    direct = fit_model("history_logit", train, cfg["seed"], columns=NAMES)
    model_path = output / f"quiet-{hours}.json"
    def coefficients(m):
        return dict(intercept=float(m.estimator.intercept_[0]), weights=m.estimator.coef_[0].tolist(),
                    medians=m.medians.tolist(), centers=m.centers.tolist(), scales=m.scales.tolist())

    write_json(model_path, dict(scope="exploratory", features=NAMES, hazard=hazard.parameters(),
                                direct=coefficients(direct), change=coefficients(change)))
    for role in ("decision", "audit"):
        catalog, first, assessed = cohort(fold, role, editions, hours)
        raw = supported([fold.issues[i.issue_id] for i in fold.split.eligible[role]])
        issued = [r for r in raw if r["flux_quiet"][str(hours)] is True]
        verified = {issue_key(r) for r in assessed}
        if not assessed:
            return {"withheld": f"No {role} cohort"}
        all_first = {k for r in fold.rows(role) for k in r["label"]["event_ids"] if k in first}
        events = {k: first[k] for r in assessed for k in r["label"]["event_ids"] if k in first}
        scores = {k: [streams[role][issue_key(r)][k] for r in issued] for k in (INCUMBENT, "xrs_persistence")}
        scores.update(change=change.probabilities(issued), hazard=hazard.predict(issued),
                      conditional_logit=direct.probabilities(issued))
        if role == "decision":
            if len(events) < design["minimum_decision_first_events"]:
                return {"withheld": "no reachable decision events"}
            decision = fold.rows("decision")
            reference_cut = threshold_for(decision, [streams["decision"][issue_key(r)][INCUMBENT]
                                                      for r in decision], design["grid"])
            cuts = choose_cuts(issued, scores, verified, events, design, reference_cut)
            write_json(output / f"cuts-{hours}.json", dict(cuts=cuts, reachable=len(events)))
    filtered = {k: [v for v, r in zip(p, issued, strict=True) if issue_key(r) in verified] for k, p in scores.items()}
    if [issue_key(r) for r in issued if issue_key(r) in verified] != [issue_key(r) for r in assessed]:
        raise ValueError("Cohort order changed")
    target, _ = conditional(assessed, first)
    diagnostics = {}
    for name, rows, methods in (("ordinary", assessed, [INCUMBENT, "change", "xrs_persistence"]),
                                ("first", target, ["conditional_logit", "hazard"])):
        pred = {m: filtered[m] for m in methods}
        diagnostics[name] = {"brier": {k: probability_metrics(outcomes(rows), p)["brier_score"]
                                        for k, p in pred.items()},
                             "differences": block_differences(rows, pred, cfg, methods[0])}
    exclude = {issue_key(r) for r in assessed if ongoing(catalog, utc(issue_key(r)))}
    alarms = {}
    for method, p in scores.items():
        alarms[method] = {str(lead): episode_summary(issued, p, cuts[method], verified, events, lead)
                          for lead in cfg["quiet"]["lead_hours"]}
        alarms[method]["outside_ongoing"] = episode_summary(issued, p, cuts[method], verified, events, exclude=exclude)
    with (output / f"forecast-{hours}.jsonl").open("x", encoding="utf8", newline="\n") as stream:
        for i, row in enumerate(issued):
            stream.write(json.dumps(dict(issue_id=issue_key(row), scores={k: p[i] for k, p in scores.items()}),
                                    allow_nan=False, sort_keys=True) + "\n")
    return dict(first=len(all_first), reachable=len(events), unreachable=len(all_first-set(events)),
                issued=len(issued), verified=len(assessed), censored=len(issued)-len(assessed),
                unknown_proxy=sum(r["flux_quiet"][str(hours)] is None for r in raw),
                excluded_ongoing=len(exclude), alarms=alarms, cuts=cuts, diagnostics=diagnostics,
                event_times={k: e.onset_at.isoformat() for k, e in events.items()})


def original_misses(source, predictions, frozen):
    """Characterize the original failures without fitting or searching new thresholds."""
    catalog = visible_catalog(source.editions, source.split.blocks["audit"].end)
    first = _first_events(catalog, 72)
    rows = [r for r in source.rows("audit") if r["flux_quiet"]["72"] is True]
    ids = {k for row in rows for k in row["label"]["event_ids"] if k in first}
    cut = frozen["thresholds"]["selected"]
    issued = [source.issues[k] for k in predictions if source.issues[k]["flux_quiet"]["72"] is True]
    alerts = _confirmed(issued, [predictions[issue_key(r)]["selected"] for r in issued], cut)
    report = []
    for event in sorted(ids):
        history = [r for r in rows if event in r["label"]["event_ids"]]
        scores = [predictions[issue_key(r)]["selected"] for r in history]
        peak = history[int(np.argmax(scores))]
        stamp = utc(issue_key(peak))
        recent = [a for a in alerts if first[event].onset_at - 48*HOUR <= a.confirmed_at < first[event].onset_at]
        trigger = recent[-1] if recent else None
        report.append(dict(event=event, verified_opportunities=len(history), peak=max(scores),
                           prior_confirmation=trigger.confirmed_at.isoformat() if trigger else None,
                           minutes_after_expiry=(first[event].onset_at-trigger.horizon_end).total_seconds()/60
                           if trigger else None,
                           above_cut=sum(p >= cut for p in scores), cut=cut,
                           peak_lead_hours=(first[event].onset_at-stamp)/HOUR,
                           consecutive_opportunities=sum(utc(issue_key(b))-utc(issue_key(a)) == HOUR
                                                         for a,b in zip(history, history[1:])),
                           peak_inputs={k: peak["feature"]["values"][k] for k in NAMES[:-1]}))
    return report


def aggregate(folds, hours):
    valid = [v[str(hours)] for v in folds.values() if "alarms" in v[str(hours)]]
    if not valid:
        return {"withheld": True}
    events = {k: t for fold in valid for k, t in fold["event_times"].items()}
    if len(events) != sum(r["reachable"] for r in valid):
        raise ValueError("Storm event overlaps folds")
    results = {k: sum(r[k] for r in valid) for k in ("first","reachable","unreachable","issued","verified","censored")}
    results["folds"] = len(valid)
    results["methods"] = {}
    for name in valid[0]["alarms"]:
        reports = [r["alarms"][name]["0"] for r in valid]
        hits = [m for r in reports for m in r["matches"]]
        ref = [m["event_id"] for r in valid for m in r["alarms"][INCUMBENT]["0"]["matches"]]
        results["methods"][name] = dict(hits=len(hits), misses=len(events)-len(hits),
            false=sum(r["false_warning_count"] for r in reports),
            unknown=sum(r["unverifiable_warning_count"] for r in reports),
            median_lead=median(m["lead_hours"] for m in hits) if hits else None,
            by_lead={k: sum(r["alarms"][name][k]["detected_onsets"] for r in valid)
                     for k in valid[0]["alarms"][name]},
            recall_difference_interval=paired_event_recall(events,[m["event_id"] for m in hits],ref))
    return results


def run(run_id, expected, tag):
    if not run_id.isalnum() or not tag.isalnum():
        raise ValueError("Invalid run identifier")
    parent = ROOT / run_id
    if digest(parent/"manifest.json") != expected:
        raise ValueError("Forward manifest digest mismatch")
    manifest = json.loads((parent/"manifest.json").read_bytes())
    if manifest["protocol"] != PIN:
        raise ValueError("Wrong protocol")
    cfg = protocol()
    if digest(DESIGN) != "00bb163efcb15b52e99945c326dc4d930471b8a44c75597fa15e527336a2ec50":
        raise ValueError("Unreviewed transition design")
    design = json.loads(DESIGN.read_bytes())
    source, predictions, frozen, _ = read_baseline()
    out = Path("experiments/outputs/p4-transition-v2") / tag
    out.mkdir(parents=True, exist_ok=False)
    records, warnings, pooled_rows, pooled_p = {}, {}, [], []
    hours = [cfg["quiet"]["primary_hours"], *cfg["quiet"]["sensitivity_hours"]]
    for dates in cfg["folds"]:
        name = dates[-2]
        fold = forward_fold(source, dates)
        folder = out / name
        folder.mkdir()
        streams = {}
        for role in ("decision", "audit"):
            p, matched = verified_stream(parent / name / (role+".jsonl"), fold, role, manifest)
            streams[role] = p
            if role == "decision":
                values = [p[issue_key(r)][INCUMBENT] for r in matched]
                warnings[name] = hourly_curve(matched, values, cfg["warnings"]["cuts"])
                pooled_rows.extend(matched)
                pooled_p.extend(values)
        change = fit_model("history_logit", fold.rows("train")+fold.rows("selection"), cfg["seed"], columns=NAMES)
        records[name] = {str(h): score_quiet(fold, source.editions, streams, h, design, cfg, folder, change)
                         for h in hours}
        print("Scored", name, flush=True)
    warnings["pooled_decision"] = hourly_curve(pooled_rows, pooled_p, cfg["warnings"]["cuts"])
    warnings["status"] = review_policies({}, cfg["warnings"], set(records))
    warnings["scope"] = "descriptive threshold sweep only; 0.35 was learned after early folds"
    warnings["original_audit_regression"] = hourly_curve(source.rows("audit"),
        [predictions[issue_key(r)]["selected"] for r in source.rows("audit")], [.35])
    write_json(out/"thresholds.json", warnings)
    write_json(out/"misses.json", original_misses(source, predictions, frozen))
    write_json(out/"study.json", dict(folds=records, pooled={str(h): aggregate(records, h) for h in hours},
                                      scope="exploratory; independent D3 cohort missing"))
    check_files(cfg["source_sha256"])
    files = {p.relative_to(out).as_posix(): digest(p) for p in sorted(out.rglob("*")) if p.is_file()}
    write_json(out/"manifest.json", dict(parent=expected, design=digest(DESIGN), files=files))
    print(out, digest(out/"manifest.json"))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    for field in ("forward_run", "parent_sha256", "run_id"):
        parser.add_argument(field)
    args = parser.parse_args()
    with threadpool_limits(limits=1):
        run(args.forward_run, args.parent_sha256, args.run_id)
