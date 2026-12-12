"""Render forecast evidence selected by a plan without accepting generated claims."""

from .read import envelope


QUESTIONS = {
    "drivers": "The signed contributions describe the raw model score before calibration.",
    "baseline": "XRS persistence estimates the probability from whether the preceding 24-hour peak reached M1.0.",
    "quality": "The archive receipt time is reconstructed as four minutes after each observation minute closes.",
    "outcome": "Outcome evidence is withheld until the server makes it available at the replay cursor.",
}
HISTORICAL = "Retrospective research forecast."


def _percent(value):
    return f"{value:.2%}" if value is not None else "Unavailable"


def briefing(case: dict, intent: str, proposed=None):
    """Render only trusted case data. A proposed plan can choose presentation order."""
    forecast = case["forecast"]
    facts = {}
    if intent == "drivers":
        facts["forecast_probability"] = f"HelioGuard {_percent(forecast['probability'])}"
        for index, driver in enumerate((forecast.get("explanation") or {}).get("contributions", [])):
            facts[f"driver_{index}"] = f"{driver['feature_group']} {driver['value']:+.3f}"
    elif intent == "baseline":
        facts["forecast_probability"] = f"HelioGuard {_percent(forecast['probability'])}"
        facts["persistence"] = f"XRS persistence {_percent(case['persistence_probability'])}"
    elif intent == "quality":
        facts["input_cutoff"] = f"Issue input cutoff {forecast['input_cutoff_utc']}"
        facts["visible_count"] = f"Pinned observation records {len(case['observations'])}"
    elif intent == "outcome" and case["result"]:
        event = case["result"]["event"]
        facts["verified_flare"] = f"Verified {event['reported_class']} flare at {event['onset_at_utc']}"
    caveats = {"retrospective": HISTORICAL}
    if intent != "outcome" or not facts:
        caveats[intent] = QUESTIONS[intent]

    required = set(facts)
    if intent == "drivers" and "driver_0" in facts:
        required = {"forecast_probability", "driver_0"}
    good = isinstance(proposed, dict) and set(proposed) == {"template_id", "ordered_fact_ids", "caveat_ids"}
    if good:
        chosen, warnings = proposed["ordered_fact_ids"], proposed["caveat_ids"]
        good = (proposed["template_id"] == intent and isinstance(chosen, list) and isinstance(warnings, list)
                and len(chosen) <= len(facts) and len(warnings) == len(caveats)
                and all(isinstance(value, str) for value in chosen + warnings)
                and len(set(chosen)) == len(chosen) and required <= set(chosen) <= facts.keys()
                and set(warnings) == caveats.keys())
    plan = proposed if good else {"template_id": intent, "ordered_fact_ids": list(facts), "caveat_ids": list(caveats)}
    return envelope(
        forecast_id=forecast["forecast_id"], intent=intent, source="validated_plan" if good else "local_rules",
        plan=plan, facts=[facts[key] for key in plan["ordered_fact_ids"]],
        caveats=[caveats[key] for key in plan["caveat_ids"]],
    )
