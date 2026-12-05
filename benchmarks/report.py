"""Run the five benchmark modules and render one Markdown report from their results."""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from collections.abc import Callable
from pathlib import Path

from benchmarks import diagnostics, eps_gap, load_rules, scaling, speedup
from benchmarks.harness import REPO_ROOT, machine_info
from benchmarks.problems import fixture_db

DEFAULT_TIMEOUT_S = 900.0
DEFAULT_OUT = REPO_ROOT / "benchmarks" / "report.md"
TARGET_DAYS = 112                      # 16 weeks: section 1's 16-week row
TARGET_WEEKS = 16                      # the spec's target block: 16 calendar weeks
TARGET_RUNTIME_S = 60.0                # the spec's working target, "about one minute"
ENGINES = {"batch": "batch ε-mode", "reference": "reference ε-mode", "exact": "exact mode",
           "brute_force": "brute force"}


def build(quick: bool, timeout_s: float, progress: Callable[[str], None] | None = None) -> dict:
    """Run every benchmark module once and collect the results with the machine description."""
    say = progress or (lambda _msg: None)
    out = {"machine": machine_info(), "quick": quick, "timeout_s": timeout_s}
    say("building the events fixture database ...")
    with fixture_db() as db:            # once per run, removed when the run ends (also on an exception)
        for name, module in (("scaling", scaling), ("speedup", speedup), ("eps_gap", eps_gap),
                             ("diagnostics", diagnostics), ("load_rules", load_rules)):
            say(f"running {name} ...")
            t0 = time.perf_counter()
            out[name] = module.run(quick, timeout_s, str(db))
            say(f"finished {name} in {time.perf_counter() - t0:.0f} s")
    return out


# ---------------------------------------------------------------- number formatting

def sig3(x: float) -> str:
    """Three significant figures in fixed notation."""
    if x == 0 or not math.isfinite(x):
        return f"{x:g}"
    rounded = float(f"{x:.3g}")                      # round first, then pick the decimals from the rounded value
    d = 2 - math.floor(math.log10(abs(rounded)))
    return f"{rounded:.{d}f}" if d >= 0 else str(int(rounded))


def secs(x: float | None) -> str:
    """A run time: 3 significant figures and a unit."""
    return "—" if x is None else f"{sig3(x)} s"


def mem(x: float | None) -> str:
    return "—" if x is None else f"{x:.0f} MB"


def day_s(x: float | None) -> str:
    """A day-long quantity: seconds with one decimal."""
    return "—" if x is None else f"{x:.1f} s"


def count(x: int | None) -> str:
    return "—" if x is None else f"{x:,}"


def span(rng: dict | None, fmt: Callable[[float], str]) -> str:
    return "—" if not rng or rng.get("min") is None else f"{fmt(rng['min'])} to {fmt(rng['max'])}"


def _cell(text: str) -> str:
    return " ".join(str(text).splitlines()).replace("|", "\\|")


