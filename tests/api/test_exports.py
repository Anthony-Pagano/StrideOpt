import csv
import io
import warnings
from datetime import datetime, timezone

import pytest
from api_fixtures import profile_body, wait_for
from physio_fixtures import fixture_db_path

with warnings.catch_warnings():
    warnings.filterwarnings(
        "ignore", message="Using `httpx` with `starlette.testclient` is deprecated"
    )
    from fastapi.testclient import TestClient

from api.exports import segment_text, to_csv, to_ics
from api.main import create_app
from api.schemas import DayOut, EpsOut, PlanResultOut, SearchMetaOut, SegmentOut
from api.settings import Settings


def seg(label="Run", duration_s=None, distance_m=None, target="", repeats=1) -> SegmentOut:
    return SegmentOut(
        label=label, duration_s=duration_s, distance_m=distance_m, target=target, repeats=repeats
    )


def make_result(days: list[DayOut]) -> PlanResultOut:
    return PlanResultOut(
        qualified=True,
        goal_seconds=1.0,
        predicted_finish_seconds=1.0,
        miss_seconds=None,
        baseline_finish_seconds=1.0,
        predicted_splits={},
        total_fatigue_cost=0.0,
        days=days,
        weekly_summary=[],
        model_provenance=[],
        search_meta=SearchMetaOut(
            mode="eps", eps=EpsOut(swim_min=None, bike_min=None, run_min=None), eps_scale=1.0,
            retries=0, layers=0, max_labels=0, runtime_s=0.0,
        ),
    )


def day(d, sport, name, minutes, segs=(), workout_id="w") -> DayOut:
    return DayOut(
        date=d, sport=sport, workout_id=workout_id, name=name, duration_min=minutes,
        segments_absolute=list(segs),
    )


THRESHOLD = seg("Threshold intervals", 360, None, "4:10/km", 4)
RECOVERY = seg("Recovery", 120, None, "easy", 4)
WARMUP = seg("Warm-up", 900, None, "6:00/km")


def sample_result() -> PlanResultOut:
    return make_result([
        day("2027-01-04", "rest", "Rest", 0, workout_id=None),
        day("2027-01-05", "run", "Intervals", 60, [WARMUP, THRESHOLD, RECOVERY]),
        day("2027-01-06", "brick", "Bike, then run", 90,
            [seg("Bike", 3600, None, "200 W"), seg("Run off the bike", None, 400, "5:00/km")]),
    ])


def test_segment_text_examples():
    assert segment_text(THRESHOLD) == "Threshold intervals 4 × 6 min @ 4:10/km"
    assert segment_text(RECOVERY) == "Recovery 4 × 2 min easy"
    assert segment_text(WARMUP) == "Warm-up 15 min @ 6:00/km"
    assert segment_text(seg("Strides", 90, None, "3:50/km")) == "Strides 90 s @ 3:50/km"
    assert segment_text(seg("Sprint", None, 400, "3:50/km")) == "Sprint 400 m @ 3:50/km"


def test_csv_rows():
    text = to_csv(sample_result())
    assert "\r" not in text
    rows = list(csv.reader(io.StringIO(text)))
    assert rows[0] == ["date", "sport", "workout_name", "duration_min", "targets"]
    assert rows[1] == ["2027-01-04", "rest", "Rest", "0", ""]
    assert rows[2] == [
        "2027-01-05", "run", "Intervals", "60",
        "Warm-up 15 min @ 6:00/km; Threshold intervals 4 × 6 min @ 4:10/km; "
        "Recovery 4 × 2 min easy",
    ]
    tricky = to_csv(make_result([day("2027-01-05", "run", "4 × 6, hard", 30, [WARMUP])]))
    assert list(csv.reader(io.StringIO(tricky)))[1][2] == "4 × 6, hard"


def unfold(text: str) -> list[str]:
    return text.replace("\r\n ", "").split("\r\n")


