import json, pytest
from types import SimpleNamespace
from datetime import date, timedelta
from pathlib import Path
from sqlalchemy.orm import Session
import optimiser.planning.plan as plan_module
import optimiser.search.two_runs as engine_module     # where the eps searches are called from
from optimiser.catalogue.schema import Catalogue, load_catalogue
from optimiser.config.loader import ConfigError
from optimiser.events.db import SYNTHETIC_SOURCE, open_db, upsert_event, write_distribution
from optimiser.events.types import Stratum
from optimiser.model.physio_v1 import PhysioModelV1
from optimiser.planning.plan import build_problem, field_used, make_plan, replay
from optimiser.planning.result import FieldUsed, PlanResult
from optimiser.profile.prepare import prepare_inputs
from optimiser.profile.schema import Profile
from optimiser.search.batch import EpsTooFine
from optimiser.search.problem import NoFeasibleSchedule
from data_fixtures import linear_quantiles
from physio_fixtures import fixture_db_path, physio_config

EXAMPLE = json.loads((Path(__file__).parents[2] / "cli" / "examples" / "profile_703.json").read_text())
CAT = load_catalogue()
SMALL = Catalogue(version="small", provenance=CAT.provenance,
                  workouts=tuple(CAT.by_id(i) for i in ("rest", "bike_easy_60", "run_easy_45", "bike_threshold_60")))

def plan(days, catalogue=CAT, start="2027-01-04", **kwargs):
    race = (date.fromisoformat(start) + timedelta(days=days)).isoformat()
    profile = Profile.model_validate(EXAMPLE | {"block_start_date": start, "race_date": race} | kwargs.pop("profile", {}))
    with Session(open_db(fixture_db_path(), create=False)) as s:
        return make_plan(profile, s, physio_config(), catalogue, **kwargs)

def test_exact_plan_on_a_tiny_problem_matches_the_prototype():
    r = plan(4, SMALL, mode="exact")
    # The example athlete trains 1.5 / 4 / 2.5 h a week against a 70.3 reference of 2 / 5 / 3: it now starts slower, and
    # bike fitness also cuts the run's carry-over, so one ride beats four rest days
    # (was all rest: 19596.5068 s, cost 0.44131, miss 1596.5068; that schedule now predicts 19943.30 s).
    # With the week rules (spec §7.2.1) the four days before a Friday race are the race step, whose minimum of
    # 0.40 x 8 h x 4/7 = 110 min is two of this catalogue's rides (120 min); the pick takes the fastest plan
    # (pick_tolerance 0, decision TL-10): a threshold ride, then an easy one. With the 1 % pick (TL-8) it was the
    # cheapest plan within 1 % of the fastest: two easy rides on the last two days, 19961.7562 s, cost 0.515358.
    # Before the rules: bike_threshold_60 then three rest days, 19934.6118 s, cost 0.606186.
    assert [d.workout_id for d in r.days] == ["bike_threshold_60", "bike_easy_60", "rest", "rest"]
    assert (r.qualified, r.goal_seconds) == (False, 18000)
    assert r.predicted_finish_seconds == pytest.approx(19935.3837, abs=1e-3)
    assert r.total_fatigue_cost == pytest.approx(0.688853, abs=1e-5)
    assert r.miss_seconds == pytest.approx(1935.3837, abs=1e-3)
    assert (r.search_meta.mode, r.search_meta.eps_scale, r.search_meta.retries, r.search_meta.layers) == ("exact", None, 0, 4)

def test_plan_shape_for_a_full_week():
    r = plan(7, eps_scale=2.0)
    assert [d.date for d in r.days] == [date(2027, 1, 4) + timedelta(days=i) for i in range(7)]
    assert sum(d.workout_id != "rest" for d in r.days) >= 1                      # a full week needs a session
    assert r.weekly_summary[0].week_start == date(2027, 1, 4) and r.weekly_summary[0].ceiling_minutes == 600
    assert r.weekly_summary[0].minutes_used == sum(d.duration_min for d in r.days) <= 600
    assert list(r.predicted_splits) == ["swim", "t1", "bike", "t2", "run"]
    assert sum(r.predicted_splits.values()) == pytest.approx(r.predicted_finish_seconds)
    assert r.qualified == (r.predicted_finish_seconds <= r.goal_seconds)
    assert r.baseline_finish_seconds == pytest.approx(19413.65, abs=0.5)   # was 19156.46: 1.5 / 4 / 2.5 h vs a 2 / 5 / 3 reference
    assert (r.search_meta.mode, r.search_meta.eps_scale, r.search_meta.retries) == ("eps", 2.0, 0)

