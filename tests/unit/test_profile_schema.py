import copy, pytest
from optimiser.profile.schema import Profile

def valid():
    return {"goal_event_id": "synthetic-703", "goal_time_seconds": 18000,
            "block_start_date": "2027-01-04", "race_date": "2027-04-25", "weekly_hours_ceiling": 10,
            "gender": "M", "age_group": "30-34",
            "benchmarks": {"bike": {"ftp_watts": 250}, "run": {"ten_k_seconds": 2700},
                           "swim": {"css_400_seconds": 440, "css_200_seconds": 210}},
            "recent_weekly_hours": {"swim": 1.5, "bike": 4, "run": 2.5}}

def test_valid_profile():
    p = Profile.model_validate(valid())
    assert (p.num_days, p.ceiling_minutes) == (111, 600)
    assert p.benchmarks.bike.ftp_watts == 250

def test_fractional_ceiling_rounds_down_to_minutes():
    d = valid(); d["weekly_hours_ceiling"] = 8.26
    assert Profile.model_validate(d).ceiling_minutes == 495

def test_benchmarks_are_optional_per_sport():
    d = valid(); d["benchmarks"] = {"bike": {"twenty_min_power_watts": 300}}
    p = Profile.model_validate(d)
    assert p.benchmarks.run is None and p.benchmarks.swim is None

def test_swim_400_at_exactly_twice_the_200_is_accepted():
    d = valid(); d["benchmarks"]["swim"] = {"css_400_seconds": 420, "css_200_seconds": 210}
    assert Profile.model_validate(d).benchmarks.swim.css_400_seconds == 420

@pytest.mark.parametrize("change, word", [
    (lambda d: d.update(race_date="2027-01-04"), "race_date"),
    (lambda d: d.update(race_date="2026-12-25"), "race_date"),
    (lambda d: d.update(goal_time_seconds=0), "goal_time_seconds"),
    (lambda d: d.update(weekly_hours_ceiling=0), "weekly_hours_ceiling"),
    (lambda d: d.update(gender="X"), "gender"),
    (lambda d: d.update(age_group="12-17"), "age_group"),
    (lambda d: d["benchmarks"].update(bike={}), "ftp_watts"),
    (lambda d: d["benchmarks"].update(bike={}), "twenty_min_power_watts"),
    (lambda d: d["benchmarks"].update(run={}), "ten_k_seconds"),
    (lambda d: d["benchmarks"].update(run={}), "five_k_seconds"),
    (lambda d: d["benchmarks"].update(swim={"css_400_seconds": 440}), "css_200_seconds"),
    (lambda d: d["benchmarks"].update(swim={"css_400_seconds": 200, "css_200_seconds": 210}), "css_400_seconds"),
    (lambda d: d["benchmarks"].update(swim={"css_400_seconds": 300, "css_200_seconds": 200}), "css_400_seconds"),
    (lambda d: d["benchmarks"]["bike"].update(ftp_watts=-5), "ftp_watts"),
    (lambda d: d["benchmarks"]["bike"].update(ftp_watts=float("nan")), "ftp_watts"),
    (lambda d: d.update(goal_time_seconds=float("inf")), "goal_time_seconds"),
    (lambda d: d["recent_weekly_hours"].update(run=-1), "run"),
    (lambda d: d.pop("recent_weekly_hours"), "recent_weekly_hours"),
    (lambda d: d.update(name="Jane"), "name"),
])
def test_invalid_profile_is_rejected(change, word):
    d = copy.deepcopy(valid())
    change(d)
    with pytest.raises(ValueError, match=word):
        Profile.model_validate(d)
