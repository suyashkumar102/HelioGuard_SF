"""Deterministic E09 perturbations of preserved GOES captures."""

from collections.abc import Iterable
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .records import UtcTime
from .snapshots import InputSnapshot, build_snapshot
from .xrs import Band, MINUTE, Observation


class Scenario(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str = Field(min_length=1)
    kind: Literal["drop", "delay", "switch"]
    start_at_utc: UtcTime
    end_at_utc: UtcTime
    band: Band | None = None
    delay_minutes: int | None = Field(default=None, gt=0)
    donor_source: tuple[str, str] | None = None

    @model_validator(mode="after")
    def validate_parameters(self) -> "Scenario":
        if self.start_at_utc >= self.end_at_utc:
            raise ValueError("Perturbation requires a nonempty interval")
        if (self.kind == "delay") != (self.delay_minutes is not None):
            raise ValueError("Delay scenarios require a duration")
        if (self.kind == "switch") != (self.donor_source is not None) or (self.kind == "switch" and self.band):
            raise ValueError("Switch scenarios require an explicit donor source and both bands")
        return self

    def matches(self, row: Observation) -> bool:
        return (self.start_at_utc <= row.sample_at_utc < self.end_at_utc
                and (self.band is None or row.band == self.band))


def apply_scenario(snapshot: InputSnapshot, scenario: Scenario, *, donor: Iterable[Observation] = ()) -> InputSnapshot:
    observations = [row for row in snapshot.observations if not scenario.matches(row)]
    if scenario.kind == "delay":
        delay = scenario.delay_minutes * MINUTE
        observations.extend(row.model_copy(update={"available_at_utc": row.available_at_utc + delay})
                            for row in snapshot.observations if scenario.matches(row))
    elif scenario.kind == "switch":
        replacement = [row for row in donor if scenario.matches(row)
                       and (row.product_id, row.satellite_id) == scenario.donor_source]
        if not replacement:
            raise ValueError("No captured donor rows match the switch interval")
        observations.extend(replacement)
    return build_snapshot(observations, source_manifest_id=f"{snapshot.snapshot_id}/e09/{scenario.name}",
                          events=snapshot.events, event_history_window=snapshot.event_history_window,
                          empty_availability_basis=snapshot.availability_basis)