def test_days_carry_names_and_absolute_targets():
    r = plan(7, eps_scale=2.0)
    for d in r.days:
        w = CAT.by_id(d.workout_id)
        assert (d.name, d.sport, d.duration_min) == (w.name, w.sport, w.total_duration_min)
        assert len(d.segments_absolute) == len(w.segments)
    session = next(d for d in r.days if d.workout_id != "rest")
    assert session.segments_absolute[0].target.endswith(("W", "/km", "/100m"))

def test_provenance_lists_every_parameter_and_the_catalogue():
    r = plan(1, SMALL, mode="exact")
    names = [p.parameter for p in r.model_provenance]
    assert names[:-1] == [p.name for p in physio_config().provenance()] and names[-1] == "catalogue"
    # 8 week-rule parameters (spec §7.2.1) took the count from 35 to 43
    assert len(names) == 43 and all(p.status in ("decision", "assumption", "evidence") for p in r.model_provenance)
    assert r.model_provenance[-1].value == "small"

def test_one_day_block():
    r = plan(1, SMALL, mode="exact")
    assert len(r.days) == 1 and len(r.weekly_summary) == 1

def test_athlete_with_no_recent_training_still_gets_a_plan():
    r = plan(3, SMALL, mode="exact", profile={"recent_weekly_hours": {"swim": 0, "bike": 0, "run": 0}})
    assert len(r.days) == 3 and r.total_fatigue_cost >= 0

def test_marathon_plan_has_one_split():
    r = plan(3, mode="eps", eps_scale=2.0, profile={"goal_event_id": "synthetic-marathon", "goal_time_seconds": 13000})
    assert list(r.predicted_splits) == ["run"] and {d.sport for d in r.days} <= {"rest", "run"}

def test_eps_mode_retries_with_a_finer_eps(monkeypatch):
    real, scales = engine_module.solve_batch, []
    def flaky(problem, eps, progress=None, keep="cheapest"):
        if keep == "cheapest":
            scales.append(eps.fitness[0][2])
        if len(scales) == 1:                                 # both runs of the first attempt are refused
            raise NoFeasibleSchedule("merged away")
        return real(problem, eps, progress, keep=keep)
    monkeypatch.setattr(engine_module, "solve_batch", flaky)
    r = plan(3, SMALL, eps_scale=2.0)
    assert (r.search_meta.retries, r.search_meta.eps_scale) == (1, 1.0)
    assert scales[1] == pytest.approx(scales[0] / 2)

def test_eps_mode_gives_up_after_the_configured_retries(monkeypatch):
    calls = []
    def never(problem, eps, progress=None, keep="cheapest"):
        calls.append(keep)
        raise NoFeasibleSchedule("still nothing")
    monkeypatch.setattr(engine_module, "solve_batch", never)
    with pytest.raises(NoFeasibleSchedule, match="still nothing"):
        plan(3, SMALL)
    assert calls == (["cheapest", "fittest"] * 3)             # the first attempt + search_eps_retries (2), two runs each

def test_eps_mode_does_not_retry_when_no_eps_can_help(monkeypatch):
    # a session cap that refuses every workout does not depend on the state: no finer eps changes it (TL-14)
    calls = []
    def capped(problem, eps, progress=None, keep="cheapest"):
        calls.append(1)
        raise NoFeasibleSchedule("the late long-session cap", "session_cap")
    monkeypatch.setattr(engine_module, "solve_batch", capped)
    with pytest.raises(NoFeasibleSchedule, match="long-session cap"):
        plan(3, SMALL)
    assert len(calls) == 1

@pytest.mark.parametrize("first_week, attempts", [(True, 1), (False, 3)])
def test_eps_mode_does_not_retry_a_first_week_one_session_error(monkeypatch, first_week, attempts):
    # in the block's first week every mode has only the partial plan that rests from the start, so a finer eps cannot
    # change the one-session rule's refusal there (review M1); in a later week it can, so the retries stay
    calls = []
    def empty(problem, eps, progress=None, keep="cheapest"):
        calls.append(keep)
        raise NoFeasibleSchedule("the one-session rule", "one_session", first_week)
    monkeypatch.setattr(engine_module, "solve_batch", empty)
    with pytest.raises(NoFeasibleSchedule, match="one-session rule"):
        plan(3, SMALL)
    assert len(calls) == attempts * (1 if first_week else 2)       # a refused first run tries the fittest

