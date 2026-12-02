from datetime import date

from pydantic import BaseModel, ConfigDict, Field, model_validator

from optimiser.model.toy import ToyModel, ToyWorkout
from optimiser.search.problem import SearchProblem


class ToyModelParams(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    fitness_decay: float = Field(ge=0)
    fatigue_decay: float = Field(ge=0)
    fatigue_cap: float = Field(ge=0)
    fitness_cap: float = Field(ge=0)
    base_time_s: float
    seconds_per_fitness: float = Field(ge=0)
    race_fatigue_penalty_s: float = Field(ge=0)
    initial_fitness: float = Field(ge=0)
    initial_fatigue: float = Field(ge=0)


class ToyWorkoutParams(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    id: str
    duration_min: int
    gain: float = Field(ge=0)
    load: float = Field(ge=0)

    @model_validator(mode="after")
    def _zero_minutes_means_rest(self) -> "ToyWorkoutParams":
        # decision M1-2: only rest lasts zero minutes; a zero-minute session could never count as the week's session
        if self.duration_min == 0 and (self.gain != 0 or self.load != 0):
            raise ValueError(f"workout {self.id!r} has duration_min 0, so its gain and load must be 0")
        return self


class ToyInstance(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    model: ToyModelParams
    workouts: list[ToyWorkoutParams]
    start_date: date
    num_days: int
    ceiling_minutes: int
    goal_seconds: float

    def to_problem(self) -> SearchProblem:
        model = ToyModel(**self.model.model_dump())
        return SearchProblem(
            model=model,
            workouts=tuple(ToyWorkout(**w.model_dump()) for w in self.workouts),
            start_date=self.start_date,
            num_days=self.num_days,
            ceiling_minutes=self.ceiling_minutes,
            goal_seconds=self.goal_seconds,
            initial_state=model.initial_state(None, None),
        )
