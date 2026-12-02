import copy, json, pytest
from optimiser.catalogue.schema import Catalogue, load_catalogue

ZERO_S = {"swim": 0, "bike": 0, "run": 0}
ZERO_L = {"overall": 0, "legs": 0, "upper": 0}

def valid():
    return {"version": "test", "provenance": {"status": "assumption", "source": "test"}, "workouts": [
        {"id": "rest", "name": "Rest", "sport": "rest", "segments": [], "total_duration_min": 0,
         "stimulus": ZERO_S, "fatigue_load": ZERO_L},
        {"id": "run_easy_30", "name": "Easy run", "sport": "run", "total_duration_min": 30,
         "segments": [{"duration_s": 1800, "intensity_pct_threshold": 70}],
         "stimulus": {"swim": 0, "bike": 0, "run": 24.5}, "fatigue_load": {"overall": 24.5, "legs": 31.9, "upper": 2.5}},
        {"id": "bike_easy_60", "name": "Easy ride", "sport": "bike", "total_duration_min": 60,
         "segments": [{"duration_s": 3600, "intensity_pct_threshold": 60}],
         "stimulus": {"swim": 0, "bike": 36.0, "run": 0}, "fatigue_load": {"overall": 36.0, "legs": 36.0, "upper": 3.6}},
        {"id": "brick_60", "name": "Short brick", "sport": "brick", "total_duration_min": 60,
         "segments": [{"duration_s": 2700, "intensity_pct_threshold": 70, "sport": "bike"},
                      {"duration_s": 900, "intensity_pct_threshold": 85, "sport": "run"}],
         "stimulus": {"swim": 0, "bike": 36.8, "run": 18.1}, "fatigue_load": {"overall": 54.9, "legs": 60.3, "upper": 5.5}},
    ]}

def run_w(d): return d["workouts"][1]

def test_valid_catalogue_loads():
    c = Catalogue.model_validate(valid())
    assert [w.id for w in c.workouts] == ["rest", "run_easy_30", "bike_easy_60", "brick_60"]
    assert c.by_id("brick_60").sports == ("bike", "run") and c.by_id("rest").sports == ()
    assert c.by_id("run_easy_30").duration_min == 30
    assert c.by_id("brick_60").segment_sport(c.by_id("brick_60").segments[1]) == "run"

@pytest.mark.parametrize("change, word", [
    (lambda d: run_w(d).update(total_duration_min=20), "total_duration_min"),
    (lambda d: run_w(d).update(total_duration_min=0), "total_duration_min"),
    (lambda d: run_w(d)["segments"][0].update(distance_m=5000), "duration_s"),
    (lambda d: run_w(d)["segments"][0].pop("duration_s"), "duration_s"),
    (lambda d: d["workouts"][0].update(stimulus={"swim": 0, "bike": 0, "run": 1}), "rest"),
    (lambda d: d["workouts"][0].update(id="day_off"), "rest"),
    (lambda d: run_w(d).update(segments=[]), "segments"),
    (lambda d: run_w(d).update(total_duration_min=45), "segments"),
    (lambda d: d["workouts"][3]["segments"][0].pop("sport"), "sport"),
    (lambda d: run_w(d)["segments"][0].update(sport="bike"), "sport"),
    (lambda d: run_w(d)["stimulus"].update(bike=5), "stimulus"),
    (lambda d: run_w(d)["fatigue_load"].update(legs=-1), "legs"),
    (lambda d: run_w(d)["segments"][0].update(intensity_pct_threshold=0), "intensity_pct_threshold"),
    (lambda d: run_w(d).update(id="bike_easy_60"), "duplicate"),
    (lambda d: d["workouts"].pop(0), "rest"),
    (lambda d: d["workouts"].append(copy.deepcopy(d["workouts"][0])), "rest"),
    (lambda d: d["provenance"].update(status="guess"), "status"),
    (lambda d: run_w(d).update(colour="red"), "colour"),
])
def test_invalid_catalogue_is_rejected(change, word):
    d = valid()
    change(d)
    with pytest.raises(ValueError, match=word):
        Catalogue.model_validate(d)

def test_distance_based_segment_is_allowed_and_skips_the_sum_check():
    d = valid()
    run_w(d)["segments"] = [{"distance_m": 5000, "intensity_pct_threshold": 70}]
    assert Catalogue.model_validate(d).by_id("run_easy_30").segments[0].distance_m == 5000

def test_interval_segment_counts_work_and_recovery():
    d = valid()
    run_w(d).update(total_duration_min=45, segments=[
        {"duration_s": 900, "intensity_pct_threshold": 70},
        {"duration_s": 180, "intensity_pct_threshold": 110, "repeats": 5, "recovery_s": 120},
        {"duration_s": 300, "intensity_pct_threshold": 70}])
    assert Catalogue.model_validate(d).by_id("run_easy_30").segments[1].repeats == 5

@pytest.mark.parametrize("sports, expected", [
    (("run",), ["rest", "run_easy_30"]),
    (("bike",), ["rest", "bike_easy_60"]),
    (("swim", "bike", "run"), ["rest", "run_easy_30", "bike_easy_60", "brick_60"]),
])
def test_for_sports(sports, expected):
    assert [w.id for w in Catalogue.model_validate(valid()).for_sports(sports)] == expected

def test_load_catalogue_from_a_file(tmp_path):
    path = tmp_path / "c.json"
    path.write_text(json.dumps(valid()))
    assert load_catalogue(path).version == "test"

def test_unknown_id():
    with pytest.raises(KeyError, match="nope"):
        Catalogue.model_validate(valid()).by_id("nope")

@pytest.mark.parametrize("field, key", [("stimulus", "run"), ("fatigue_load", "legs")])
def test_infinite_numbers_are_rejected(field, key):
    d = valid()
    run_w(d)[field][key] = float("inf")
    with pytest.raises(ValueError, match=key):
        Catalogue.model_validate(d)

@pytest.mark.parametrize("change, word", [
    (lambda d: run_w(d)["stimulus"].update(run=0), "stimulus"),
    (lambda d: run_w(d)["fatigue_load"].update(overall=0), "overall"),
    (lambda d: d["workouts"][3]["stimulus"].update(run=0), "stimulus"),
    (lambda d: d["workouts"][3]["segments"][1].update(sport="bike"), "brick"),
])
def test_a_session_must_train_and_cost_something(change, word):
    d = valid()
    change(d)
    with pytest.raises(ValueError, match=word):
        Catalogue.model_validate(d)