def test_the_search_marks_a_first_week_error_and_it_survives_pickling():
    # a ceiling below every session over a full first week: both eps searches mark the error as the first week's
    import pickle
    from optimiser.search.batch import solve_batch
    from optimiser.search.dp import solve
    from optimiser.search.problem import SearchProblem
    from physio_fixtures import physio_inputs
    inputs = physio_inputs()
    model = PhysioModelV1(inputs, physio_config())
    p = SearchProblem(model=model, workouts=inputs.workouts, start_date=inputs.profile.block_start_date, num_days=7,
                      ceiling_minutes=0, goal_seconds=inputs.profile.goal_time_seconds,
                      initial_state=model.initial_state())
    for search in (lambda: solve(p, "eps", model.default_eps(2.0)), lambda: solve_batch(p, model.default_eps(2.0))):
        with pytest.raises(NoFeasibleSchedule) as raised:
            search()
        copy = pickle.loads(pickle.dumps(raised.value))
        assert (copy.rule, copy.first_week, copy.state_free, str(copy)) == (
            "one_session", True, True, str(raised.value))

def test_eps_mode_does_not_retry_a_state_free_refusal(monkeypatch):
    # the searches' check before the first day marks its refusal state-free, whatever the rule (TL-16)
    calls = []
    def refused(problem, eps, progress=None, keep="cheapest"):
        calls.append(1)
        raise NoFeasibleSchedule("the weekly minimum", "minimum", False, state_free=True)
    monkeypatch.setattr(engine_module, "solve_batch", refused)
    with pytest.raises(NoFeasibleSchedule, match="weekly minimum"):
        plan(3, SMALL)
    assert len(calls) == 1

def test_batch_and_reference_search_give_the_same_plan(monkeypatch):
    slow = plan(7, eps_scale=2.0, use_batch=False)
    seen = _engine_spy(monkeypatch)
    fast = plan(7, eps_scale=2.0)
    assert seen == ["batch"]                                 # the batch path ran, and only it
    assert [d.workout_id for d in fast.days] == [d.workout_id for d in slow.days]
    assert fast.predicted_finish_seconds == pytest.approx(slow.predicted_finish_seconds, rel=1e-12)
    assert fast.total_fatigue_cost == pytest.approx(slow.total_fatigue_cost, rel=1e-9)
    assert fast.search_meta.max_labels == slow.search_meta.max_labels

def test_exact_mode_never_uses_the_batch_search(monkeypatch):
    monkeypatch.setattr(engine_module, "solve_batch", lambda *a, **k: pytest.fail("batch search used in exact mode"))
    assert len(plan(2, SMALL, mode="exact").days) == 2

def test_use_batch_false_uses_the_reference_search(monkeypatch):
    monkeypatch.setattr(engine_module, "solve_batch", lambda *a, **k: pytest.fail("batch search used"))
    assert len(plan(3, SMALL, eps_scale=2.0, use_batch=False).days) == 3

def test_replay_mismatch_is_refused(monkeypatch):
    import dataclasses
    real = plan_module.solve
    monkeypatch.setattr(plan_module, "solve",
                        lambda *a, **k: dataclasses.replace(real(*a, **k), total_cost=123.0))
    with pytest.raises(RuntimeError, match="123"):
        plan(2, SMALL, mode="exact")

def test_progress_is_passed_through():
    seen = []
    plan(3, SMALL, mode="exact", progress=lambda done, total: seen.append((done, total)))
    assert seen == [(1, 3), (2, 3), (3, 3)]

@pytest.mark.parametrize("value", ["2", -1, 2.5, True, float("inf"), None])
def test_search_eps_retries_must_be_a_non_negative_integer(value):
    profile = Profile.model_validate(EXAMPLE | {"block_start_date": "2027-01-04", "race_date": "2027-01-06"})
    with Session(open_db(fixture_db_path(), create=False)) as s:
        with pytest.raises(ConfigError, match="search_eps_retries"):
            make_plan(profile, s, physio_config(search_eps_retries=value), SMALL)

def test_provenance_values_are_copies():
    cfg = physio_config()
    profile = Profile.model_validate(EXAMPLE | {"block_start_date": "2027-01-04", "race_date": "2027-01-05"})
    with Session(open_db(fixture_db_path(), create=False)) as s:
        r = make_plan(profile, s, cfg, SMALL, mode="exact")
    entry = next(p for p in r.model_provenance if p.parameter == "transfer")
    entry.value["bike"]["run"] = 99
    assert cfg.value("transfer")["bike"]["run"] == 0.25

def test_result_dumps_to_json():
    r = plan(2, SMALL, mode="exact")
    data = json.loads(json.dumps(r.model_dump(mode="json")))
    assert data["days"][0]["date"] == "2027-01-04" and data["search_meta"]["mode"] == "exact"

