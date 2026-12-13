"""Classify saved probabilities and project an internal research advisory journal."""

from datetime import timedelta
from hashlib import sha256
import json

from .read import clock_key, iso_utc, parse_utc


RISK_CUTS = (.20, .35, .50, .70)
LEVELS = ("low", "moderate", "elevated", "high", "very_high")
HOUR = timedelta(hours=1)
COOLDOWN = 6 * HOUR
RULES = {
    "threshold_crossing": ("medium", "Forecast crossed the elevated band"),
    "sustained_risk": ("high", "Elevated chance sustained across two issues"),
    "rising_probability": ("medium", "Flare probability is rising"),
    "significant_change": ("medium", "Large change in flare probability"),
    "quiet_window_watch": ("medium", "Rising estimate after a quiet window"),
    "degraded_coverage": ("caution", "Forecast issued with incomplete coverage"),
    "stale_observations": ("caution", "Solar observations are too old"),
    "abstention": ("caution", "No trustworthy forecast was issued"),
    "unusual_inputs": ("caution", "Some inputs are outside typical training ranges"),
    "verified_outcome": ("info", "A settled outcome is now available"),
}


def probability(record):
    if (not record or record["availability"] == "unavailable" or record["calibration_state"] != "validated"
            or (record.get("quality") or {}).get("state") == "unavailable"):
        return None
    return record["probability"]


def same_sequence(current, prior):
    return bool(prior and current["bundle_id"] == prior["bundle_id"] and current["run_id"] == prior["run_id"]
                and parse_utc(current["nominal_issue_at_utc"]) - parse_utc(prior["nominal_issue_at_utc"]) == HOUR)


def _driver_change(record, previous):
    current = record.get("explanation") or {}
    prior = previous.get("explanation") or {}
    if current.get("scale") != "log_odds" or prior.get("scale") != "log_odds":
        return None
    before = {row["feature_group"]: row["value"] for row in prior["contributions"]}
    after = {row["feature_group"]: row["value"] for row in current["contributions"]}
    if not before or before.keys() != after.keys():
        return None
    group = max(after, key=lambda name: abs(after[name] - before[name]))
    change = after[group] - before[group]
    return {"feature_group": group, "change": round(change, 4)} if abs(change) >= .001 else None


def classify(record, previous=None, cuts=RISK_CUTS):
    p = probability(record)
    prior = probability(previous) if same_sequence(record, previous) else None
    delta = None if p is None or prior is None else round((p - prior) * 100, 6)
    index = sum(p >= cut for cut in cuts) if p is not None else None
    bounds = (0, *cuts, 1)
    return {
        "level": LEVELS[index] if index is not None else "unavailable",
        "lower": bounds[index] if index is not None else None,
        "upper": bounds[index + 1] if index is not None else None,
        "previous_probability": prior,
        "previous_issued_at_utc": previous["issued_at_utc"] if prior is not None else None,
        "change_pp": delta,
        "trend": "unavailable" if delta is None else "increasing" if delta >= 1 else "decreasing" if delta <= -1 else "stable",
        "largest_driver_change": _driver_change(record, previous) if delta is not None else None,
    }


def risk_series(records, cuts=RISK_CUTS):
    return {record["forecast_id"]: classify(record, records[i - 1] if i else None, cuts)
            for i, record in enumerate(records)}


def advisory_conditions(record, risk, cuts):
    p, prior, delta = probability(record), risk["previous_probability"], risk["change_pp"]
    conditions = {}
    if p is None:
        conditions["abstention"] = record["reason"] or "calibrated_probability_unavailable"
        if record["reason"] == "stale_observations":
            conditions["stale_observations"] = "The latest usable readings exceeded the forecast's age limit."
        return conditions
    if record["availability"] == "degraded":
        conditions["degraded_coverage"] = "The issue passed the minimum input checks with gaps in its observations."
    applicability = record.get("applicability") or {}
    unusual = applicability.get("outside_training_p01_p99", ())
    if unusual:
        conditions["unusual_inputs"] = "Outside the central 98% of fitting values: " + ", ".join(unusual)
    if prior is not None:
        if prior < cuts[1] <= p:
            conditions["threshold_crossing"] = f"The estimate crossed the {cuts[1]:.0%} research threshold."
        if prior >= cuts[1] and p >= cuts[1]:
            conditions["sustained_risk"] = f"Two adjacent hourly issues reached the {cuts[1]:.0%} research threshold."
        if abs(delta) >= 10:
            conditions["significant_change"] = f"The calibrated estimate shifted {delta:+.1f} percentage points."
        elif delta >= 5:
            conditions["rising_probability"] = f"The calibrated estimate rose {delta:.1f} percentage points."
        if delta >= 5 and applicability.get("scope") == "experimental_live":
            conditions["quiet_window_watch"] = "The estimate rose in the quiet-window model. A first active event remains uncertain."
    return conditions


def _event(record, key, kind, reason, at, risk):
    severity, title = RULES[kind]
    return {
        "event_key": key, "forecast_id": record["forecast_id"], "kind": kind, "title": title,
        "severity": severity, "issued_at_utc": at, "probability": record["probability"],
        "forecast_start_utc": record["issued_at_utc"], "forecast_end_utc": record["horizon_end_utc"],
        "risk_level": risk["level"], "reason": reason,
        "observation_quality": (record.get("quality") or {}).get("state"),
        "snapshot_id": record.get("snapshot_id"),
    }