def table(header: list[str], rows: list[list[str]]) -> list[str]:
    lines = ["| " + " | ".join(_cell(h) for h in header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    lines += ["| " + " | ".join(_cell(c) for c in r) + " |" for r in rows]
    return lines + [""]


def _k(row: dict) -> str:
    """The number of workouts the instance had: as the worker counted it, else as requested."""
    if row.get("workouts") is not None:
        return str(row["workouts"])
    return "—" if row["k"] is None else str(row["k"])


def _mix(row: dict) -> str:
    """Workouts per sport group, as the worker counted them."""
    by_sport = row.get("workouts_by_sport")
    return "—" if not by_sport else ", ".join(f"{sport} {n}" for sport, n in by_sport.items())


def _boxes(boxes: dict | None) -> str:
    return "" if not boxes else f"boxes: fitness {boxes['fitness']:g}, fatigue {boxes['fatigue']:g}"


def _engine(row: dict) -> str:
    name = ENGINES.get(row["engine"], row["engine"])
    scale = row.get("eps_scale")
    if row["engine"] not in ("batch", "reference") or scale is None:
        return name
    boxes = _boxes(row.get("eps_boxes"))
    return f"{name}, ε scale {scale:g}" + (f" ({boxes})" if boxes else "")


def _ratio(x: float | None) -> str:
    return "—" if x is None else sig3(x)


# ---------------------------------------------------------------- sections

def _header(r: dict) -> list[str]:
    m = r["machine"]
    kind = ("This was a quick run: smaller sizes than the full report, for checking the generator, not for judging speed."
            if r["quick"] else "This was a full-size run.")
    dirty = " with uncommitted changes" if m.get("uncommitted_changes") else ""
    cpu = m.get("cpu_model") or m["processor"] or "unknown"
    numpy = f", NumPy {m['numpy']}" if m.get("numpy") else ""
    return ["# StrideOpt benchmark report", "",
            f"- Commit: {m['commit']}{dirty}", f"- Date: {m['date']}",
            f"- Machine: {m['platform']}; processor {cpu}; {m['cpu_count']} logical CPUs; "
            f"Python {m['python']}{numpy}",
            f"- Timeout per measurement: {r['timeout_s']:g} s", f"- {kind}", ""]


def _reproduce(r: dict) -> list[str]:
    cmd = "uv run python -m benchmarks.report" + (" --quick" if r["quick"] else "")
    if r["timeout_s"] != DEFAULT_TIMEOUT_S:
        cmd += f" --timeout {r['timeout_s']:g}"
    return ["## How to reproduce", "", "```", cmd, "```", ""]


def _fit_line(fit: dict | None) -> str:
    if fit is None:
        return "Linear fit: fewer than three runs finished: no fit."
    return (f"Linear fit over {fit['points']} finished runs: run time ≈ {sig3(fit['intercept'])} s + "
            f"{sig3(fit['slope'])} s · days, R² = {fit['r2']:.3f}. It describes these points only and is not extrapolated.")


def _measured(x: dict) -> list[str]:
    return ([secs(x["runtime_s"]), mem(x["peak_rss_mb"]), count(x["max_labels"]), count(x["total_labels"])]
            if x["ok"] else [x["note"], "", "", ""])


def _length_table(title: str, block: dict, physio: bool) -> list[str]:
    rows = []
    for x in block["rows"]:
        rows.append([str(x["days"]), _k(x)] + ([_mix(x)] if physio else []) + [_engine(x)] + _measured(x))
    base = block.get("without_search")
    if base is not None:
        rows.append([str(base["days"]), _k(base)] + ([_mix(base)] if physio else [])
                    + ["the same process without the search"]
                    + (["no search", mem(base["peak_rss_mb"]), "—", "—"] if base["ok"] else [base["note"], "", "", ""]))
    header = ["days", "workouts (K)"] + (["workouts by sport"] if physio else []) + [
        "engine", "run time", "peak memory", "max labels", "total labels"]
    return [f"**{title}**", ""] + table(header, rows) + [_fit_line(block["fit"]), ""]


def _section1(r: dict) -> list[str]:
    s = r["scaling"]
    sixteen = any(x["days"] == TARGET_DAYS for x in s["block_length_physio"]["rows"])
    out = ["## 1. Run time and memory against block length", "",
           "Each row is one run in a fresh process. Run time is the search call only: it leaves out building the "
           "instance, so it is not the time to produce a plan (section 5 gives that for one plan). Memory is the "
           "peak resident memory of the measuring process (interpreter, NumPy and instance building included). The "
           "row \"the same process without the search\" builds the instance of the table's smallest row the same "
           "way and stops before searching; its peak memory is what a measuring process uses without a search.", ""]
    out += _length_table("PhysioModelV1", s["block_length_physio"], physio=True)
    if sixteen:
        out += [f"The {TARGET_DAYS}-day row is a 16-week block; its run time is the search alone.", ""]
    return out + _length_table("Toy model", s["block_length_toy"], physio=False)


def _section2(r: dict) -> list[str]:
    rows = []
    for x in r["scaling"]["catalogue_size"]["rows"]:
        rows.append([_k(x), _mix(x), str(x["days"]), _engine(x)] + _measured(x))
    return ["## 2. Run time against catalogue size", "",
            "PhysioModelV1, block length fixed, the number of workouts offered (K) varied. An instance with K "
            "workouts holds rest plus K − 1 workouts taken round-robin across the catalogue's sports, in catalogue "
            "order within each sport; the column \"workouts by sport\" gives what each run actually had.", ""] + table(
        ["workouts (K)", "workouts by sport", "days", "engine", "run time", "peak memory", "max labels",
         "total labels"], rows)


def _describe_engine(x: dict) -> str:
    mix = f", workouts by sport: {_mix(x)}" if x.get("workouts_by_sport") else ""
    return f"{_engine(x)} ({x['model']} model, {x['days']} days, K = {_k(x)}{mix})"


def _agreement(c: dict) -> list[str]:
    tol = f"{speedup.REL_TOL:g}"
    if c["same_algorithm"]:
        if c["same_answer"]:
            return [f"- The two engines returned the same answer: identical schedules, and the same qualified "
                    f"flag, total cost and predicted time (cost and time to a relative {tol})."]
        what = [w for w, same in (("schedules", c["same_schedule"]),
                                  ("qualified flag, total cost or predicted time", c["same_values"])) if not same]
        return ["- The two engines did not return the same answer: their " + " and ".join(what) + " differed."]
    values = ("agreed" if c["same_values"] else "did not agree")
    return [f"- Compared: qualified flag, total cost and predicted time (cost and time to a relative {tol}); the "
            f"two engines {values} on them.",
            "- Their schedules were identical." if c["same_schedule"] else "- Their schedules differed."]


def _section3(r: dict) -> list[str]:
    out = ["## 3. Speed-up", "",
           "Each ratio is a single comparison on the stated instance and says nothing about other instances.", ""]
    for c in r["speedup"]["rows"]:
        a, b = c["first"], c["second"]
        out += [f"**{c['instance']}**", ""]
        for label, x in (("A", a), ("B", b)):
            line = f"- Engine {label}: {_describe_engine(x)}."
            if not x["ok"]:
                line += f" Did not finish: {x['note']}"
            elif x["engine"] == "brute_force":
                k = x.get("workouts") or x["k"]
                full = f"{k ** x['days']:,}" if k is not None else "—"
                line += (f" Schedules that passed every rule (schedules_evaluated): {count(x['schedules_evaluated'])}; "
                         f"size of the full space K^D = {k}^{x['days']} = {full}.")
            out.append(line)
        if not c["ok"]:
            out += [f"- {c['note']}", ""]
            continue
        timing = f"- On this instance, engine A took {secs(a['runtime_s'])} and engine B took {secs(b['runtime_s'])}"
        if c["ratio"] is None:
            out.append(timing + "; engine B's timer read 0 s, so there is no ratio (A/B = —).")
        else:
            shown = sig3(c["ratio"])
            if float(shown) == 1:
                verdict = "- The two engines took about the same time on this instance."
            elif float(shown) < 1:
                verdict = (f"- Engine B ({ENGINES.get(b['engine'], b['engine'])}) was slower than engine A on this "
                           "instance; this is not a speed-up.")
            else:
                verdict = "- Engine B was faster than engine A on this instance."
            out += [timing + f" (A/B = {shown}).", verdict]
            if c["instance"] == "physio_exact_vs_brute_force" and float(shown) < 1:
                out.append(f"- Exact mode's largest layer held {count(b['max_labels'])} labels; brute force evaluated "
                           f"{count(a['schedules_evaluated'])} schedules. On this instance dominance pruning removed "
                           "too few labels to pay for its own cost.")
        out += _agreement(c) + [""]
    return out


def _fmt_ratio(rng: dict | None, rows: list[dict], kind: str) -> str:
    """A cost-ratio range; when n = 0 the label states what the rows actually show."""
    if rng is None:
        return "—"
    if rng["n"] > 0:
        return f"{sig3(rng['min'])} to {sig3(rng['max'])} (n = {rng['n']})"
    done = [x for x in rows if x["ok"] and x["goal"] == kind]
    if not done:
        return "no case finished"
    if not any(x["brute_force"]["qualified"] and x["eps"]["qualified"] for x in done):
        if kind == "just_inside" and not any(x["eps"]["qualified"] for x in done):
            return "ε never qualified"
        return "no case with both qualified"
    return "optimum costs zero in every case"


def _instance_text(inst: dict) -> list[str]:
    athletes = []
    for name, changes in inst["athletes"].items():
        rw = changes.get("recent_weekly_hours")
        athletes.append(f"{name}: " + ("the profile's own recent training" if rw is None else
                        "recent weekly hours " + ", ".join(f"{k} {v:g}" for k, v in rw.items())))
    goals = []
    for kind, g in inst["goals"].items():
        base = "t* (brute force's best time)" if g["base"] == "t_star" else "ε-mode's own best time at that scale"
        goals.append(f"{kind}: {base} {g['offset_s']:+g} s")
    return ["**Instance.**", "",
            f"- Block: {inst['days']} training days from {inst['block_start_date']}, race day {inst['race_date']}.",
            f"- Workouts: {', '.join(inst['workout_ids'])}.",
            "- Athletes (they differ only in recent training volume): " + "; ".join(athletes) + ".",
            "- Goal kinds: " + "; ".join(goals) + ".",
            "- ε scales: " + ", ".join(f"{s:g}" for s in inst["eps_scales"]) + ".", ""]


EPS_HEADER = ["athlete", "goal", "ε scale", "goal time", "t*", "brute force: qualified, time, sessions",
              "ε: qualified, time, sessions", "ε time − brute-force time (s)", "cost ratio (ε / brute force)",
              "brute force run time", "ε run time", "note"]


def _eps_rows(rows: list[dict]) -> list[str]:
    body = []
    for x in rows:
        head = [x["athlete"], x["goal"], f"{x['eps_scale']:g}"]
        if not x["ok"]:
            body.append(head + [x["note"]] + [""] * (len(EPS_HEADER) - len(head) - 1))
            continue
        bf, e = x["brute_force"], x["eps"]
        body.append(head + [day_s(x["goal_seconds"]), day_s(x["t_star_seconds"]),
                            f"{'yes' if bf['qualified'] else 'no'}, {day_s(bf['predicted_seconds'])}, {bf['sessions']} sessions",
                            f"{'yes' if e['qualified'] else 'no'}, {day_s(e['predicted_seconds'])}, {e['sessions']} sessions",
                            day_s(x["time_lost_s"]), "—" if x["cost_ratio"] is None else sig3(x["cost_ratio"]),
                            secs(x["brute_force_runtime_s"]), secs(x["eps_runtime_s"]), x["note"]])
    return table(EPS_HEADER, body)


def _section4(r: dict) -> list[str]:
    g = r["eps_gap"]
    all_rows = g["rows"]
    out = ["## 4. ε-mode against the optimum", "",
           "Two parts: ε-mode against brute force on small PhysioModelV1 blocks, and ε-mode against exact mode on "
           "ToyModel instances (decision M4-9). The ε rows against brute force are the two-run search plans use: "
           "today's cheapest-label-per-box search, and, when its plan misses the goal, a second search that keeps "
           "the fittest label per box, then the final pick between the two.", "",
           "### ε-mode against brute force on PhysioModelV1 blocks", ""]
    bad = {s: v["truth_violations"] for s, v in g["summary"].items() if v["truth_violations"] > 0}
    if bad:
        out += ["**WARNING: truth violations. " + "; ".join(
            f"scale {s}: {n} case(s)" for s, n in bad.items()) + " in which ε-mode beat brute force on the objective, "
            "which brute force as the truth makes impossible. The numbers in this section cannot be relied on until "
            "this is explained.**", ""]
    out += _instance_text(g["instance"])
    rows = []
    for scale, s in g["summary"].items():
        fn = s["just_inside_false_not_qualified"]
        ji = s["cost_ratio"]["just_inside"]
        mine = [x for x in all_rows if f"{x['eps_scale']:g}" == scale]
        rows.append([scale, "—" if s["tightest_goal_margin_s"] is None else day_s(s["tightest_goal_margin_s"]),
                     span(s["far_time_lost_s"], day_s), _fmt_ratio(s["cost_ratio"]["eps_reachable"], mine, "eps_reachable"),
                     _fmt_ratio(ji, mine, "just_inside"), f"{fn['count']} of {fn['of']}",
                     _fmt_ratio(s["cost_ratio"]["easy"], mine, "easy"), str(s["truth_violations"])])
    out += ["**Summary by ε scale.** Tightest goal margin: seconds above the best achievable time that ε-mode still met "
            "on every case. Time lost: ε-mode's predicted time minus brute force's, on goals out of reach. Cost ratio: "
            "ε-mode's total cost over brute force's, over the cases where both engines qualified and the optimum's cost "
            "is above zero; a zero-cost optimum has no ratio and shows \"—\" in the table.", ""]
    out += table(["ε scale", "tightest goal margin", "time lost on out-of-reach goals", "cost ratio, eps_reachable",
                  "cost ratio, just_inside", "just_inside goals ε missed", "cost ratio, easy", "truth violations"], rows)
    margin = g["instance"]["goals"]["just_inside"]["offset_s"]
    out += [f"The goal is used only in the final selection, so ε-mode misses a just-inside goal exactly when its time "
            f"lost on the out-of-reach goal (same athlete, same scale) exceeds the {margin:g}-second margin. The "
            f"just_inside count is not an independent result.", ""]
    out += ["**All rows.**", ""] + _eps_rows(g["rows"])
    out += ["The column \"ε time − brute-force time (s)\" compares the two engines' schedules for the same goal. On a "
            "`far` row brute force's time is the best achievable time, so the value is the time ε-mode lost. On the "
            "other rows brute force returns the cheapest schedule that meets the goal, not the fastest; a negative "
            "value there means ε-mode's schedule was faster than that one, at a higher cost wherever the cost ratio "
            "is above 1, and is not a gain.", ""]
    return out + _toy_part(g["toy_vs_exact"])


TOY_HEADER = ["days", "workouts (K)", "ε scale (box sizes)", "exact: qualified, cost, time",
              "ε: qualified, cost, time", "cost ratio (ε / exact)", "ε time − exact time (s)", "exact run time",
              "ε run time", "exact max labels", "ε max labels", "same schedule", "truth violated", "note"]


def _toy_outcome_cell(o: dict) -> str:
    return f"{'yes' if o['qualified'] else 'no'}, {o['total_cost']:g}, {day_s(o['predicted_seconds'])}"


def _toy_part(t: dict) -> list[str]:
    out = ["### ε-mode vs exact mode on ToyModel instances", "",
           "The ToyModel is a search test model, so this part shows how ε-merging behaves in the search and says "
           "nothing about PhysioModelV1 plans. Exact mode is the truth in this part. Each row solves one toy "
           "instance in exact mode and in ε-mode, in one fresh process.", ""]
    violations = sum(1 for x in t["rows"] if x["truth_violated"])
    if violations:
        out += [f"**WARNING: truth violations in {violations} row(s): ε-mode beat exact mode on the objective, which "
                "exact mode as the truth makes impossible. The numbers in this part cannot be relied on until this is "
                "explained.**", ""]
    scales = {}
    for x in t["rows"]:
        scales.setdefault(f"{x['eps_scale']:g}", x["eps_boxes"])
    out += ["ε scales used and the box sizes they stand for: " + "; ".join(
        f"scale {s} = {_boxes(b) or 'box sizes not recorded'}" for s, b in scales.items()) + " (fitness and "
        "fatigue in the ToyModel's own units).", ""]
    body = []
    for x in t["rows"]:
        head = [str(x["days"]), str(x["k"]), f"{x['eps_scale']:g} ({_boxes(x['eps_boxes'])})"]
        if not x["ok"]:
            body.append(head + [x["note"]] + [""] * (len(TOY_HEADER) - len(head) - 1))
            continue
        ex, e = x["exact"], x["eps"]
        body.append(head + [_toy_outcome_cell(ex), _toy_outcome_cell(e), _ratio(x["cost_ratio"]),
                            day_s(x["time_diff_s"]), secs(ex["runtime_s"]), secs(e["runtime_s"]),
                            count(ex["max_labels"]), count(e["max_labels"]), "yes" if x["same_schedule"] else "no",
                            "yes" if x["truth_violated"] else "no", x["note"]])
    out += table(TOY_HEADER, body)
    out += ["Cost ratio: ε-mode's total cost over exact mode's, when both qualified and exact mode's cost is not zero "
            "(otherwise \"—\"). A row is a truth violation when ε-mode qualified and exact mode did not, or both "
            "qualified and ε-mode's cost was lower. When exact mode qualified it returned the cheapest schedule that "
            "meets the goal, not the fastest, so a negative \"ε time − exact time\" on such a row means ε-mode's "
            "schedule was faster than that one and is not a gain.", ""]
    return out




def _section5(r: dict) -> list[str]:
    d = r["diagnostics"]
    out = ["## 5. Plan diagnostics for the reference athlete", ""]
    if not d["ok"]:
        return out + [d["note"], ""]
    t = d["taper"]
    out += [f"Profile {d['profile']}: {d['days']} days in {len(d['weekly_hours'])} calendar weeks. ε scale used: "
            f"{d['eps_scale']:g}; retries: {d['retries']}. One plan, one run: {secs(d['runtime_s'])}, peak memory "
            f"{mem(d['peak_rss_mb'])} (whole measuring process). The run time is the whole of make_plan: preparing "
            f"the inputs, the search, any retries and the replay check.",
            _target_sentence(d),
            f"Predicted finish {day_s(d['predicted_finish_seconds'])}; goal {day_s(d['goal_seconds'])}; starting "
            f"estimate (each sport's split at its day-0 z, which is the potential its benchmark or the missing-benchmark "
            f"rule gives, less the training deficit and the race-day carry-over, plus the median transition times) "
            f"{day_s(d['baseline_finish_seconds'])}; goal {'met' if d['qualified'] else 'not met'}.", ""]
    sessions = {s["week_start"]: s["sessions"] for s in d["sessions_per_week"]}
    out += table(["week starting", "hours", "ceiling hours", "sessions"],
                 [[w["week_start"], f"{w['hours']:.1f}", f"{w['ceiling_hours']:.1f}", str(sessions.get(w["week_start"], "—"))]
                  for w in d["weekly_hours"]])
    out += ["Share of training minutes by sport: " + ", ".join(f"{k} {v:.1%}" for k, v in d["sport_share"].items()) + ".", ""]
    if t["final_week_fraction_of_peak"] is None:
        out += ["Taper: no week of this plan has any training, so there is no peak week and no taper to report."]
    else:
        out += [f"Taper: final week {t['final_week_hours']:.1f} h against a peak week of {t['peak_week_hours']:.1f} h "
                f"(fraction {sig3(t['final_week_fraction_of_peak'])}). The reporting threshold is {t['threshold']:g}: a "
                f"plan is reported as tapering when the final week's hours are below that fraction of the peak "
                f"week's. Taper {'present' if t['present'] else 'not present'} by that rule."]
    if t["final_week_days"] < 7:
        out.append(f"The final week is partial: it has {t['final_week_days']} days, not 7.")
    out += [f"Longest run of rest days: {d['longest_rest_run_days']}; longest run of days without rest: "
            f"{d['days_without_rest_longest_run']}."]
    a = d.get("acute_chronic")
    if a is None:
        out.append("Acute:chronic ratio: not measured in this run.")
    else:
        out.append(f"Acute:chronic ratio (spec §6.3; each day's largest over the fatigue components): largest "
                   f"{_acwr(a['largest_ratio'])}; {_cap_definition(a)}: {a['days_at_cap']}; days above acwr_soft "
                   f"({a['acwr_soft']:g}): {a['days_above_soft']}.")
    return out + [""]


def _acwr(x: float | None) -> str:
    """An acute:chronic ratio to three decimals, so a ratio just under the cap does not print as the cap."""
    return "—" if x is None else f"{x:.3f}"


def _cap_definition(a: dict) -> str:
    """How a day at the cap is counted, with the numbers it was counted against."""
    return (f"days at the cap (ratio ≥ {a['at_cap_fraction']:g} × acwr_max = "
            f"{a['at_cap_fraction'] * a['acwr_max']:g})")


LOAD_HEADER = ["athlete", "predicted finish", "goal met", "total hours", "largest ratio", "days at the cap",
               "days above acwr_soft", "run time"]


def _section6(r: dict) -> list[str]:
    out = ["## 6. Training-load regression cases: the acute:chronic ratio", ""]
    g = r.get("load_rules")
    if g is None:
        return out + ["Not measured in this run.", ""]
    rows = g["rows"]
    out += [f"The athletes of the training-load rules design (defined in `benchmarks/load_rules.py`, the cases of "
            f"`tests/integration/test_training_rules.py`), each planned once in a fresh process with the production "
            f"configuration at ε scale {g['eps_scale']:g}, as the API plans them. Each day's ratio is the largest "
            f"acute:chronic ratio over the fatigue components (spec §6.3): the fatigue after the day over the "
            f"steady-state fatigue of the chronic load before it, or acwr_floor if larger. A day is counted at the "
            f"cap when its ratio is at least {g['at_cap_fraction']:g} × acwr_max ({g['acwr_max']:g}), i.e. "
            f"≥ {g['at_cap_fraction'] * g['acwr_max']:g}; the soft cost starts above acwr_soft ({g['acwr_soft']:g}). "
            f"Run time is make_plan plus preparing the inputs again for the ratio replay.", ""]
    if list(g["planned"]) != list(g["cases"]):
        skipped = [c for c in g["cases"] if c not in g["planned"]]
        out += ["This quick run planned a reduced set: " + ", ".join(g["planned"]) + "; not planned: "
                + ", ".join(skipped) + ".", ""]
    body = []
    for x in rows:
        if not x["ok"]:
            body.append([x["case"], x["note"]] + [""] * (len(LOAD_HEADER) - 2))
            continue
        body.append([x["case"], day_s(x["predicted_finish_seconds"]), "yes" if x["qualified"] else "no",
                     f"{x['total_hours']:g}", _acwr(x["largest_ratio"]), str(x["days_at_cap"]),
                     str(x["days_above_soft"]), secs(x["runtime_s"])])
    out += table(LOAD_HEADER, body)
    done = sum(1 for x in rows if x["ok"])
    sentence = f"{load_rules.plans_at_cap(rows)} of {done} plans reach the {g['acwr_max']:g} cap"
    if done < len(rows):
        sentence += f" ({len(rows) - done} of {len(rows)} did not finish)"
    return out + [sentence + ": at least one day at the cap as defined above.", ""]


def _target_sentence(d: dict) -> str:
    """The spec's latency target against the end-to-end time of this plan, when its block is 16 weeks."""
    weeks = len(d["weekly_hours"])
    if weeks != TARGET_WEEKS:
        return ("Spec latency target (a 16-week block in about one minute): not measured in this run; this plan's "
                f"block is {weeks} calendar weeks.")
    verdict = "met" if d["runtime_s"] <= TARGET_RUNTIME_S else "not met"
    return (f"Spec latency target (a 16-week block in about one minute, {TARGET_RUNTIME_S:g} s): this plan's block is "
            f"{TARGET_WEEKS} calendar weeks ({d['days']} days); make_plan took {secs(d['runtime_s'])}, target {verdict}.")


def _session_scales(rows: list[dict], athlete: str, more: bool) -> list[str]:
    """The ε scales at which, on a `far` goal, ε-mode scheduled more (or fewer) sessions than brute force."""
    found = []
    for x in rows:
        if x["ok"] and x["goal"] == "far" and x["athlete"] == athlete and (
                x["eps"]["sessions"] > x["brute_force"]["sessions"] if more else
                x["eps"]["sessions"] < x["brute_force"]["sessions"]):
            scale = f"{x['eps_scale']:g}"
            if scale not in found:
                found.append(scale)
    return found


def _at(scales: list[str]) -> str:
    return ("at ε scale " if len(scales) == 1 else "at ε scales ") + ", ".join(scales)


SYNTHETIC_FIELD_LINE = ("Every predicted time here is computed against the synthetic fixture's field of finishers, "
                        "not real race results.")


def _closing(r: dict) -> list[str]:
    inst = r["eps_gap"]["instance"]
    out = ["## What these numbers do not show", "",
           "- Every model parameter is an unfitted placeholder (see model_provenance), so section 5 describes the "
           "machinery, not good training.",
           "- Run times are single runs on one machine; they are not averaged and vary between runs.",
           f"- Section 4's first part uses brute force as the truth, so it covers only a block of {inst['days']} "
           f"training days with {len(inst['workout_ids'])} workouts. It says nothing measured about the ε gap on "
           "full-length PhysioModelV1 blocks.",
           "- The spec's latency target (a 16-week block in about a minute) is compared in section 5 against one "
           "measured make_plan run; nothing here is extrapolated.",
           f"- Section 4's first part measures {len(inst['athletes'])} athletes that differ only in recent training volume, on one "
           f"{inst['days']}-day block with {len(inst['workout_ids'])} workouts. It supports no rate, no claim about 16-week blocks, and no claim that a finer scale is "
           "always better."]
    rows = r["eps_gap"]["rows"]
    more, fewer = _session_scales(rows, "untrained", True), _session_scales(rows, "trained", False)
    if more and fewer:
        out.append(f"- In section 4, on the out-of-reach (`far`) goals, ε-mode scheduled more sessions than the "
                   f"optimum for the untrained athlete ({_at(more)}) and fewer for the trained one ({_at(fewer)}); "
                   "\"under-trains\" is not a general description.")
    out.append("- Peak memory is the whole measuring process, not the search alone.")
    out.append("")
    out.append(SYNTHETIC_FIELD_LINE)
    return out + [""]


def render(results: dict) -> str:
    """The report as Markdown; a pure function of `results`."""
    parts = (_header(results) + _reproduce(results) + _section1(results) + _section2(results) + _section3(results)
             + _section4(results) + _section5(results) + _section6(results) + _closing(results))
    return "\n".join(parts)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m benchmarks.report", description=__doc__)
    ap.add_argument("--quick", action="store_true", help="small sizes, for checking the generator")
    ap.add_argument("--timeout", type=float, default=None, metavar="S",
                    help="seconds allowed per measurement (default 900)")
    ap.add_argument("--out", default=None, metavar="PATH",
                    help="Markdown report path, relative to the current directory "
                         "(default: the repository's benchmarks/report.md)")
    ap.add_argument("--json", default=None, metavar="PATH",
                    help="also write the raw results as JSON (relative to the current directory)")
    ap.add_argument("--from-json", default=None, metavar="PATH",
                    help="render results saved earlier with --json instead of measuring (no --quick/--timeout)")
    args = ap.parse_args(argv)
    if args.from_json:
        if args.quick or args.timeout is not None:
            ap.error("--from-json renders saved results; it cannot be combined with --quick or --timeout")
        results = json.loads(Path(args.from_json).read_text(encoding="utf-8"))
    else:
        results = build(args.quick, DEFAULT_TIMEOUT_S if args.timeout is None else args.timeout,
                        progress=lambda msg: print(msg, file=sys.stderr, flush=True))
    out = DEFAULT_OUT if args.out is None else Path(args.out)
    if args.json:                       # the measurements are saved before anything can fail in rendering
        Path(args.json).write_text(json.dumps(results, indent=2), encoding="utf-8")
    try:
        text = render(results)
    except Exception as exc:
        if args.json or args.from_json:
            raise
        saved = out.with_name(out.stem + ".unrendered.json")
        saved.write_text(json.dumps(results, indent=2), encoding="utf-8")
        raise RuntimeError(f"rendering the report failed; the results were saved to {saved} "
                           f"(render them with --from-json once fixed)") from exc
    out.write_text(text, encoding="utf-8")
    print(f"wrote {out}", file=sys.stderr)


if __name__ == "__main__":
    main()