@pytest.mark.parametrize("event_id, pooled", [("synthetic-703", False), ("ironman_70_3", True)])
def test_plan_records_the_field_it_was_computed_against(event_id, pooled):
    r = plan(1, SMALL, mode="exact", profile={"goal_event_id": event_id})
    # The fixture's race has its own curve; the generic race uses the type's pooled curve, which
    # holds the type's one synthetic race.
    assert r.field == FieldUsed(source=SYNTHETIC_SOURCE, synthetic=True, pooled=pooled, races=1, years="2025")

def test_field_counts_the_races_of_a_real_pooled_curve():
    dists = SimpleNamespace(source="Archive A; Archive B", pooled=True, years="2019,2020",
                            event_type=SimpleNamespace(name="marathon"))
    with Session(open_db(":memory:")) as s:
        upsert_event(s, id="m1", name="City Marathon", event_type="marathon")
        upsert_event(s, id="m2", name="Town Marathon", event_type="marathon")
        for event_id in ("m1", "m2", None):
            write_distribution(s, event_id=event_id, event_type="marathon", segment="total",
                               stratum=Stratum("M", "30-34"), quantiles=linear_quantiles(9000, 19000), n=300,
                               n_non_finishers=0, source="Archive A", years="2019")
        assert field_used(s, dists) == FieldUsed(source="Archive A; Archive B", synthetic=False, pooled=True,
                                                 races=2, years="2019,2020")
        own = SimpleNamespace(source=f"Archive A; {SYNTHETIC_SOURCE}", pooled=False, years="2025",
                              event_type=SimpleNamespace(name="marathon"))
        assert field_used(s, own) == FieldUsed(source=own.source, synthetic=True, pooled=False, races=1,
                                               years="2025")

def test_a_result_stored_before_the_field_was_recorded_still_loads():
    r = plan(2, SMALL, mode="exact")
    old = r.model_dump(mode="json")
    del old["field"]                                                             # the shape stored before this change
    loaded = PlanResult.model_validate_json(json.dumps(old))
    assert loaded.field is None
    assert loaded.model_dump(exclude={"field"}) == r.model_dump(exclude={"field"})

def test_a_goal_already_met_gives_the_cheapest_plan_and_no_miss():
    r = plan(3, SMALL, mode="exact", profile={"goal_time_seconds": 25000})
    assert (r.qualified, r.miss_seconds) == (True, None)
    # the cheapest plan that meets the race step's minimum (0.40 x 8 h x 3/7 = 82 min, so 90); all rest before the
    # week rules
    assert [d.workout_id for d in r.days] == ["rest", "run_easy_45", "run_easy_45"]

@pytest.mark.parametrize("kwargs", [{"mode": "fast"}, {"eps_scale": 0}, {"eps_scale": float("nan")}])
def test_bad_options_are_rejected(kwargs):
    with pytest.raises(ValueError):
        plan(2, SMALL, **kwargs)

def test_replay_refuses_unknown_and_infeasible_schedules():
    profile = Profile.model_validate(EXAMPLE | {"block_start_date": "2027-01-04", "race_date": "2027-01-06"})
    with Session(open_db(fixture_db_path(), create=False)) as s:
        inputs = prepare_inputs(profile, s, physio_config(), CAT)
    model = PhysioModelV1(inputs, physio_config())
    problem = build_problem(inputs, model, physio_config())
    with pytest.raises(ValueError, match="nope"):
        replay(model, problem, ("rest", "nope"))
    with pytest.raises(ValueError, match="bike_long_240"):          # beyond this athlete's tolerance on day 1
        replay(model, problem, ("bike_long_240", "rest"))

def test_athlete_who_starts_above_the_fatigue_caps_is_told_to_rest():
    heavy = {"recent_weekly_hours": {"swim": 6, "bike": 14, "run": 8}}
    profile = Profile.model_validate(EXAMPLE | {"block_start_date": "2027-01-04", "race_date": "2027-01-07"} | heavy)
    with Session(open_db(fixture_db_path(), create=False)) as s:
        model = PhysioModelV1(prepare_inputs(profile, s, physio_config(), CAT), physio_config())
    assert model.initial_state()[3] > 900                          # overall fatigue starts above its cap
    r = plan(3, SMALL, mode="exact", profile=heavy)
    assert r.days[0].workout_id == "rest" and len(r.days) == 3
    # the race step's minimum (0.40 x 28 h x 3/7, capped at 3/7 of the 10-hour ceiling and at what three of this
    # catalogue's sessions make: 180 min) is lowered to what the athlete can train from the starting state, which
    # forces two days of rest: one 60-minute ride (decision TL-9; before that lowering there was no plan)
    assert [d.workout_id for d in r.days] == ["rest", "rest", "bike_easy_60"]

