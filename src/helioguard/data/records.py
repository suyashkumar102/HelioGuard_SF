"""Shared issue and coverage clocks for the data workstream."""

from datetime import datetime, timedelta
from typing import Annotated, Literal

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from .xrs import utc


UtcTime = Annotated[AwareDatetime, AfterValidator(utc)]
TARGET_ID = "goes_m1_onset_24h"


class IssueContext(BaseModel):
    model_config = ConfigDict(frozen=True)

    issue_id: str = Field(min_length=1)
    target_id: Literal["goes_m1_onset_24h"] = TARGET_ID
    nominal_issue_at_utc: UtcTime
    issued_at_utc: UtcTime
    input_cutoff_utc: UtcTime

    @model_validator(mode="after")
    def validate_cutoff(self) -> "IssueContext":
        if self.input_cutoff_utc > self.issued_at_utc:
            raise ValueError("Input cutoff cannot follow issuance")
        return self


class CoverageWindow(BaseModel):
    model_config = ConfigDict(frozen=True)

    catalog_id: str = Field(min_length=1)
    start_at_utc: UtcTime
    end_at_utc: UtcTime
    available_at_utc: UtcTime
    state: Literal["verified", "unknown"]

    @model_validator(mode="after")
    def validate_interval(self) -> "CoverageWindow":
        if self.end_at_utc <= self.start_at_utc or self.available_at_utc < self.end_at_utc:
            raise ValueError("Coverage must have closed before evidence is available")
        return self

    def verifies(self, start: datetime, end: datetime, as_of: datetime) -> bool:
        return (self.state == "verified" and self.available_at_utc <= as_of
                and self.start_at_utc <= start < end <= self.end_at_utc)


def hourly_issues(start: datetime, stop: datetime, *, issue_lag: timedelta = timedelta()) -> tuple[IssueContext, ...]:
    """Build the full UTC research grid over [start, stop), independently of outcomes."""
    start, stop = utc(start), utc(stop)
    hour = timedelta(hours=1)
    if start >= stop or start.timestamp() % 3600 or stop.timestamp() % 3600 or issue_lag < timedelta():
        raise ValueError("Use increasing UTC hour boundaries and a nonnegative simulated issuance lag")
    return tuple(
        IssueContext(issue_id=slot.isoformat(), nominal_issue_at_utc=slot,
                     issued_at_utc=slot + issue_lag, input_cutoff_utc=slot + issue_lag)
        for step in range((stop - start) // hour) for slot in (start + step * hour,)
    )
