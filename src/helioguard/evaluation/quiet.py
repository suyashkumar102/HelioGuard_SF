"""Episode verification for already-confirmed, quiet-at-issue warnings."""

from dataclasses import dataclass
from datetime import datetime
from math import isfinite
from statistics import median

from helioguard.evaluation.splits import HORIZON, utc


@dataclass(frozen=True)
class QuietOnset:
    event_id: str
    onset_at: datetime


@dataclass(frozen=True)
class ConfirmedWarning:
    episode_id: str
    issue_id: str
    issued_at: datetime
    confirmed_at: datetime
    horizon_end: datetime


def quiet_episode_report(
    onsets: list[QuietOnset],
    warnings: list[ConfirmedWarning],
    *,
    eligible_issue_ids: set[str],
    verified_issue_ids: set[str],
    covered_quiet_days: float,
) -> dict:
    """Use unique, verified onsets and a frozen, one-to-one match in warning order."""
    if not isfinite(covered_quiet_days) or covered_quiet_days < 0:
        raise ValueError("Quiet exposure must be finite and nonnegative")
    if not verified_issue_ids <= eligible_issue_ids:
        raise ValueError("Verified quiet issues must belong to the eligible cohort")
    unique_onsets = {}
    for onset in onsets:
        time = utc(onset.onset_at)
        if onset.event_id in unique_onsets and unique_onsets[onset.event_id] != time:
            raise ValueError("Conflicting timestamps for a verified onset")
        unique_onsets[onset.event_id] = time
    ordered_onsets = sorted(unique_onsets.items(), key=lambda item: (item[1], item[0]))
    episodes = {}
    for warning in warnings:
        issued, confirmed, end = map(utc, (warning.issued_at, warning.confirmed_at, warning.horizon_end))
        if end != issued + HORIZON or not issued <= confirmed < end:
            raise ValueError("Invalid confirmed warning timing")
        if warning.issue_id not in eligible_issue_ids:
            continue
        previous = episodes.get(warning.episode_id)
        if previous is None or (confirmed, warning.issue_id) < (previous.confirmed_at, previous.issue_id):
            episodes[warning.episode_id] = warning
    matches, false_episodes, unverified_episodes = [], [], []
    matched = set()
    for warning in sorted(episodes.values(), key=lambda item: (item.confirmed_at, item.episode_id)):
        if warning.issue_id not in verified_issue_ids:
            unverified_episodes.append(warning.episode_id)
            continue
        event = next(((key, time) for key, time in ordered_onsets if key not in matched
                      and warning.confirmed_at < time <= warning.horizon_end), None)
        if event is None:
            false_episodes.append(warning.episode_id)
            continue
        key, time = event
        matched.add(key)
        matches.append({"episode_id": warning.episode_id, "event_id": key,
                        "lead_hours": (time - warning.confirmed_at).total_seconds() / 3600})
    return {
        "eligible_issue_count": len(eligible_issue_ids), "distinct_onsets": len(unique_onsets),
        "detected_onsets": len(matches), "missed_onsets": len(unique_onsets) - len(matches),
        "warning_count": len(episodes), "false_warning_count": len(false_episodes),
        "unverifiable_warning_count": len(unverified_episodes),
        "covered_quiet_days": covered_quiet_days,
        "false_warnings_per_covered_quiet_day": len(false_episodes) / covered_quiet_days
        if covered_quiet_days else None,
        "median_lead_hours": median(row["lead_hours"] for row in matches) if matches else None,
        "matches": matches, "false_episode_ids": false_episodes,
        "missed_event_ids": sorted(unique_onsets.keys() - matched),
    }
