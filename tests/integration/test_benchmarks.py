import copy
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from benchmarks import diagnostics, eps_gap, load_rules, report, scaling, speedup
from benchmarks.problems import FIXTURE_PREFIX

_BUILD = {}


def _fixture_dirs() -> set[str]:
    return {p.name for p in Path(tempfile.gettempdir()).glob(FIXTURE_PREFIX + "*")}


@pytest.fixture(scope="module")
def results():
    before = _fixture_dirs()
    out = report.build(quick=True, timeout_s=180)
    _BUILD["fixture_dirs"] = (before, _fixture_dirs())
    return out


def test_a_benchmark_run_leaves_no_fixture_directory_behind(results):
    before, after = _BUILD["fixture_dirs"]
    assert after == before


def test_results_and_report_hold_no_host_user_or_home_path(results):
    import getpass
    import socket
    text = json.dumps(results) + report.render(results)
    assert str(Path.home()) not in text and socket.gethostname() not in text and getpass.getuser() not in text


def test_scaling_quick(results):
    out = results["scaling"]
    assert set(out) == {"block_length_physio", "block_length_toy", "catalogue_size"}
    for name in out:
        rows = out[name]["rows"]
        assert len(rows) == 2 and all(r["ok"] and r["runtime_s"] > 0 and r["peak_rss_mb"] > 0 and r["max_labels"] > 0 for r in rows)
        assert all(r["workouts"] == (r["k"] or 41) for r in rows)
    assert out["block_length_physio"]["rows"][1]["days"] == 14
    assert out["block_length_physio"]["fit"] is None                 # two rows: no fit claimed
    assert [r["workouts_by_sport"] for r in out["catalogue_size"]["rows"]] == [
        {"rest": 1, "bike": 1, "run": 1}, {"rest": 1, "bike": 1, "run": 1, "swim": 1, "brick": 1}]
    assert out["block_length_toy"]["rows"][0]["eps_boxes"] == {"fitness": 2.0, "fatigue": 2.0}
    for name in ("block_length_physio", "block_length_toy"):         # the same process without the search
        base = out[name]["without_search"]
        assert base["ok"] and base["days"] == 7 and base["peak_rss_mb"] > 0 and base["max_labels"] is None


def test_speedup_quick(results):
    out = results["speedup"]
    assert [r["instance"] for r in out["rows"]] == ["toy_exact_vs_brute_force", "physio_exact_vs_brute_force", "physio_batch_vs_reference"]
    assert all(r["ok"] and r["same_values"] and r["ratio"] > 0 for r in out["rows"])
    assert [r["same_answer"] for r in out["rows"]] == [None, None, True]     # only batch vs reference is one algorithm
    batch = out["rows"][2]
    assert batch["same_schedule"] and batch["first"]["schedule"] == batch["second"]["schedule"]


def test_eps_gap_quick(results):
    out = results["eps_gap"]
    rows = out["rows"]
    assert len(rows) == 3 * 4 * 2 and all(r["ok"] for r in rows)                      # athletes × goals × scales
    for r in rows:                                                                     # ε can never beat brute force on the objective
        if r["goal"] == "far":
            assert not r["brute_force"]["qualified"] and r["time_lost_s"] >= -1e-6
        else:
            assert r["brute_force"]["qualified"]
            if r["eps"]["qualified"]:
                assert r["eps"]["total_cost"] >= r["brute_force"]["total_cost"] - 1e-9
        if r["goal"] == "eps_reachable":
            assert r["eps"]["qualified"]
            assert r["cost_ratio"] is None or r["cost_ratio"] >= 1 - 1e-9
    assert not any(r["false_not_qualified"] for r in rows if r["goal"] == "far")
    assert not any(r["truth_violated"] for r in rows)
    assert all(r["t_star_seconds"] > 0 and r["brute_force_runtime_s"] >= 0 and r["eps_runtime_s"] >= 0 for r in rows)
    assert set(out["summary"]) == {"1", "2"}
    one = out["summary"]["1"]
    assert set(one) == {"far_time_lost_s", "tightest_goal_margin_s", "just_inside_false_not_qualified", "cost_ratio",
                        "truth_violations"}
    assert set(one["cost_ratio"]) == {"just_inside", "eps_reachable", "easy"}
    assert one["truth_violations"] == 0
    assert one["tightest_goal_margin_s"] == one["far_time_lost_s"]["max"]
    assert out["instance"]["days"] == 5
    toy = out["toy_vs_exact"]
    assert toy["instance"] == {"model": "toy", "k": 6, "days": [7], "eps_scales": [1.0]}
    (row,) = toy["rows"]
    assert row["ok"] and not row["truth_violated"] and row["eps_boxes"] == {"fitness": 2.0, "fatigue": 2.0}
    assert row["exact"]["qualified"] and row["eps"]["total_cost"] >= row["exact"]["total_cost"]
    assert row["cost_ratio"] == row["eps"]["total_cost"] / row["exact"]["total_cost"]


