"""Causal warning policy simulation over explicitly provided forecast issues."""

from datetime import timedelta


HOUR = timedelta(hours=1)


def simulate(issue_ids, scores, *, cut: float, confirmation: int, cooldown: int, renew: bool, parse):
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