def test_ics_structure():
    stamp = datetime(2027, 1, 20, 12, 30, 5, tzinfo=timezone.utc)
    text = to_ics("job1", sample_result(), stamp)
    assert text.endswith("\r\n")
    assert "\n" not in text.replace("\r\n", "")
    lines = unfold(text)[:-1]
    assert lines[:4] == [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//StrideOpt//Plan//EN", "CALSCALE:GREGORIAN"
    ]
    assert lines[-1] == "END:VCALENDAR"
    assert lines.count("BEGIN:VEVENT") == 2
    assert lines.count("END:VEVENT") == 2
    assert "UID:job1-20270105@strideopt" in lines
    assert "DTSTAMP:20270120T123005Z" in lines
    assert "DTSTART;VALUE=DATE:20270105" in lines
    assert "DTEND;VALUE=DATE:20270106" in lines
    assert "SUMMARY:Intervals" in lines
    assert not any("20270104" in line for line in lines)
    desc = next(line for line in lines if line.startswith("DESCRIPTION:"))
    parts = desc.removeprefix("DESCRIPTION:").split("\\n")
    assert parts == [segment_text(s) for s in (WARMUP, THRESHOLD, RECOVERY)]


def test_ics_escapes_and_folds():
    stamp = datetime(2027, 1, 20, tzinfo=timezone.utc)
    long_label = "×" * 60
    result = make_result([
        day("2027-01-05", "run", "Tempo, steady; a\\b", 30, [seg(long_label, 60, None, "")]),
    ])
    text = to_ics("j", result, stamp)
    raw = text.split("\r\n")[:-1]
    assert all(len(line.encode("utf-8")) <= 75 for line in raw)
    assert max(len(line.encode("utf-8")) for line in raw) >= 74  # it folded at the limit
    lines = unfold(text)[:-1]
    assert len(raw) > len(lines)
    assert "SUMMARY:Tempo\\, steady\\; a\\\\b" in lines
    desc = next(line for line in lines if line.startswith("DESCRIPTION:"))
    assert desc == "DESCRIPTION:" + long_label + " 1 min"
    # a raw line break inside a text value becomes \n
    nl = make_result([day("2027-01-05", "run", "a\nb", 30, [])])
    assert "SUMMARY:a\\nb" in unfold(to_ics("j", nl, stamp))


