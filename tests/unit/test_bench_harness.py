import tempfile
from pathlib import Path

import pytest
from benchmarks.harness import cpu_model, linear_fit, machine_info, measure, scrub, uncommitted_changes
from benchmarks.problems import FIXTURE_PREFIX, fixture_db, physio_problem, spread_workouts, toy_problem
from benchmarks.search_rows import search_row
from benchmarks.worker import maxrss_mb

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

def test_linear_fit_with_no_spread_in_x_gives_no_fit():
    assert linear_fit([7, 7, 7], [1.0, 2.0, 3.0]) is None

def test_machine_info_has_the_fields_the_report_prints():
    info = machine_info()
    assert {"python", "numpy", "platform", "processor", "cpu_model", "cpu_count", "commit", "uncommitted_changes",
            "date"} <= set(info)
    assert info["uncommitted_changes"] in (True, False, None)

def test_uncommitted_changes_ignore_the_generated_report():
    assert not uncommitted_changes("")
    assert not uncommitted_changes(" M benchmarks/report.md\nM  benchmarks/report.json\n")
    assert uncommitted_changes(" M benchmarks/report.md\n M engine/optimiser/search/batch.py\n")
    assert uncommitted_changes("R  old.py -> benchmarks/new.py\n")

def test_cpu_model_reads_the_first_model_name():
    text = "processor\t: 0\nvendor_id\t: X\nmodel name\t: Some CPU @ 2GHz\n\nmodel name\t: Other\n"
    assert cpu_model(text) == "Some CPU @ 2GHz" and cpu_model("processor\t: 0\n") is None

def test_scrub_hides_home_and_repository_paths():
    from benchmarks.harness import REPO_ROOT
    text = scrub(f"failed: {REPO_ROOT}/x.py and {Path.home()}/y")
    assert str(Path.home()) not in text and "<repo>/x.py" in text and "~/y" in text

def test_maxrss_is_bytes_on_macos_and_kilobytes_elsewhere():
    assert maxrss_mb(200 * 1024 * 1024, "darwin") == 200 and maxrss_mb(200 * 1024, "linux") == 200

def test_benchmark_instances_are_fixed():
    a, b = toy_problem(14, 6), toy_problem(14, 6)
    assert (a.num_days, len(a.workouts), a.start_date.isoformat()) == (14, 6, "2027-01-04")
    assert [w.id for w in a.workouts] == [w.id for w in b.workouts] == ["rest", "w1", "w2", "w3", "w4", "w5"]
    p, model = physio_problem(21, k=5)
    assert (p.num_days, len(p.workouts), p.workouts[0].id) == (21, 5, "rest")
    assert [w.id for w in p.workouts] == ["rest", "bike_easy_45", "run_easy_30", "swim_easy_30", "brick_60"]
    assert p.initial_state == model.initial_state()
    assert len(physio_problem(7)[0].workouts) == 41

def test_spread_workouts_goes_round_robin_across_sports_in_catalogue_order():
    from types import SimpleNamespace as W
    catalogue = [W(id="rest", sport="rest"), W(id="b1", sport="bike"), W(id="b2", sport="bike"),
                 W(id="b3", sport="bike"), W(id="r1", sport="run"), W(id="s1", sport="swim"), W(id="r2", sport="run")]
    ids = lambda k: [w.id for w in spread_workouts(catalogue, k)]
    assert ids(1) == ["rest"] and ids(4) == ["rest", "b1", "r1", "s1"]
    assert ids(7) == ["rest", "b1", "r1", "s1", "b2", "r2", "b3"]     # exhausted groups are skipped
    with pytest.raises(ValueError):
        spread_workouts(catalogue, 8)

def _fixture_dirs() -> set[str]:
    return {p.name for p in Path(tempfile.gettempdir()).glob(FIXTURE_PREFIX + "*")}

def test_physio_measurements_leave_no_fixture_directory_behind():
    before = _fixture_dirs()
    params = {"model": "physio", "days": 3, "k": 3, "engine": "batch", "eps_scale": 2.0}
    assert measure("search", params, timeout_s=120).ok                 # the worker builds and removes its own
    with fixture_db() as db:                                           # the parent builds one and passes it
        assert db.exists() and db.parent.name.startswith(FIXTURE_PREFIX)
        assert measure("search", params | {"fixture_db": str(db)}, timeout_s=120).ok
    physio_problem(3, k=3)                                             # in-process, no path given
    assert _fixture_dirs() == before

def test_the_fixture_directory_is_removed_on_an_exception():
    with pytest.raises(RuntimeError):
        with fixture_db() as db:
            raise RuntimeError("boom")
    assert not db.parent.exists()

def test_a_worker_value_error_becomes_a_failed_row():
    row = search_row({"model": "toy", "days": 3, "k": None, "engine": "exact", "eps_scale": None}, timeout_s=60)
    assert not row["ok"] and "toy instances need k" in row["note"] and row["note"].startswith("failed:")
    assert row["runtime_s"] is None and row["max_labels"] is None and row["schedule"] is None

def test_peak_memory_is_the_workers_own_not_the_callers():
    ballast = bytearray(b"\x01") * (400 * 1024 * 1024)            # this process now has a 400 MB peak
    m = measure("allocate", {"mb": 10}, timeout_s=30)
    assert m.ok and m.peak_rss_mb < 200
    del ballast

def test_a_job_that_prints_does_not_corrupt_the_result():
    m = measure("chatty", {}, timeout_s=30)
    assert m.ok and m.result == {"said": "hello"} and m.runtime_s == 0.0
