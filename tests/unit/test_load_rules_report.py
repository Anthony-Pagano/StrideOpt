"""The benchmark report's section 6 (the training-load regression cases' acute:chronic ratios) and its cap count,
from hand-built results: no plan is made here."""
import copy

from benchmarks import load_rules, report
from optimiser.config.loader import load_config


def _row(case, largest, at_cap, above_soft, ok=True):
    if not ok:
        return {"case": case, "ok": False, "note": "timed out after 900 s"}
    return {"case": case, "ok": True, "note": "", "eps_scale": 2.0, "predicted_finish_seconds": 14117.6,
            "qualified": False, "total_hours": 60.0, "days": 112, "largest_ratio": largest, "days_at_cap": at_cap,
            "days_above_soft": above_soft, "acwr_max": 1.5, "acwr_soft": 1.3, "at_cap_fraction": 0.99,
            "runtime_s": 0.4}


LOAD_RULES = {"eps_scale": 2.0, "cases": ["marathon", "beginner", "70.3", "impossible", "high volume"],
              "planned": ["marathon", "beginner", "70.3", "impossible", "high volume"],
              "acwr_max": 1.5, "acwr_soft": 1.3, "at_cap_fraction": 0.99,
              "rows": [_row("marathon", 1.4978, 1, 6), _row("beginner", 1.4956, 2, 51), _row("70.3", 1.4929, 3, 32),
                       _row("impossible", 1.0235, 0, 0), _row("high volume", 1.4888, 1, 11)]}


def _section6(load):
    return "\n".join(report._section6({"load_rules": load}))


def test_section_6_shows_each_plan_and_counts_the_plans_at_the_cap():
    text = _section6(LOAD_RULES)
    assert text.startswith("## 6. Training-load regression cases: the acute:chronic ratio")
    assert "| marathon | 14117.6 s | no | 60 | 1.498 | 1 | 6 | 0.400 s |" in text
    assert "| impossible | 14117.6 s | no | 60 | 1.024 | 0 | 0 | 0.400 s |" in text
    assert "at least 0.99 × acwr_max (1.5), i.e. ≥ 1.485" in text          # the definition is stated
    assert "4 of 5 plans reach the 1.5 cap" in text
    assert "reduced set" not in text


def test_the_cap_and_soft_limit_in_the_text_come_from_the_results():
    load = copy.deepcopy(LOAD_RULES) | {"acwr_max": 2.0, "acwr_soft": 1.6}
    text = _section6(load)
    assert "4 of 5 plans reach the 2 cap" in text and "acwr_soft (1.6)" in text and "≥ 1.98" in text


def test_a_failed_row_is_shown_with_its_note_and_left_out_of_the_count():
    load = copy.deepcopy(LOAD_RULES)
    load["rows"][0] = _row("marathon", None, None, None, ok=False)
    text = _section6(load)
    assert "| marathon | timed out after 900 s |  |  |  |  |  |  |" in text
    assert "3 of 4 plans reach the 1.5 cap (1 of 5 did not finish)" in text


def test_a_reduced_quick_set_is_named():
    load = copy.deepcopy(LOAD_RULES) | {"planned": ["marathon", "impossible"]}
    load["rows"] = [r for r in load["rows"] if r["case"] in load["planned"]]
    text = _section6(load)
    assert "reduced set: marathon, impossible; not planned: beginner, 70.3, high volume." in text
    assert "1 of 2 plans reach the 1.5 cap" in text


def test_results_without_the_part_render_a_note():
    assert report._section6({}) == ["## 6. Training-load regression cases: the acute:chronic ratio", "",
                                    "Not measured in this run.", ""]


def _diagnostics(acute_chronic):
    weeks = [{"week_start": "2027-01-04", "hours": 5.0, "ceiling_hours": 10.0}]
    d = {"ok": True, "profile": "profile_703_3weeks.json", "days": 7, "weekly_hours": weeks, "eps_scale": 2.0,
         "retries": 0, "runtime_s": 1.0, "peak_rss_mb": 200.0, "predicted_finish_seconds": 19000.0,
         "goal_seconds": 18000, "baseline_finish_seconds": 19400.0, "qualified": False,
         "sessions_per_week": [{"week_start": "2027-01-04", "sessions": 5}],
         "sport_share": {"swim": 0.2, "bike": 0.5, "run": 0.3},
         "taper": {"peak_week_hours": 5.0, "final_week_hours": 5.0, "final_week_fraction_of_peak": 1.0,
                   "present": False, "threshold": 0.6, "final_week_days": 7},
         "longest_rest_run_days": 1, "days_without_rest_longest_run": 3}
    return {"diagnostics": d | ({} if acute_chronic is None else {"acute_chronic": acute_chronic})}


def test_section_5_gives_the_reference_plans_largest_ratio_and_days_at_the_cap():
    a = {"largest_ratio": 1.4929, "days_at_cap": 3, "days_above_soft": 32, "acwr_max": 1.5, "acwr_soft": 1.3,
         "at_cap_fraction": 0.99}
    text = "\n".join(report._section5(_diagnostics(a)))
    assert ("largest 1.493; days at the cap (ratio ≥ 0.99 × acwr_max = 1.485): 3; days above acwr_soft (1.3): 32."
            in text)
    assert "Acute:chronic ratio: not measured in this run." in "\n".join(report._section5(_diagnostics(None)))


def test_plans_at_cap_counts_finished_plans_with_a_day_at_the_cap():
    assert load_rules.plans_at_cap(LOAD_RULES["rows"]) == 4
    assert load_rules.plans_at_cap([_row("a", 1.0, 0, 0), _row("b", None, None, None, ok=False)]) == 0


def test_ratio_summary_reads_the_limits_from_the_config():
    ratios = [0.5, 1.29, 1.31, 1.48, 1.49, 1.5]
    summary = load_rules.ratio_summary(ratios, load_config())     # acwr_max 1.5, acwr_soft 1.3
    assert (summary["largest_ratio"], summary["days_at_cap"], summary["days_above_soft"]) == (1.5, 2, 4)
    looser = load_rules.ratio_summary(ratios, load_config().with_values({"acwr_max": 1.6, "acwr_soft": 1.45}))
    assert (looser["days_at_cap"], looser["days_above_soft"], looser["acwr_max"]) == (0, 3, 1.6)
