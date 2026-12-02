from benchmarks import scaling, speedup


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