def test_truth_violation_flag():
    bf_far = {"qualified": False, "predicted_seconds": 19000.0, "total_cost": 1.0}
    assert eps_gap.truth_violation(bf_far, {"qualified": False, "predicted_seconds": 18999.0, "total_cost": 1.0})
    bf_q = {"qualified": True, "predicted_seconds": 19000.0, "total_cost": 1.0}
    assert eps_gap.truth_violation(bf_q, {"qualified": True, "predicted_seconds": 19010.0, "total_cost": 0.9})
    assert not eps_gap.truth_violation(bf_far, dict(bf_far))
    assert not eps_gap.truth_violation(bf_q, dict(bf_q))
    assert not eps_gap.truth_violation(bf_far, {"qualified": False, "predicted_seconds": 19001.0, "total_cost": 0.5})
    assert not eps_gap.truth_violation(bf_q, {"qualified": True, "predicted_seconds": 18990.0, "total_cost": 1.1})


def test_diagnostics_quick(results):
    out = results["diagnostics"]
    assert out["ok"] and len(out["weekly_hours"]) == 3 and out["weekly_hours"][0]["ceiling_hours"] == 10
    assert sum(out["sport_share"].values()) == pytest.approx(1.0)
    assert set(out["taper"]) == {"peak_week_hours", "final_week_hours", "final_week_fraction_of_peak", "present",
                                 "threshold", "final_week_days"}
    assert out["sessions_per_week"][0]["week_start"] == out["weekly_hours"][0]["week_start"]
    assert out["baseline_finish_seconds"] == pytest.approx(19413.65, abs=1)   # was 19156.46: the example athlete trains 1.5 / 4 / 2.5 h against a 70.3 reference of 2 / 5 / 3
    assert set(out["acute_chronic"]) == {"largest_ratio", "days_at_cap", "days_above_soft", "acwr_max", "acwr_soft",
                                         "at_cap_fraction"}


def test_load_rules_quick(results):
    out = results["load_rules"]
    assert out["planned"] == out["cases"] == ["marathon", "beginner", "70.3", "impossible", "high volume"]
    assert [x["case"] for x in out["rows"]] == out["cases"] and all(x["ok"] for x in out["rows"])
    assert all(x["eps_scale"] == 2.0 and 0 < x["largest_ratio"] <= out["acwr_max"] for x in out["rows"])
    sec6 = _section(report.render(results), "## 6.")
    assert f"{load_rules.plans_at_cap(out['rows'])} of 5 plans reach the {out['acwr_max']:g} cap" in sec6


def test_sport_share_distance_only_day():
    def seg(sport, duration_s):
        return SimpleNamespace(sport=sport, duration_s=duration_s, repeats=1, recovery_s=0)
    days = [SimpleNamespace(sport="rest", duration_min=0, segments_absolute=()),
            SimpleNamespace(sport="swim", duration_min=45, segments_absolute=(seg("swim", None),)),
            SimpleNamespace(sport="bike", duration_min=60, segments_absolute=(seg("bike", 3600),))]
    share = diagnostics._sport_share(days)
    assert share == pytest.approx({"swim": 45 / 105, "bike": 60 / 105, "run": 0.0})


def test_report_quick(results):
    text = report.render(results)
    for heading in ("## 1. Run time and memory against block length", "## 2. Run time against catalogue size",
                    "## 3. Speed-up", "## 4. ε-mode against the optimum",
                    "### ε-mode against brute force on PhysioModelV1 blocks",
                    "### ε-mode vs exact mode on ToyModel instances", "## 5. Plan diagnostics",
                    "## 6. Training-load regression cases: the acute:chronic ratio",
                    "## What these numbers do not show"):
        assert heading in text
    assert "quick run" in text and "no fit" in text and results["machine"]["commit"] in text
    assert "catalogue default" not in text
    assert "rest 1, bike 1, run 1, swim 1, brick 1" in _section(text, "## 2.")
    assert "ε scale 1 (boxes: fitness 2, fatigue 2)" in _section(text, "## 1.")
    assert "the same process without the search" in _section(text, "## 1.")
    assert "says nothing about PhysioModelV1 plans" in _section(text, "## 4.")


