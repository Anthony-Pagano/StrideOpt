import json, pytest
from collections import Counter
from datetime import date
from importlib.resources import files
from optimiser.catalogue.placeholder import build_catalogue_v1
from optimiser.catalogue.schema import load_catalogue
from optimiser.config.loader import load_config
from optimiser.search.problem import SearchProblem
from toy_fixtures import MODEL

CAT = load_catalogue()

def test_shape_of_v1():
    assert len(CAT.workouts) == 41 and CAT.workouts[0].id == "rest"
    assert Counter(w.sport for w in CAT.workouts) == {"bike": 15, "run": 13, "swim": 9, "brick": 3, "rest": 1}
    assert (CAT.version, CAT.provenance.status) == ("v1", "assumption")

def test_checked_in_file_is_exactly_what_the_formula_produces():
    built = build_catalogue_v1(load_config())
    text = files("optimiser.catalogue").joinpath("catalogue_v1.json").read_text()
    assert text == json.dumps(built.model_dump(mode="json", exclude_none=True), indent=1) + "\n"

def test_every_workout_fills_its_duration_exactly():
    for w in CAT.workouts:
        assert sum(s.repeats * (s.duration_s + s.recovery_s) for s in w.segments) == w.total_duration_min * 60, w.id

@pytest.mark.parametrize("wid, stim, load", [
    ("rest",              (0, 0, 0),          (0, 0, 0)),
    ("bike_easy_60",      (0, 36.0, 0),       (36.0, 36.0, 3.6)),
    ("run_threshold_60",  (0, 0, 66.2),       (66.2, 86.1, 6.6)),
    ("swim_threshold_45", (56.6, 0, 0),       (56.6, 11.3, 56.6)),
    ("brick_90",          (0, 56.25, 36.125), (92.4, 103.2, 9.2)),
])
def test_placeholder_numbers_hand_checked(wid, stim, load):
    w = CAT.by_id(wid)
    assert (w.stimulus.swim, w.stimulus.bike, w.stimulus.run) == pytest.approx(stim, abs=0.08)      # values are rounded to 0.1
    assert (w.fatigue_load.overall, w.fatigue_load.legs, w.fatigue_load.upper) == pytest.approx(load, abs=0.08)

def test_sports_in_scope():
    assert len(CAT.for_sports(("swim", "bike", "run"))) == 41
    assert len(CAT.for_sports(("run",))) == 14
    assert len(CAT.for_sports(("bike", "run"))) == 32

def test_catalogue_workouts_fit_the_search_problem():
    p = SearchProblem(model=MODEL, workouts=CAT.for_sports(("swim", "bike", "run")), start_date=date(2027, 1, 4),
                      num_days=7, ceiling_minutes=600, goal_seconds=1.0, initial_state=(0, 0))
    assert len(p.workouts) == 41
