"""Score B4's externally confirmed episodes. This module never sends or simulates alerts."""

from bisect import bisect_left
from collections import defaultdict
from math import isfinite
from statistics import median

import numpy as np

from .development import HOUR, allowed, issue_key
from .metrics import probability_metrics, ratio
from .quiet import ConfirmedWarning, QuietOnset, quiet_episode_report
from .splits import HORIZON


def hourly_curve(rows, probabilities, cuts):
    """Descriptive alert-hours on decision issues. No implicit episode policy."""
    times = [allowed(issue_key(r), regression=True) for r in rows]
    if any(b <= a for a, b in zip(times, times[1:])):
        raise ValueError("Expected unique chronological hours")
    y = [r["label"]["y"] for r in rows]
    curve = []
    for cut in cuts:
        metrics = probability_metrics(y, probabilities, threshold=cut)
        warned = [i for i, p in enumerate(probabilities) if p >= cut]
        adjacent = sum(i > 0 and times[i] - times[i-1] == HOUR and probabilities[i-1] >= cut for i in warned)
        curve.append(dict(cut=cut, warning_hours=len(warned), adjacent_positive_hours=adjacent,
                          hours_per_covered_day=ratio(len(warned)*24, len(y)), **metrics))
    return curve


def score_timeline(eligible, verified, events, timeline):
    """Local evaluation adapter. B4 supplies one row per eligible issue including gaps.

    Row fields are issue_id, active (bool), trigger (None/start/repeat/escalation)
    and episode_id (required when active). A start is the confirmation hour.
    Only starts can receive detection credit. Verification never alters the stream.
    """
    if [r["issue_id"] for r in timeline] != eligible or len(set(eligible)) != len(eligible):
        raise ValueError("B4 support mismatch")
    stamps = [allowed(key) for key in eligible]
    if any(b <= a for a, b in zip(stamps, stamps[1:])) or not set(verified) <= set(eligible):
        raise ValueError("Invalid support")
    starts, seen = [], set()
    previous = last_active = None
    repeats = warning_hours = 0
    for row, stamp in zip(timeline, stamps, strict=True):
        token, trigger, active = row["episode_id"], row["trigger"], row["active"]
        if type(active) is not bool or bool(token) != active or (not active and trigger is not None):
            raise ValueError("Inconsistent activation")
        if trigger == "start":
            if token in seen:
                raise ValueError("Duplicated episode")
            seen.add(token)
            starts.append(ConfirmedWarning(token, row["issue_id"], stamp, stamp, stamp + HORIZON))
        elif trigger not in (None, "repeat", "escalation") or (
                active and (last_active != token or previous is None or stamp - previous != HOUR)):
            raise ValueError("Missing confirmation or gap")
        repeats += trigger in ("repeat", "escalation")
        warning_hours += active
        previous, last_active = stamp, token
    onsets = [QuietOnset(key, allowed(at)) for key, at in events.items()]
    verified_keys = set(verified)
    valid_hours = [stamp for key, stamp in zip(eligible, stamps, strict=True) if key in verified_keys]

    def covered(onset):
        preceding = bisect_left(valid_hours, onset)
        return preceding > 0 and onset <= valid_hours[preceding - 1] + HORIZON

    if any(not covered(e.onset_at) for e in onsets):
        raise ValueError("Event outside verified exposure")
    report = quiet_episode_report(onsets, starts, eligible_issue_ids=set(eligible),
                                  verified_issue_ids=set(verified), covered_quiet_days=len(verified)/24)
    leads = [m["lead_hours"] for m in report["matches"]]
    return dict(hits=len(leads), misses=len(events) - len(leads), events=len(events),
                episode_precision=ratio(len(leads), len(leads) + report["false_warning_count"]),
                false_episodes=report["false_warning_count"], unresolved=report["unverifiable_warning_count"],
                false_per_day=report["false_warnings_per_covered_quiet_day"],
                event_recall=ratio(len(leads), len(events)), warning_hours=warning_hours,
                hours_per_day=ratio(24*warning_hours, len(eligible)), repeats=repeats,
                lead_minutes=median(leads)*60 if leads else None, matches=report["matches"])


def review_policies(arms, budget, required_folds):
    """Only review complete matched decision-fold reports. Activation is external."""
    keys = ("minimum_event_recall", "maximum_false_episodes_per_day", "maximum_warning_hours_per_day")
    if any(budget.get(k) is None for k in keys):
        return {"candidate": None, "reason": "unapproved_budget"}
    recall, false, hours = (budget[k] for k in keys)
    if not (0 <= recall <= 1 and isfinite(false) and 0 <= false and 0 <= hours <= 24):
        raise ValueError("Invalid budget")
    ranks = []
    for name, folds in arms.items():
        if not required_folds or set(folds) != set(required_folds):
            continue
        if all(not r["unresolved"] and r["event_recall"] is not None and r["event_recall"] >= recall
               and r["false_per_day"] is not None and r["false_per_day"] <= false
               and r["hours_per_day"] is not None and r["hours_per_day"] <= hours for r in folds.values()):
            ranks.append((*[sum(r[k] for r in folds.values())
                            for k in ("misses", "false_episodes", "warning_hours", "repeats")], name))
    return {"candidate": min(ranks)[-1] if ranks else None,
            "reason": "needs_independent_confirmation" if ranks else "no_eligible_policy"}


def paired_event_recall(events, left_hits, right_hits, *, draws=2000, seed=102):
    """Resample onset weeks, keeping each event in the same draw for both policies."""
    if not (set(left_hits) | set(right_hits)) <= events.keys():
        raise ValueError("Unknown matched event")
    groups = defaultdict(list)
    for key, stamp in events.items():
        groups[int(allowed(stamp, regression=True).timestamp() // (168*3600))].append(
            int(key in left_hits) - int(key in right_hits))
    if len(groups) < 6:
        return None
    groups = [groups[k] for k in sorted(groups)]
    ids = np.random.default_rng(seed).integers(len(groups), size=(draws, len(groups)))
    diffs = np.array(list(map(sum, groups)))[ids].sum(axis=1) / np.array(list(map(len, groups)))[ids].sum(axis=1)
    return np.quantile(diffs, [.025, .975]).tolist()