def _section(text: str, heading: str) -> str:
    start = text.index(heading)
    nxt = text.find("\n## ", start + 1)
    return text[start:] if nxt < 0 else text[start:nxt]


def test_report_shows_a_timed_out_row_instead_of_numbers(results):
    broken = copy.deepcopy(results)
    row = broken["scaling"]["block_length_physio"]["rows"][0]
    numbers = (report.secs(row["runtime_s"]), report.mem(row["peak_rss_mb"]), report.count(row["max_labels"]))
    row |= {"ok": False, "runtime_s": None, "note": "timed out after 900 s"}
    before = _section(report.render(results), "## 1.").count("\n| 7 |")
    text = _section(report.render(broken), "## 1.")
    assert "timed out after 900 s" in text
    assert text.count("\n| 7 |") == before                        # the row is still in the table
    first = next(ln for ln in text.splitlines() if ln.startswith("| 7 |"))
    assert not any(n in first for n in numbers)                  # and its numbers are gone


def test_render_is_a_pure_function_of_the_results(results):
    edited = copy.deepcopy(results)
    edited["eps_gap"]["summary"]["1"]["truth_violations"] = 2
    edited["scaling"]["block_length_physio"]["fit"] = {"slope": 0.5, "intercept": 1.0, "r2": 0.99, "points": 5}
    snapshot = copy.deepcopy(edited)
    text = report.render(edited)
    assert edited == snapshot and report.render(edited) == text
    sec4 = _section(text, "## 4. ε-mode against the optimum")
    part1 = sec4.split("### ε-mode against brute force on PhysioModelV1 blocks")[1]
    assert part1.split("\n\n")[1].startswith("**WARNING: truth violations. scale 1: 2 case(s)")
    assert "run time ≈ 1.00 s + 0.500 s · days, R² = 0.990" in text


def test_a_rest_only_plan_has_no_taper_fraction(results):
    edited = copy.deepcopy(results)
    edited["diagnostics"]["taper"] |= {"final_week_fraction_of_peak": None, "present": False}
    sec5 = _section(report.render(edited), "## 5.")
    assert "no week of this plan has any training" in sec5 and "Taper present" not in sec5


def test_section_5_names_the_starting_estimate_and_what_it_is_made_of(results):
    sec5 = _section(report.render(results), "## 5.")
    assert "starting estimate (each sport's split at its day-0 z" in sec5
    assert "less the training deficit and the race-day carry-over, plus the median transition times)" in sec5
    assert "estimated from the profile's benchmarks" not in sec5


def _blank_kind(edited, kind, scale, **change):
    for x in edited["eps_gap"]["rows"]:
        if x["goal"] == kind and f"{x['eps_scale']:g}" == scale:
            for key, value in change.items():
                if isinstance(value, dict) and isinstance(x.get(key), dict):
                    x[key] = x[key] | value
                else:
                    x[key] = value
    edited["eps_gap"]["summary"][scale]["cost_ratio"][kind] = {"min": None, "max": None, "n": 0}


def _ratio_cell(text: str, scale: str, column: int) -> str:
    sec = _section(text, "## 4.")
    row = next(ln for ln in sec.splitlines() if ln.startswith(f"| {scale} | "))
    return row.split(" | ")[column].strip(" |")


