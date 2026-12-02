from types import SimpleNamespace

import pytest

from benchmarks import diagnostics, eps_gap, scaling, speedup


def test_scaling_quick():
    out = scaling.run(quick=True, timeout_s=120)
    assert set(out) == {"block_length_physio", "block_length_toy", "catalogue_size"}
    for name in out:
        rows = out[name]["rows"]
        assert len(rows) == 2 and all(r["ok"] and r["runtime_s"] > 0 and r["peak_rss_mb"] > 0 and r["max_labels"] > 0 for r in rows)
    assert out["block_length_physio"]["rows"][1]["days"] == 14
    assert out["block_length_physio"]["fit"] is None                 # two rows: no fit claimed


def test_speedup_quick():
    out = speedup.run(quick=True, timeout_s=120)
    assert [r["instance"] for r in out["rows"]] == ["toy_exact_vs_brute_force", "physio_exact_vs_brute_force", "physio_batch_vs_reference"]
    assert all(r["ok"] and r["same_answer"] and r["ratio"] > 0 for r in out["rows"])


def test_eps_gap_quick():
    out = eps_gap.run(quick=True, timeout_s=180)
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


def test_diagnostics_quick():
    out = diagnostics.run(quick=True, timeout_s=180)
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