def _engine_spy(monkeypatch, fail_first_batch=False):
    """Record which search ran each attempt's first run ("batch", "batch refused", "reference")."""
    real_batch, real_solve, seen = engine_module.solve_batch, engine_module.solve, []
    failing = []
    def batch(problem, eps, progress=None, keep="cheapest"):
        if keep == "cheapest":
            failing.clear()
            if fail_first_batch and not seen:
                failing.append(1)
        if failing:                                          # both runs of the first attempt are refused
            if keep == "cheapest":
                seen.append("batch")
            raise NoFeasibleSchedule("merged away")
        try:
            result = real_batch(problem, eps, progress, keep=keep)
        except EpsTooFine:
            if keep == "cheapest":
                seen.append("batch refused")
            raise
        if keep == "cheapest":
            seen.append("batch")
        return result
    def reference(problem, mode, eps=None, progress=None, keep="cheapest"):
        if keep == "cheapest":
            seen.append("reference")
        return real_solve(problem, mode, eps, progress, keep=keep)
    monkeypatch.setattr(engine_module, "solve_batch", batch)
    monkeypatch.setattr(engine_module, "solve", reference)
    return seen

@pytest.mark.parametrize("scale", [0.009, 0.005])     # beyond the group key (0.009) and the box index (0.005)
def test_an_eps_too_fine_for_the_batch_search_falls_back_to_the_reference(monkeypatch, scale):
    slow = plan(3, SMALL, eps_scale=scale, use_batch=False)
    seen = _engine_spy(monkeypatch)
    fast = plan(3, SMALL, eps_scale=scale)
    assert seen == ["batch refused", "reference"]
    assert fast.model_dump() == slow.model_dump() | {"search_meta": fast.search_meta.model_dump()}
    assert fast.search_meta.model_dump(exclude={"runtime_s"}) == slow.search_meta.model_dump(exclude={"runtime_s"})

def test_a_retry_that_crosses_the_batch_limit_completes(monkeypatch):
    seen = _engine_spy(monkeypatch, fail_first_batch=True)
    r = plan(3, SMALL, eps_scale=0.02)                     # 0.02 fits the group key, 0.01 does not
    assert seen == ["batch", "batch refused", "reference"]
    assert (r.search_meta.retries, r.search_meta.eps_scale) == (1, 0.01) and len(r.days) == 3

def test_an_unrelated_value_error_from_the_batch_search_propagates(monkeypatch):
    def broken(problem, eps, progress=None, keep="cheapest"):
        raise ValueError("something else")
    monkeypatch.setattr(engine_module, "solve_batch", broken)
    monkeypatch.setattr(plan_module, "solve", lambda *a, **k: pytest.fail("reference search used"))
    with pytest.raises(ValueError, match="something else"):
        plan(3, SMALL, eps_scale=2.0)

def test_eps_too_fine_is_a_value_error():
    assert issubclass(EpsTooFine, ValueError)

def _replay_with(monkeypatch, **offsets):
    import dataclasses
    real = plan_module.solve
    def shifted(*a, **k):
        r = real(*a, **k)
        return dataclasses.replace(r, **{f: getattr(r, f) + d(getattr(r, f)) for f, d in offsets.items()})
    monkeypatch.setattr(plan_module, "solve", shifted)
    return plan(2, SMALL, mode="exact")

def _tolerance(x):
    return max(plan_module._REPLAY_REL_TOLERANCE * abs(x), plan_module._REPLAY_ABS_TOLERANCE)

@pytest.mark.parametrize("field", ["predicted_seconds", "total_cost"])   # relative tolerance, then absolute
def test_replay_tolerance_boundary(monkeypatch, field):
    _replay_with(monkeypatch, **{field: lambda x: 0.9 * _tolerance(x)})
    with pytest.raises(RuntimeError, match="replay disagrees"):
        _replay_with(monkeypatch, **{field: lambda x: 1.1 * _tolerance(x)})

def test_search_summary_reports_the_runs():
    r = plan(21)
    assert r.search_meta.kept in ("fittest", "cheapest") and r.search_meta.runs in (1, 2)
    old = r.model_dump(mode="json")
    for name in ("kept", "runs", "second_run_cut"):
        del old["search_meta"][name]                                   # the shape stored before the second run
    loaded = PlanResult.model_validate_json(json.dumps(old))
    assert (loaded.search_meta.kept, loaded.search_meta.runs, loaded.search_meta.second_run_cut) == (None, 1, False)