def test_empty_cost_ratio_cells_say_what_the_rows_show(results):
    edited = copy.deepcopy(results)
    _blank_kind(edited, "easy", "1", ok=False, note="timed out")           # nothing finished
    _blank_kind(edited, "eps_reachable", "1", eps={"qualified": False})    # finished, never both qualified
    _blank_kind(edited, "just_inside", "1", eps={"qualified": False})      # ... and ε qualified on none
    for x in edited["eps_gap"]["rows"]:                                    # both qualified, optimum costs zero
        if x["goal"] == "easy" and f"{x['eps_scale']:g}" == "2":
            x["cost_ratio"] = None
            x["brute_force"]["total_cost"] = 0.0
    edited["eps_gap"]["summary"]["2"]["cost_ratio"]["easy"] = {"min": None, "max": None, "n": 0}
    text = report.render(edited)
    assert _ratio_cell(text, "1", 6) == "no case finished"
    assert _ratio_cell(text, "1", 3) == "no case with both qualified"
    assert _ratio_cell(text, "1", 4) == "ε never qualified"
    assert _ratio_cell(text, "2", 6) == "optimum costs zero in every case"
    # just_inside: ε qualified somewhere, but never together with brute force -> not "never qualified"
    edited2 = copy.deepcopy(results)
    _blank_kind(edited2, "just_inside", "1")
    for x in edited2["eps_gap"]["rows"]:
        if x["goal"] == "just_inside" and f"{x['eps_scale']:g}" == "1":
            x["brute_force"]["qualified"] = False
    assert _ratio_cell(report.render(edited2), "1", 4) == "no case with both qualified"


def test_speedup_failure_path_and_table_safety(results):
    edited = copy.deepcopy(results)
    row = edited["speedup"]["rows"][1]
    row["second"] |= {"ok": False, "runtime_s": None, "note": "timed out after 900 s"}
    row |= {"ok": False, "note": "did not finish: exact", "ratio": None, "same_answer": None}
    text = report.render(edited)
    sec3 = _section(text, "## 3.")
    assert "did not finish: exact" in sec3 and "A/B" in sec3          # the other two instances still print ratios
    assert "does not beat brute force" not in text and "not expected to beat" not in text
    edited["scaling"]["catalogue_size"]["rows"][0] |= {"ok": False, "note": "failed: a | b\nc"}
    sec2 = _section(report.render(edited), "## 2.")
    assert "failed: a \\| b c" in sec2


def test_failed_eps_row_has_the_header_cell_count(results):
    edited = copy.deepcopy(results)
    edited["eps_gap"]["rows"][0] |= {"ok": False, "note": "ε found no schedule: x"}
    sec4 = _section(report.render(edited), "## 4.")
    rows = [ln for ln in sec4.splitlines() if ln.startswith("| trained | far | 1 |") or ln.startswith("| athlete |")]
    assert len(rows) == 2 and rows[0].count(" | ") == rows[1].count(" | ")
    assert "ε found no schedule: x" in rows[1]


def test_sig3_rounds_before_choosing_decimals():
    assert report.sig3(0.9996) == "1.00" and report.sig3(9.996) == "10.0" and report.sig3(1234) == "1230"
    assert report.sig3(0.00408) == "0.00408"
    assert report.sig3(99.96) == "100" and report.sig3(999.6) == "1000" and report.sig3(0.09996) == "0.100"


def _with_physio_ratio(results, ratio):
    edited = copy.deepcopy(results)
    row = edited["speedup"]["rows"][1]
    row["ratio"] = ratio
    row["first"]["runtime_s"], row["second"]["runtime_s"] = ratio, 1.0
    row["first"]["schedules_evaluated"], row["second"]["max_labels"] = 15625, 11019
    return report.render(edited)


PRUNING = "On this instance dominance pruning removed too few labels to pay for its own cost."


def test_the_pruning_sentence_follows_the_displayed_ratio_and_gives_the_numbers(results):
    same = _with_physio_ratio(results, 0.9996)
    assert PRUNING not in same and "about the same time" in same
    assert "was slower than engine A" not in same.split("**physio_exact_vs_brute_force**")[1].split("**physio_batch")[0]
    slower = _with_physio_ratio(results, 0.5)
    assert ("Exact mode's largest layer held 11,019 labels; brute force evaluated 15,625 schedules. " + PRUNING) in slower
    for text in (same, slower):
        assert "M3-13" not in text and "almost none" not in text and "continuous states" not in text


def test_section4_describes_the_time_column_truthfully(results):
    sec4 = _section(report.render(results), "## 4.")
    assert "ε time − brute-force time (s)" in sec4 and "best achievable" in sec4
    assert "On a `far` row brute force's time is the best achievable time" in sec4
    assert "cheapest schedule that meets the goal, not the fastest" in sec4
    assert "ε time − best achievable time" not in sec4
    sentences = [x for x in sec4.replace("\n", " ").split(". ") if "best achievable" in x]
    assert all(("far" in x or "tightest" in x.lower() or "Tightest" in x) for x in sentences)
    inst = results["eps_gap"]["instance"]
    closing = _section(report.render(results), "## What these numbers do not show")
    assert f"{inst['days']} training days with {len(inst['workout_ids'])} workouts" in closing


