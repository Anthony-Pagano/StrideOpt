import dataclasses, pytest
from datetime import date
from toy_fixtures import tiny_problem
from optimiser.model.toy import ToyWorkout
from optimiser.search.problem import weekly_minutes

@pytest.mark.parametrize("change, field", [
    ({"num_days": 0}, "num_days"),
    ({"workouts": ()}, "workouts"),
    ({"workouts": tuple(ToyWorkout(f"w{i}", 15, 1, 1) for i in range(256))}, "workouts"),
    ({"workouts": (ToyWorkout("a", 15, 1, 1), ToyWorkout("a", 30, 1, 1))}, "id"),
    ({"workouts": (ToyWorkout("a", 20, 1, 1),)}, "duration_min"),
    ({"workouts": (ToyWorkout("rest", 0, 0, 0), ToyWorkout("nap", 0, 1, 0))}, "0-minute"),     # review M2
    ({"ceiling_minutes": -15}, "ceiling_minutes"),
])
def test_invalid_problem_is_rejected(change, field):
    with pytest.raises(ValueError, match=field):
        dataclasses.replace(tiny_problem(990), **change)

def test_ceiling_rounds_down_to_15_minute_units():
    assert tiny_problem(990, ceiling_minutes=50).ceiling_units == 3

def test_weekly_minutes_groups_by_calendar_week():
    p = tiny_problem(990, start=date(2026, 1, 10), num_days=3)      # Sat, Sun, Mon
    assert weekly_minutes(p, ("hard", "rest", "hard")) == [(date(2026, 1, 5), 60), (date(2026, 1, 12), 60)]
