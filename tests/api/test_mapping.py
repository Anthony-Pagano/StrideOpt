from datetime import date

from api.mapping import segment_rows, to_http_result
from api.schemas import EpsOut, FieldUsedOut
from optimiser.planning.result import (
    FieldUsed,
    PlanDay,
    PlanResult,
    ProvenanceEntry,
    SearchSummary,
    SegmentTarget,
    WeekSummary,
)

D = date(2027, 1, 4)
MIN = {"swim": 1, "bike": 2, "run": 2}


def seg(sport="run", dur=600, rec=0, rep=1, target="6:00/km", dist=None):
    return SegmentTarget(
        sport=sport, duration_s=dur, distance_m=dist, repeats=rep, recovery_s=rec, target=target
    )


def day(workout_id, name, sport, segs):
    return PlanDay(
        date=D, workout_id=workout_id, name=name, sport=sport,
        duration_min=60 if segs else 0, segments_absolute=tuple(segs),
    )


def result(days, splits=None, mode="eps", eps_scale=4.0, field=None):
    return PlanResult(
        qualified=False, predicted_finish_seconds=100.0, goal_seconds=90.0, miss_seconds=10.0,
        baseline_finish_seconds=120.0,
        predicted_splits=splits or {"run": 100.0},
        total_fatigue_cost=1.5, days=tuple(days),
        weekly_summary=(WeekSummary(week_start=D, minutes_used=60, ceiling_minutes=600),),
        model_provenance=(ProvenanceEntry(parameter="p", value=1, status="s", source="x"),),
        search_meta=SearchSummary(
            mode=mode, eps="x" if mode == "eps" else None,
            eps_scale=eps_scale if mode == "eps" else None,
            retries=2, layers=7, max_labels=9, runtime_s=1.0,
        ),
        field=field,
    )


def test_rest_day():
    out = to_http_result(result([day("rest", "Rest day", "rest", [])]), MIN)
    d = out.days[0]
    assert d.workout_id is None
    assert (d.name, d.sport, d.duration_min, d.segments_absolute) == ("Rest", "rest", 0, [])


def test_interval_workout_labels_and_recovery():
    segs = [seg(dur=900), seg(dur=360, rec=120, rep=4, target="4:10/km"), seg(dur=780)]
    rows = segment_rows(day("w1", "Threshold intervals", "run", segs))
    assert [r.label for r in rows] == ["Warm-up", "Threshold intervals", "Recovery", "Cool-down"]
    assert rows[2].duration_s == 120 and rows[2].repeats == 4 and rows[2].target == "easy"
    assert rows[0].target == "6:00/km"


def test_single_segment_uses_workout_name():
    rows = segment_rows(day("w2", "Long ride", "bike", [seg("bike", target="200 W")]))
    assert [r.label for r in rows] == ["Long ride"]


def test_brick_labels_by_sport():
    rows = segment_rows(day("b", "Brick", "brick", [seg("bike", target="200 W"), seg("run")]))
    assert [r.label for r in rows] == ["Bike", "Run"]


def test_eps_for_triathlon_and_marathon():
    tri = {"swim": 1.0, "t1": 1.0, "bike": 2.0, "t2": 1.0, "run": 3.0}
    out = to_http_result(result([], tri, eps_scale=4), MIN)
    assert out.search_meta.eps == EpsOut(swim_min=4, bike_min=8, run_min=8)
    out = to_http_result(result([], {"run": 3.0}, eps_scale=4), MIN)
    assert out.search_meta.eps == EpsOut(swim_min=None, bike_min=None, run_min=8)
    out = to_http_result(result([], tri, mode="exact"), MIN)
    assert out.search_meta.eps is None


def test_extra_fields_pass_through():
    out = to_http_result(result([], eps_scale=2), MIN)
    assert out.baseline_finish_seconds == 120.0
    assert out.search_meta.eps_scale == 2 and out.search_meta.retries == 2
    assert out.miss_seconds == 10.0
    assert out.model_provenance[0].parameter == "p"


def test_field_is_mapped_and_absent_for_an_old_result():
    field = FieldUsed(source="Archive", synthetic=False, pooled=True, races=3, years="2019,2020")
    out = to_http_result(result([], field=field), MIN)
    assert out.field == FieldUsedOut(
        source="Archive", synthetic=False, pooled=True, races=3, years="2019,2020"
    )
    old = result([]).model_dump(mode="json")
    del old["field"]                       # the shape of a result stored before the field was recorded
    out = to_http_result(PlanResult.model_validate(old), MIN)
    assert out.field is None
    assert out.model_dump(mode="json")["field"] is None