def test_report_closes_by_stating_that_its_field_is_synthetic(results):
    text = report.render(results)
    assert text.endswith("\n\nEvery predicted time here is computed against the synthetic fixture's field of "
                         "finishers, not real race results.\n")
    closing = _section(text, "## What these numbers do not show")
    assert closing.rstrip().endswith("not real race results.")


def test_from_json_renders_the_same_text(results, tmp_path):
    import json
    saved = tmp_path / "r.json"
    saved.write_text(json.dumps(results))
    out = tmp_path / "r.md"
    report.main(["--from-json", str(saved), "--out", str(out)])
    assert out.read_text(encoding="utf-8") == report.render(results)
    with pytest.raises(SystemExit):
        report.main(["--from-json", str(saved), "--quick"])
    with pytest.raises(SystemExit):
        report.main(["--from-json", str(saved), "--timeout", "5"])


# ---------------------------------------------------------------- hand-made rows


def _row(days, runtime, ok=True, **extra):
    return {"model": "physio", "days": days, "k": None, "engine": "batch", "eps_scale": 1.0, "ok": ok,
            "note": "" if ok else "timed out after 900 s", "runtime_s": runtime if ok else None,
            "peak_rss_mb": 100.0 if ok else None, "max_labels": 10 if ok else None,
            "total_labels": 50 if ok else None, "qualified": True, "predicted_seconds": 19000.0,
            "total_cost": 1.0, "schedule": ["rest"] * days, "schedules_evaluated": None, "workouts": 41,
            "workouts_by_sport": {"rest": 1, "bike": 40}} | extra


def test_fit_over_three_or_more_rows_counts_its_points():
    fit = scaling._fit([_row(7, 1.0), _row(14, 2.0), _row(21, 3.0), _row(28, 4.0)])
    assert fit["points"] == 4 and fit["slope"] == pytest.approx(1 / 7) and fit["r2"] == pytest.approx(1.0)


def test_no_fit_after_a_failed_row_leaves_fewer_than_three():
    assert scaling._fit([_row(7, 1.0), _row(14, 2.0), _row(21, None, ok=False)]) is None


def test_no_fit_when_every_row_has_the_same_length():
    assert scaling._fit([_row(7, 1.0), _row(7, 2.0), _row(7, 3.0)]) is None


def test_a_comparison_with_a_missing_engine_is_reported_not_raised(results):
    c = speedup.compare("physio_batch_vs_reference", _row(5, None, ok=False, engine="reference"), _row(5, 0.1),
                        same_algorithm=True)
    assert (c["ok"], c["ratio"], c["same_answer"], c["note"]) == (False, None, None, "did not finish: reference")
    edited = copy.deepcopy(results)
    edited["speedup"]["rows"][2] = c
    sec3 = _section(report.render(edited), "## 3.")
    assert "did not finish: reference" in sec3 and "Did not finish: timed out after 900 s" in sec3


def test_a_zero_timer_gives_no_ratio(results):
    c = speedup.compare("physio_batch_vs_reference", _row(5, 0.1, engine="reference"), _row(5, 0.0),
                        same_algorithm=True)
    assert c["ok"] and c["ratio"] is None and c["same_answer"]
    edited = copy.deepcopy(results)
    edited["speedup"]["rows"][2] = c
    sec3 = _section(report.render(edited), "## 3.")
    assert "engine B's timer read 0 s, so there is no ratio (A/B = —)" in sec3


def test_same_answer_needs_the_same_schedule_for_one_algorithm_only():
    a, b = _row(3, 0.1, engine="reference"), _row(3, 0.1, schedule=["rest", "rest", "bike"])
    one = speedup.compare("x", a, b, same_algorithm=True)
    assert one["same_values"] and not one["same_schedule"] and one["same_answer"] is False
    two = speedup.compare("x", a, b, same_algorithm=False)
    assert two["same_values"] and not two["same_schedule"] and two["same_answer"] is None


def test_the_agreement_sentences_say_what_was_compared(results):
    text = _section(report.render(results), "## 3.")
    assert "Compared: qualified flag, total cost and predicted time" in text
    assert "The two engines returned the same answer: identical schedules" in text
    edited = copy.deepcopy(results)
    edited["speedup"]["rows"][2] |= {"same_schedule": False, "same_answer": False}
    assert "their schedules differed" in _section(report.render(edited), "## 3.")


