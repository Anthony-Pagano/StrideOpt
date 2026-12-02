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
    assert len(rows) == 3 * 3 * 2 and all(r["ok"] for r in rows)                      # athletes × goals × scales
    for r in rows:                                                                     # ε can never beat brute force on the objective
        if r["goal"] == "far":
            assert not r["brute_force"]["qualified"] and r["time_lost_s"] >= -1e-6
        else:
            assert r["brute_force"]["qualified"]
            if r["eps"]["qualified"]:
                assert r["eps"]["total_cost"] >= r["brute_force"]["total_cost"] - 1e-9
    assert not any(r["false_not_qualified"] for r in rows if r["goal"] == "far")
    assert set(out["summary"]) == {"1", "2"}


def test_diagnostics_quick():
    out = diagnostics.run(quick=True, timeout_s=180)
    assert out["ok"] and len(out["weekly_hours"]) == 3 and out["weekly_hours"][0]["ceiling_hours"] == 10
    assert sum(out["sport_share"].values()) == pytest.approx(1.0)
    assert set(out["taper"]) == {"peak_week_hours", "final_week_hours", "final_week_fraction_of_peak", "present",
                                 "threshold"}
    assert out["baseline_finish_seconds"] == pytest.approx(19156.46, abs=1)