def advisory_history(ledger, run_id, as_of, cuts):
    """Materialize reproducible research events from saved issue and outcome clocks."""
    policy = _research_policy_id(cuts)
    db = ledger.connection
    with ledger.transaction(write=True):
        db.execute("""CREATE TABLE IF NOT EXISTS research_advisories (
            run_id TEXT NOT NULL, policy TEXT NOT NULL, event_key TEXT NOT NULL,
            issued TEXT NOT NULL, payload TEXT NOT NULL, resolved TEXT,
            PRIMARY KEY (run_id, policy, event_key)
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS research_advisory_cursor (
            run_id TEXT NOT NULL, policy TEXT NOT NULL, issued TEXT NOT NULL,
            PRIMARY KEY (run_id, policy)
        )""")
        marker = db.execute("SELECT issued FROM research_advisory_cursor WHERE run_id=? AND policy=?",
                            (run_id, policy)).fetchone()
        cursor = marker["issued"] if marker else ""
        records = list(reversed(ledger.forecast_history(run_id=run_id, mode="live", cutoff=as_of, limit=168)))
        by_id = {record["forecast_id"]: record for record in records}
        risks = risk_series(records, cuts)
        active, triggered, events = {}, {}, {}
        for row in db.execute("""SELECT payload, resolved FROM research_advisories
            WHERE run_id=? AND policy=? AND (resolved IS NULL OR issued>=?)
            ORDER BY issued""", (run_id, policy, clock_key(parse_utc(cursor) - COOLDOWN) if cursor else "")):
            event = json.loads(row["payload"])
            kind = event["kind"]
            triggered[kind] = parse_utc(event["issued_at_utc"])
            if row["resolved"] is None:
                active[kind] = event["event_key"]
                events[event["event_key"]] = event
        for i, record in enumerate(records):
            stamp = parse_utc(record["issued_at_utc"])
            if clock_key(stamp) <= cursor:
                continue
            nominal = parse_utc(record["nominal_issue_at_utc"])
            adjacent = i > 0 and nominal - parse_utc(records[i - 1]["nominal_issue_at_utc"]) == HOUR
            risk = risks[record["forecast_id"]]
            conditions = advisory_conditions(record, risk, cuts)
            for kind in tuple(active):
                event = events[active[kind]]
                expiry = parse_utc(event["forecast_end_utc"])
                if kind not in conditions or not adjacent or stamp >= expiry:
                    event["resolved_at_utc"] = iso_utc(min(stamp, expiry))
                    del active[kind]
            for kind, reason in conditions.items():
                if kind in active or (kind in triggered and stamp - triggered[kind] < COOLDOWN):
                    continue
                key = record["forecast_id"] + ":" + kind
                events[key] = _event(record, key, kind, reason, record["issued_at_utc"], risk)
                active[kind], triggered[kind] = key, stamp

        for result in ledger.outcomes_at(records, as_of):
            label = result["label"]
            if label["state"] != "verified":
                continue
            key = result["forecast_id"] + ":verified:" + result["outcome_revision"]
            at = result["verified_at_utc"]
            reason = "NOAA verification found a new M-class or stronger flare." if label["y"] else "NOAA verification found no new M-class or stronger flare."
            events[key] = {**_event(by_id[result["forecast_id"]], key, "verified_outcome", reason, at, risks[result["forecast_id"]]),
                           "resolved_at_utc": at}
        for key, event in events.items():
            expiry = parse_utc(event["forecast_end_utc"])
            resolved = event.get("resolved_at_utc") or (iso_utc(expiry) if as_of >= expiry else None)
            db.execute("""INSERT INTO research_advisories VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id, policy, event_key) DO UPDATE
                SET resolved=excluded.resolved
                WHERE research_advisories.resolved IS NULL AND excluded.resolved IS NOT NULL""",
                       (run_id, policy, key, clock_key(event["issued_at_utc"]), json.dumps(event), resolved))
        if records:
            db.execute("""INSERT INTO research_advisory_cursor VALUES (?, ?, ?)
                ON CONFLICT(run_id, policy) DO UPDATE SET issued=excluded.issued
                WHERE excluded.issued > research_advisory_cursor.issued""",
                       (run_id, policy, clock_key(records[-1]["issued_at_utc"])))
        return read_advisories(ledger, run_id, as_of, cuts)


def _research_policy_id(cuts):
    return "research-v1:" + sha256(json.dumps(cuts).encode()).hexdigest()[:12]


def read_advisories(ledger, run_id, as_of, cuts):
    db = ledger.connection
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='research_advisories'").fetchone():
        return []
    rows = db.execute("""SELECT payload, resolved FROM research_advisories
        WHERE run_id=? AND policy=? AND issued <= ? ORDER BY issued DESC, event_key LIMIT 100""",
                      (run_id, _research_policy_id(cuts), clock_key(as_of))).fetchall()
    result = []
    for row in rows:
        event = json.loads(row["payload"])
        expiry = parse_utc(event["forecast_end_utc"])
        resolved = row["resolved"] or (iso_utc(expiry) if as_of >= expiry else None)
        result.append({**event, "resolved_at_utc": resolved, "status": "verified" if event["kind"] == "verified_outcome"
                       else "resolved" if resolved and parse_utc(resolved) <= as_of else "active"})
    return result