def test_a_worker_value_error_row_is_printed_with_its_note(results):
    edited = copy.deepcopy(results)
    edited["scaling"]["catalogue_size"]["rows"][0] |= {
        "ok": False, "note": "failed: ValueError: k must be between 1 and 41, got 50", "runtime_s": None,
        "peak_rss_mb": None, "max_labels": None, "total_labels": None, "workouts": None, "workouts_by_sport": None}
    sec2 = _section(report.render(edited), "## 2.")
    line = next(ln for ln in sec2.splitlines() if "ValueError" in ln)
    assert line.startswith("| 3 | — | 7 |") and "MB" not in line


def test_main_saves_the_json_before_rendering(results, tmp_path, monkeypatch):
    saved = tmp_path / "in.json"
    saved.write_text(json.dumps(results))
    monkeypatch.setattr(report, "build", lambda *a, **k: copy.deepcopy(results))
    monkeypatch.setattr(report, "render", lambda r: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        report.main(["--quick", "--out", str(tmp_path / "a.md"), "--json", str(tmp_path / "a.json")])
    assert json.loads((tmp_path / "a.json").read_text()) == results and not (tmp_path / "a.md").exists()
    with pytest.raises(RuntimeError, match="b.unrendered.json"):
        report.main(["--quick", "--out", str(tmp_path / "b.md")])
    assert json.loads((tmp_path / "b.unrendered.json").read_text()) == results


def test_out_and_json_are_relative_to_the_current_directory(results, tmp_path, monkeypatch):
    saved = tmp_path / "in.json"
    saved.write_text(json.dumps(results))
    monkeypatch.chdir(tmp_path)
    report.main(["--from-json", str(saved), "--out", "r.md", "--json", "r.json"])
    assert (tmp_path / "r.md").read_text(encoding="utf-8") == report.render(results)
    assert json.loads((tmp_path / "r.json").read_text()) == results
    assert report.DEFAULT_OUT == report.REPO_ROOT / "benchmarks" / "report.md"


def test_the_header_says_when_the_tree_had_uncommitted_changes(results):
    edited = copy.deepcopy(results)
    edited["machine"] |= {"commit": "abc1234", "uncommitted_changes": True, "cpu_model": "Some CPU", "numpy": "9.9"}
    head = report.render(edited).split("## How to reproduce")[0]
    assert "- Commit: abc1234 with uncommitted changes" in head and "Some CPU" in head and "NumPy 9.9" in head
    edited["machine"]["uncommitted_changes"] = False
    assert "uncommitted" not in report.render(edited).split("## How to reproduce")[0]


def _with_plan_weeks(results, weeks, runtime_s):
    edited = copy.deepcopy(results)
    d = edited["diagnostics"]
    d["weekly_hours"] = [dict(d["weekly_hours"][0]) for _ in range(weeks)]
    d |= {"days": 7 * weeks - 1, "runtime_s": runtime_s}
    return _section(report.render(edited), "## 5.")


def test_the_latency_target_uses_the_end_to_end_plan_time_of_a_16_week_block(results):
    assert "Spec latency target" not in _section(report.render(results), "## 1.")
    sec5 = _section(report.render(results), "## 5.")
    assert "not measured in this run" in sec5 and "the whole of make_plan" in sec5
    met = _with_plan_weeks(results, 16, 42.0)
    assert "this plan's block is 16 calendar weeks (111 days); make_plan took 42.0 s, target met." in met
    assert "target not met." in _with_plan_weeks(results, 16, 61.0)


def test_section_1_says_its_16_week_row_is_the_search_alone(results):
    edited = copy.deepcopy(results)
    edited["scaling"]["block_length_physio"]["rows"][1]["days"] = 112
    sec1 = _section(report.render(edited), "## 1.")
    assert "The 112-day row is a 16-week block; its run time is the search alone." in sec1


def test_the_session_count_sentence_names_the_scales(results):
    edited = copy.deepcopy(results)
    for x in edited["eps_gap"]["rows"]:
        if x["goal"] == "far" and x["athlete"] == "untrained" and x["eps_scale"] == 2.0:
            x["eps"] = x["eps"] | {"sessions": x["brute_force"]["sessions"] + 1}
        if x["goal"] == "far" and x["athlete"] == "trained":
            x["brute_force"] = x["brute_force"] | {"sessions": x["eps"]["sessions"] + 1}
    closing = _section(report.render(edited), "## What these numbers do not show")
    assert ("scheduled more sessions than the optimum for the untrained athlete (at ε scale 2) and fewer for the "
            "trained one (at ε scales 1, 2)") in closing
    assert "trained more" not in closing


def test_toy_truth_violation_flag():
    exact_q = {"qualified": True, "total_cost": 10.0}
    assert eps_gap.toy_truth_violation({"qualified": False, "total_cost": 10.0}, {"qualified": True, "total_cost": 20.0})
    assert eps_gap.toy_truth_violation(exact_q, {"qualified": True, "total_cost": 9.0})
    assert not eps_gap.toy_truth_violation(exact_q, {"qualified": True, "total_cost": 10.0})
    assert not eps_gap.toy_truth_violation(exact_q, {"qualified": False, "total_cost": 1.0})


def test_a_failed_toy_row_keeps_its_place_and_box_sizes(results):
    edited = copy.deepcopy(results)
    row = edited["eps_gap"]["toy_vs_exact"]["rows"][0]
    row |= {"ok": False, "note": "timed out after 900 s", "exact": None, "eps": None, "cost_ratio": None,
            "time_diff_s": None, "same_schedule": None, "truth_violated": None}
    part = _section(report.render(edited), "## 4.").split("### ε-mode vs exact mode on ToyModel instances")[1]
    line = next(ln for ln in part.splitlines() if ln.startswith("| 7 |"))
    assert "timed out after 900 s" in line and "fitness 2, fatigue 2" in line
    header = next(ln for ln in part.splitlines() if ln.startswith("| days |"))
    assert line.count(" | ") == header.count(" | ")


def test_sport_share_brick_without_timed_segments_splits_bike_and_run():
    seg = SimpleNamespace(sport="bike", duration_s=None, repeats=1, recovery_s=0)
    days = [SimpleNamespace(sport="brick", duration_min=60, segments_absolute=(seg,)),
            SimpleNamespace(sport="swim", duration_min=60, segments_absolute=())]
    assert diagnostics._sport_share(days) == pytest.approx({"swim": 0.5, "bike": 0.25, "run": 0.25})


def _case(goal):
    return {"athlete": "trained", "goal": goal, "days": 3, "workout_ids": ["rest", "bike_endurance_60"],
            "eps_scales": [2.0], "profile_changes": {"block_start_date": "2027-04-05", "race_date": "2027-04-08"}}


def test_eps_gap_labels_each_engines_failure_as_its_own(monkeypatch):
    import optimiser.search.brute_force as bf_module
    import optimiser.search.two_runs as two_runs_module
    from optimiser.search.problem import NoFeasibleSchedule
    real_bf = bf_module.brute_force

    def bf_fails_on_a_goal(problem):
        if problem.goal_seconds != 0.0:
            raise NoFeasibleSchedule("bf says no")
        return real_bf(problem)
    monkeypatch.setattr(bf_module, "brute_force", bf_fails_on_a_goal)
    (row,) = eps_gap.run_case(_case("eps_reachable"))["rows"]
    assert not row["ok"] and row["note"].startswith("brute force found no schedule: bf says no")
    monkeypatch.setattr(bf_module, "brute_force", real_bf)

    def eps_fails(problem, eps, progress=None, *, batch=True, deadline=None):
        raise NoFeasibleSchedule("eps says no")
    monkeypatch.setattr(two_runs_module, "solve_eps_two_runs", eps_fails)
    (row,) = eps_gap.run_case(_case("eps_reachable"))["rows"]
    assert not row["ok"] and row["note"].startswith("ε found no schedule: eps says no")


def test_eps_gap_rows_come_from_the_two_run_search(monkeypatch):
    import optimiser.search.two_runs as two_runs_module
    real, calls = two_runs_module.solve_eps_two_runs, []

    def spy(problem, eps, progress=None, **kw):
        calls.append(problem.goal_seconds)
        return real(problem, eps, progress, **kw)
    monkeypatch.setattr(two_runs_module, "solve_eps_two_runs", spy)
    (row,) = eps_gap.run_case(_case("eps_reachable"))["rows"]
    assert row["ok"] and len(calls) == 2 and calls[0] == 0.0 and calls[1] == row["goal_seconds"]
