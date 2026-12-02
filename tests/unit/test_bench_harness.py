import pytest
from benchmarks.harness import linear_fit, machine_info, measure
from benchmarks.problems import physio_problem, toy_problem

def test_measure_reports_time_and_memory():
    m = measure("allocate", {"mb": 200}, timeout_s=30)
    assert m.ok and m.note == "" and m.peak_rss_mb > 200 and m.runtime_s == 0.0

def test_fresh_process_per_measurement():
    big, small = measure("allocate", {"mb": 300}, 30), measure("allocate", {"mb": 10}, 30)
    assert small.peak_rss_mb < big.peak_rss_mb - 200

def test_timeout_is_reported_not_raised():
    m = measure("sleep", {"seconds": 30}, timeout_s=1)
    assert (m.ok, m.runtime_s, m.result) == (False, None, {}) and m.note == "timed out after 1 s"

def test_failure_is_reported_not_raised():
    m = measure("fail", {}, timeout_s=30)
    assert not m.ok and m.note.startswith("failed:")

def test_unknown_job_is_a_failure():
    assert not measure("no_such_job", {}, timeout_s=30).ok

def test_linear_fit():
    slope, intercept, r2 = linear_fit([1, 2, 3, 4], [3, 5, 7, 9])
    assert (slope, intercept, r2) == pytest.approx((2, 1, 1))
    assert linear_fit([1, 2, 3, 4], [1, 4, 9, 16])[2] < 1

def test_machine_info_has_the_fields_the_report_prints():
    assert {"python", "platform", "cpu_count", "commit", "date"} <= set(machine_info())

def test_benchmark_instances_are_fixed():
    a, b = toy_problem(14, 6), toy_problem(14, 6)
    assert (a.num_days, len(a.workouts), a.start_date.isoformat()) == (14, 6, "2027-01-04")
    assert [w.id for w in a.workouts] == [w.id for w in b.workouts] == ["rest", "w1", "w2", "w3", "w4", "w5"]
    p, model = physio_problem(21, k=5)
    assert (p.num_days, len(p.workouts), p.workouts[0].id) == (21, 5, "rest")
    assert p.initial_state == model.initial_state()
    assert len(physio_problem(7)[0].workouts) == 41

def test_peak_memory_is_the_workers_own_not_the_callers():
    ballast = bytearray(b"\x01") * (400 * 1024 * 1024)            # this process now has a 400 MB peak
    m = measure("allocate", {"mb": 10}, timeout_s=30)
    assert m.ok and m.peak_rss_mb < 200
    del ballast

def test_a_job_that_prints_does_not_corrupt_the_result():
    m = measure("chatty", {}, timeout_s=30)
    assert m.ok and m.result == {"said": "hello"} and m.runtime_s == 0.0