@pytest.fixture(scope="module")
def done_client(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("exports")
    settings = Settings(
        events_db=fixture_db_path(), jobs_db=tmp / "jobs.sqlite3", max_workers=1,
        job_timeout_s=60.0, eps_scale=8.0, cors_origins=("http://localhost:5173",),
    )
    with TestClient(create_app(settings)) as c:
        r = c.post("/api/plans", json=profile_body())
        assert r.status_code == 202, r.text
        job_id = r.json()["job_id"]
        body = wait_for(c, job_id)
        assert body["status"] == "done", body
        yield c, job_id, body["result"]["days"]


def test_export_endpoints(done_client):
    c, job_id, days = done_client
    r = c.get(f"/api/plans/{job_id}/export.csv")
    assert r.status_code == 200
    assert r.headers["content-type"] == "text/csv; charset=utf-8"
    assert r.headers["content-disposition"] == (
        f'attachment; filename="strideopt-plan-{job_id}.csv"'
    )
    rows = list(csv.reader(io.StringIO(r.text)))
    assert len(rows) == 1 + len(days)
    r = c.get(f"/api/plans/{job_id}/export.ics")
    assert r.status_code == 200
    assert r.headers["content-type"] == "text/calendar; charset=utf-8"
    assert r.headers["content-disposition"] == (
        f'attachment; filename="strideopt-plan-{job_id}.ics"'
    )
    assert r.text.startswith("BEGIN:VCALENDAR\r\n")
    assert r.text.count("BEGIN:VEVENT") == len([d for d in days if d["sport"] != "rest"])


@pytest.mark.parametrize("ext", ["csv", "ics"])
def test_export_404_and_409(done_client, ext):
    c, _, _ = done_client
    assert c.get(f"/api/plans/nope/export.{ext}").status_code == 404
    store = c.app.state.store
    queued = store.create("{}", 1.0)
    r = c.get(f"/api/plans/{queued}/export.{ext}")
    assert r.status_code == 409
    assert r.json() == {"detail": "plan is not ready: status is queued"}
    failed = store.create("{}", 1.0)
    store.finish_failed(failed, "boom", 2.0)
    r = c.get(f"/api/plans/{failed}/export.{ext}")
    assert r.status_code == 409
    assert r.json() == {"detail": "plan is not ready: status is failed"}


def without_uid_and_stamp(ics: str) -> list[str]:
    return [line for line in unfold(ics) if not line.startswith(("UID:", "DTSTAMP:"))]


def test_posted_exports_equal_the_job_exports(done_client):
    c, job_id, _ = done_client
    result = c.get(f"/api/plans/{job_id}").json()["result"]

    job_csv = c.get(f"/api/plans/{job_id}/export.csv")
    posted_csv = c.post("/api/exports/plan.csv", json=result)
    assert posted_csv.status_code == 200
    assert posted_csv.headers["content-type"] == "text/csv; charset=utf-8"
    assert posted_csv.headers["content-disposition"] == (
        'attachment; filename="strideopt-plan.csv"'
    )
    assert posted_csv.content == job_csv.content

    job_ics = c.get(f"/api/plans/{job_id}/export.ics")
    before = datetime.now(timezone.utc).replace(microsecond=0)
    posted_ics = c.post("/api/exports/plan.ics", json=result)
    after = datetime.now(timezone.utc)
    assert posted_ics.status_code == 200
    assert posted_ics.headers["content-type"] == "text/calendar; charset=utf-8"
    assert posted_ics.headers["content-disposition"] == (
        'attachment; filename="strideopt-plan.ics"'
    )
    assert without_uid_and_stamp(posted_ics.text) == without_uid_and_stamp(job_ics.text)
    stamps = {line for line in unfold(posted_ics.text) if line.startswith("DTSTAMP:")}
    assert len(stamps) == 1
    stamp = datetime.strptime(stamps.pop(), "DTSTAMP:%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    assert before <= stamp <= after


def uids(ics: str) -> list[str]:
    return [line for line in unfold(ics) if line.startswith("UID:")]


def test_posted_ics_uids_come_from_the_plan(done_client):
    c, job_id, _ = done_client
    result = c.get(f"/api/plans/{job_id}").json()["result"]
    first = uids(c.post("/api/exports/plan.ics", json=result).text)
    assert first and len(set(first)) == len(first)
    # Key order does not change the plan, so it does not change the uids.
    reordered = dict(reversed(list(result.items())))
    assert uids(c.post("/api/exports/plan.ics", json=reordered).text) == first
    changed = {**result, "goal_seconds": result["goal_seconds"] + 1}
    other = uids(c.post("/api/exports/plan.ics", json=changed).text)
    assert other and set(other).isdisjoint(first)


@pytest.mark.parametrize("ext", ["csv", "ics"])
def test_posted_export_of_a_malformed_plan_is_a_422(done_client, ext):
    c, job_id, _ = done_client
    result = c.get(f"/api/plans/{job_id}").json()["result"]
    del result["days"]
    r = c.post(f"/api/exports/plan.{ext}", json=result)
    assert r.status_code == 422
    assert isinstance(r.json()["detail"], str) and "days" in r.json()["detail"]
    r = c.post(f"/api/exports/plan.{ext}", json={**result, "days": [], "extra": 1})
    assert r.status_code == 422
    assert "extra" in r.json()["detail"]
    r = c.post(
        f"/api/exports/plan.{ext}", content=b"[", headers={"content-type": "application/json"}
    )
    assert r.status_code == 422
    assert r.json() == {"detail": "request body is not valid JSON"}
