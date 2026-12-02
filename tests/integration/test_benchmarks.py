from types import SimpleNamespace

import pytest

from benchmarks import diagnostics, eps_gap, report


@pytest.fixture(scope="module")
def results():
    return report.build(quick=True, timeout_s=180)


def test_scaling_quick(results):
    out = results["scaling"]
    assert set(out) == {"block_length_physio", "block_length_toy", "catalogue_size"}
    for name in out:
        rows = out[name]["rows"]
        assert len(rows) == 2 and all(r["ok"] and r["runtime_s"] > 0 and r["peak_rss_mb"] > 0 and r["max_labels"] > 0 for r in rows)
    assert out["block_length_physio"]["rows"][1]["days"] == 14
    assert out["block_length_physio"]["fit"] is None                 # two rows: no fit claimed


def test_speedup_quick(results):
    out = results["speedup"]
    assert [r["instance"] for r in out["rows"]] == ["toy_exact_vs_brute_force", "physio_exact_vs_brute_force", "physio_batch_vs_reference"]
    assert all(r["ok"] and r["same_answer"] and r["ratio"] > 0 for r in out["rows"])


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
    assert out["baseline_finish_seconds"] == pytest.approx(19156.46, abs=1)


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
                    "## 3. Speed-up", "## 4. ε-mode against brute force", "## 5. Plan diagnostics",
                    "## What these numbers do not show"):
        assert heading in text
    assert "quick run" in text and "no fit" in text and results["machine"]["commit"] in text


def _section(text: str, heading: str) -> str:
    start = text.index(heading)
    nxt = text.find("\n## ", start + 1)
    return text[start:] if nxt < 0 else text[start:nxt]


def test_report_shows_a_timed_out_row_instead_of_numbers(results):
    import copy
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
    import copy
    edited = copy.deepcopy(results)
    edited["eps_gap"]["summary"]["1"]["truth_violations"] = 2
    edited["scaling"]["block_length_physio"]["fit"] = {"slope": 0.5, "intercept": 1.0, "r2": 0.99, "points": 5}
    snapshot = copy.deepcopy(edited)
    text = report.render(edited)
    assert edited == snapshot and report.render(edited) == text
    sec4 = _section(text, "## 4. ε-mode against brute force")
    assert sec4.split("\n\n")[1].startswith("**WARNING: truth violations. scale 1: 2 case(s)")
    assert "run time ≈ 1.00 s + 0.500 s · days, R² = 0.990" in text


def test_a_rest_only_plan_has_no_taper_fraction(results):
    import copy
    edited = copy.deepcopy(results)
    edited["diagnostics"]["taper"] |= {"final_week_fraction_of_peak": None, "present": False}
    sec5 = _section(report.render(edited), "## 5.")
    assert "no week of this plan has any training" in sec5 and "Taper present" not in sec5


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
    import copy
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
    import copy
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
    import copy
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
    import copy
    edited = copy.deepcopy(results)
    row = edited["speedup"]["rows"][1]
    row["ratio"] = ratio
    row["first"]["runtime_s"], row["second"]["runtime_s"] = ratio, 1.0
    return report.render(edited)


def test_m3_13_sentence_follows_the_displayed_ratio(results):
    same = _with_physio_ratio(results, 0.9996)
    assert "Decision M3-13" not in same and "about the same time" in same
    assert "was slower than engine A" not in same.split("**physio_exact_vs_brute_force**")[1].split("**physio_batch")[0]
    slower = _with_physio_ratio(results, 0.5)
    assert "Decision M3-13" in slower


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
