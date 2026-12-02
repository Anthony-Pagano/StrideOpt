"""Athlete profile: what the athlete enters at onboarding."""

from __future__ import annotations

import math
from datetime import date

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from optimiser.events.types import AGE_GROUPS, GENDERS

_STRICT = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)


class BikeBenchmarks(BaseModel):
    model_config = _STRICT

    ftp_watts: float | None = Field(default=None, gt=0)
    twenty_min_power_watts: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def _need_one(self) -> BikeBenchmarks:
        if self.ftp_watts is None and self.twenty_min_power_watts is None:
            raise ValueError("bike benchmarks need ftp_watts or twenty_min_power_watts")
        return self


class RunBenchmarks(BaseModel):
    model_config = _STRICT

    five_k_seconds: float | None = Field(default=None, gt=0)
    ten_k_seconds: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def _need_one(self) -> RunBenchmarks:
        if self.five_k_seconds is None and self.ten_k_seconds is None:
            raise ValueError("run benchmarks need five_k_seconds or ten_k_seconds")
        return self


class SwimBenchmarks(BaseModel):
    model_config = _STRICT

    css_400_seconds: float = Field(gt=0)
    css_200_seconds: float = Field(gt=0)

    @model_validator(mode="after")
    def _order(self) -> SwimBenchmarks:
        if self.css_400_seconds < 2 * self.css_200_seconds:
            raise ValueError("css_400_seconds must be at least twice css_200_seconds "
                             "(a 400 m cannot be swum at a faster pace than a 200 m)")
        return self


class Benchmarks(BaseModel):
    model_config = _STRICT

    bike: BikeBenchmarks | None = None
    run: RunBenchmarks | None = None
    swim: SwimBenchmarks | None = None


class RecentWeeklyHours(BaseModel):
    model_config = _STRICT

    swim: float = Field(ge=0)
    bike: float = Field(ge=0)
    run: float = Field(ge=0)


class Profile(BaseModel):
    model_config = _STRICT

    goal_event_id: str
    goal_time_seconds: float = Field(gt=0)
    block_start_date: date
    race_date: date
    weekly_hours_ceiling: float = Field(gt=0)
    gender: str
    age_group: str
    benchmarks: Benchmarks
    recent_weekly_hours: RecentWeeklyHours

    @field_validator("gender")
    @classmethod
    def _gender(cls, v: str) -> str:
        if v not in GENDERS:
            raise ValueError(f"gender {v!r} not in {GENDERS}")
        return v

    @field_validator("age_group")
    @classmethod
    def _age_group(cls, v: str) -> str:
        if v not in AGE_GROUPS:
            raise ValueError(f"age_group {v!r} not in {AGE_GROUPS}")
        return v

    @model_validator(mode="after")
    def _dates(self) -> Profile:
        if self.race_date <= self.block_start_date:
            raise ValueError("race_date must be after block_start_date")
        return self

    @property
    def num_days(self) -> int:
        return (self.race_date - self.block_start_date).days

    @property
    def ceiling_minutes(self) -> int:
        return math.floor(round(self.weekly_hours_ceiling * 60, 6))
