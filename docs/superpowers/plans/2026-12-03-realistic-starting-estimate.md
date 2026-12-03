# Realistic Starting Estimate Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An athlete who has not trained for a sport starts below what their short test suggests and must train to close the gap; a sport with no benchmark starts as a beginner's; a weak earlier leg slows a later leg.

**Architecture:** One new module, `engine/optimiser/model/readiness.py`, computes two steady-state fitness vectors (at the athlete's recent weekly hours and at the event's reference weekly hours) and the race-day carry-over penalty. `profile/baseline.py` uses it to report potential and starting splits; `PhysioModelV1` uses it for the floor, the race prediction and the ε box range. The model's state, its step and the two searches do not change.

**Tech Stack:** Python 3.12, uv, pydantic v2, PyYAML, NumPy, pytest + hypothesis. No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-03-realistic-starting-estimate-design.md` (the approved design; it amends `docs/spec.md` §5.2 and §6.3, which stay binding for everything else).

## Global Constraints

- The model's state stays fitness per sport in scope followed by the fatigue components. No new state quantity.
- `engine/optimiser/search/dp.py`, `search/labels.py`, `search/brute_force.py`, `search/problem.py`, `search/batch.py`, `model/interface.py`, `model/toy.py` and `model/batch.py` do not change. `PhysioModelV1.step`, `overnight`, `step_batch`, `box_key`, `box_index_batch`, `box_count` and `dominates` keep their code.
- The model contract holds (spec §6.1: P1–P4, monotone overnight, dominance): more fitness is never slower, more fatigue never faster. The batch search must still reproduce the reference search exactly (decision M4-2).
- Every new number lives in `engine/optimiser/config/physio_v1.yaml` with `value`, `status: assumption` and `source`. No physiological constant in code (spec §0).
- An athlete with a benchmark for every sport and recent weekly hours at or above the reference keeps today's starting estimate, to the second.
- For fixed benchmarks (including a missing one), raising any recent weekly hours never slows the starting estimate.
- Same input, same output, every run.
- The API response keeps its shape; `baseline_finish_seconds` keeps its name and carries the new starting estimate.
- The repository owner is the only author: commit messages carry no `Co-Authored-By` line and no other attribution trailer.
- Work on branch `realistic-starting-estimate` only. Do not push.

## Review Focus

1. **A weak, untrained athlete whose start falls below the slowest 1 % of the field** (z below −2.33): planning must not raise; the starting split is the curve's slowest time; the sport is flagged `clamped`. Tests in Task 2 (the baseline, and a model that builds and predicts).
2. **0 recent hours in every sport, with every benchmark present:** fitness is 0 everywhere, so every shortfall is 1; no division by zero, and the estimate is finite. Test in Task 1.
3. **A configuration that cannot be used:** an event type with no `reference_weekly_hours` entry, a sport missing from its entry, or a carry-over from a sport whose reference fitness is 0. Each is a `ConfigError` naming the parameter and the event type or sport, and the `plan` command prints it as a one-line message, not a traceback. Tests in Task 1 (errors) and Task 3 (command).
4. **An athlete far above the reference volume:** the estimate equals today's; there is no bonus from a negative shortfall. Test in Task 2.
5. **The two searches on an under-trained athlete:** the batch search and the reference search return the same labels and schedule for a profile with 0 recent hours and a missing benchmark, where box ranges are much wider than before. Test in Task 2.

---

### Task 1: Readiness — reference volume, steady-state levels, carry-over

**Files:**
- Create: `engine/optimiser/model/readiness.py`
- Modify: `engine/optimiser/config/physio_v1.yaml` (three new parameters)
- Modify: `tests/physio_fixtures.py` (`PINNED` gains the three parameters at the values below)
- Test: `tests/unit/test_readiness.py`

**Interfaces:**
- Consumes: `optimiser.model.response.gain_curve(params, sport) -> GainCurve`, `steady_state_fitness(curve, decay, daily_stimulus) -> float`; `optimiser.config.loader.Config.value(name)`, `ConfigError`; `optimiser.events.types.EventType` (`.name`, `.sports` in race order); `optimiser.profile.schema.RecentWeeklyHours` (attributes `swim`, `bike`, `run`).
- Produces:

```python
@dataclass(frozen=True)
class Readiness:
    sports: tuple[Sport, ...]                  # the event's sports, in race order
    now: tuple[float, ...]                     # steady-state fitness at the athlete's recent weekly hours
    reference: tuple[float, ...]               # steady-state fitness at the event's reference weekly hours
    carryover: tuple[tuple[float, ...], ...]   # carryover[earlier][later], z; 0.0 where nothing is configured

    def deficit(self) -> tuple[float, ...]:
        """max(0, reference − now) per sport."""

    def carryover_penalty(self, fitness: Sequence[float]) -> tuple[float, ...]:
        """Per sport s: Σ over earlier sports t of carryover[t][s] · max(0, 1 − fitness[t] / reference[t])."""

def steady_state_levels(sports: tuple[Sport, ...], weekly_hours: Mapping[str, float], config: Config) -> tuple[float, ...]
def compute_readiness(event: EventType, recent_weekly_hours: RecentWeeklyHours, config: Config) -> Readiness
```

New parameters in `physio_v1.yaml` (each `status: assumption`, with a `source` saying it is a placeholder, not validated, and what it means):

```yaml
reference_weekly_hours:
  value:
    ironman_70_3: {swim: 2, bike: 5, run: 3}
    marathon: {run: 5}
    half_marathon: {run: 4}
    10k: {run: 3}
beginner_z:
  value: -1.5
race_carryover_z:
  value:
    ironman_70_3: {swim: {bike: 0.1, run: 0.0}, bike: {run: 0.6}}
```

- [ ] **Step 1: Write the failing tests** in `tests/unit/test_readiness.py`, using `physio_config()` from `tests/physio_fixtures.py` and `event_type("ironman_70_3")` / `event_type("marathon")`:

```python
def test_levels_match_the_model_initial_fitness():
    # steady_state_levels must reproduce, bit for bit, the initial fitness PhysioModelV1 computes today
    m = tri_model()
    hours = physio_inputs().profile.recent_weekly_hours
    levels = steady_state_levels(m.sports, {s: getattr(hours, s) for s in m.sports}, physio_config())
    assert levels == m.initial_state()[:len(m.sports)]

def test_reference_for_the_70_3():
    r = compute_readiness(event_type("ironman_70_3"), RecentWeeklyHours(swim=1, bike=0, run=0), physio_config())
    assert r.sports == ("swim", "bike", "run")
    assert r.reference == pytest.approx((0.384, 0.660, 0.584), abs=1e-3)
    assert r.now == pytest.approx((0.243, 0.0, 0.0), abs=1e-3)
    assert r.deficit() == pytest.approx((0.141, 0.660, 0.584), abs=1e-3)

def test_carryover_penalty_for_the_reported_case():
    r = compute_readiness(event_type("ironman_70_3"), RecentWeeklyHours(swim=1, bike=0, run=0), physio_config())
    swim, bike, run = r.carryover_penalty(r.now)
    assert swim == 0.0
    assert bike == pytest.approx(0.1 * (1 - r.now[0] / r.reference[0]))
    assert run == pytest.approx(0.6)                      # bike shortfall is 1; swim→run is 0

def test_no_penalty_at_or_above_reference_fitness():
    r = compute_readiness(event_type("ironman_70_3"), RecentWeeklyHours(swim=9, bike=9, run=9), physio_config())
    assert r.deficit() == (0.0, 0.0, 0.0)
    assert r.carryover_penalty(r.now) == (0.0, 0.0, 0.0)

def test_zero_hours_everywhere_is_finite():
    r = compute_readiness(event_type("ironman_70_3"), RecentWeeklyHours(swim=0, bike=0, run=0), physio_config())
    assert r.now == (0.0, 0.0, 0.0)
    assert r.carryover_penalty(r.now) == pytest.approx((0.0, 0.1, 0.6))

def test_single_sport_event_has_no_carryover():
    r = compute_readiness(event_type("marathon"), RecentWeeklyHours(swim=0, bike=0, run=0), physio_config())
    assert r.sports == ("run",) and r.carryover == ((0.0,),) and r.carryover_penalty((0.0,)) == (0.0,)

def test_penalty_falls_as_fitness_rises():
    r = compute_readiness(event_type("ironman_70_3"), RecentWeeklyHours(swim=0, bike=0, run=0), physio_config())
    low, high = r.carryover_penalty((0.0, 0.1, 0.0)), r.carryover_penalty((0.0, 0.3, 0.0))
    assert high[2] < low[2]

@pytest.mark.parametrize("overrides, fragment", [
    ({"reference_weekly_hours": {"marathon": {"run": 5}}}, "ironman_70_3"),                       # event missing
    ({"reference_weekly_hours": {"ironman_70_3": {"swim": 2, "bike": 5}}}, "run"),                # sport missing
    ({"reference_weekly_hours": {"ironman_70_3": {"swim": 2, "bike": -1, "run": 3}}}, "bike"),    # negative
    ({"race_carryover_z": {"ironman_70_3": {"run": {"bike": 0.2}}}}, "run"),                      # later → earlier
    ({"race_carryover_z": {"ironman_70_3": {"bike": {"run": -0.1}}}}, "bike"),                    # negative
    ({"reference_weekly_hours": {"ironman_70_3": {"swim": 0, "bike": 5, "run": 3}}}, "swim"),     # carry-over from a sport with reference fitness 0
    ({"beginner_z": float("nan")}, "beginner_z"),
])
def test_unusable_configuration_is_a_config_error(overrides, fragment):
    with pytest.raises(ConfigError) as e:
        compute_readiness(event_type("ironman_70_3"), RecentWeeklyHours(swim=1, bike=1, run=1), physio_config(**overrides))
    assert fragment in str(e.value)
```

The `beginner_z` case: `compute_readiness` validates `beginner_z` (a finite number) even though Task 2 is its first user, so every unusable configuration fails in one place.

- [ ] **Step 2: Run** `uv run pytest tests/unit/test_readiness.py -q`. Expected: FAIL (module not found).

- [ ] **Step 3: Add the three parameters** to `physio_v1.yaml` and to `PINNED` in `tests/physio_fixtures.py`.

- [ ] **Step 4: Implement `readiness.py`.** `steady_state_levels` performs the operations `PhysioModelV1._set_initial_state` performs today, in the same order, so the results are bit-identical: daily stimulus per sport = `hours / 7 * recent_training.stimulus_per_hour`; effective stimulus for sport `s` = `sum(transfer[t][s] * daily[t] for t in range(n))`; then `steady_state_fitness(gain_curve(diminishing_returns, s), exp(-1 / fitness_tau_days[s]), effective[s])`. A sport absent from `weekly_hours` counts as 0 hours. `compute_readiness` validates the configuration as the tests require; a `race_carryover_z` with no entry for the event type means no carry-over.

- [ ] **Step 5: Run** `uv run pytest tests/unit/test_readiness.py tests/unit/test_config.py -q`. Expected: PASS. If a config test counts the parameters, update the count.

- [ ] **Step 6: Commit** — `feat: readiness — reference training volume, steady-state levels, race-day carry-over`.

---

### Task 2: Baseline and model — starting estimate, beginner rule, floor, carry-over, box range

Parts A and B are one task because one invariant ties them: with no fatigue, the model's prediction equals `baseline_finish_seconds`. The full suite is green only when both parts are in.

#### Part A: the baseline

**Files:**
- Modify: `engine/optimiser/profile/baseline.py`
- Modify: `engine/optimiser/profile/prepare.py` (pass the recent hours)
- Modify: `cli/data_commands.py` (`profile check` output)
- Test: `tests/unit/test_baseline.py`, `tests/unit/test_prepare.py`, `tests/integration/test_cli_data.py`

**Interfaces:**
- Consumes: Task 1's `compute_readiness`, `Readiness`.
- Produces:

```python
def compute_baseline(anchors: Anchors, distributions: EventDistributions, config: Config,
                     recent_weekly_hours: RecentWeeklyHours) -> Baseline

@dataclass(frozen=True)
class SportBaseline:
    sport: Sport
    z: float                         # day-0 z: potential_z − deficit_z − carryover_z (not clamped)
    split_s: float                   # always dist.z_to_time(z)  (decision M2-18 still holds)
    anchor: float
    extrapolated: bool
    clamped: bool
    benchmark_split_s: float | None
    potential_z: float               # what the benchmark (or the missing-benchmark rule) gives
    potential_split_s: float         # dist.z_to_time(potential_z)
    deficit_z: float                 # max(0, reference fitness − fitness now) for this sport
    carryover_z: float               # race-day carry-over at day-0 fitness

@dataclass(frozen=True)
class Baseline:
    sports: Mapping[Sport, SportBaseline]
    anchors: Anchors
    readiness: Readiness
```

Rules (design sections 2, 3 and 5):

- Measured sport: `potential_z = dist.time_to_z(benchmark_split)`, exactly today's `z`. `anchor` is the athlete's own anchor.
- Missing sport: `z_target = min(max(potential_z of measured sports) − missing_benchmark_z_penalty, beginner_z + readiness.reference[sport])`; then, as today, `potential_split_s = dist.z_to_time(z_target)` and `potential_z = dist.time_to_z(potential_split_s)`. `anchor = anchor_from_split_s(sport, dist.z_to_time(potential_z − deficit_z), event, config)`: the ability before race-day carry-over.
- Every sport: `deficit_z` from `readiness.deficit()`, `carryover_z` from `readiness.carryover_penalty(readiness.now)`, `z = potential_z − deficit_z − carryover_z`, `split_s = dist.z_to_time(z)`.
- `clamped`: true when the benchmark split lies outside the curve's 1–99 % range (today's rule), or `abs(z_target) > Z_MAX` for a missing sport (today's rule), or `abs(z) > Z_MAX`.
- No benchmark for any sport of the event stays the same `ValueError`.
- `prepare_inputs` passes `profile.recent_weekly_hours`; `baseline_finish_seconds` stays the sum of `split_s` plus the transitions.
- `profile check` adds `potential_z`, `potential_split_seconds`, `deficit_z` and `carryover_z` to each baseline entry.

- [ ] **Step 1: Write the failing tests.** In `tests/unit/test_baseline.py`, add a helper `HOURS = RecentWeeklyHours(swim=9, bike=9, run=9)` (above every reference) and pass it in the existing calls, whose assertions must then hold unchanged. Add:

```python
REPORTED = dict(anchors=Anchors(None, 5000 / 1440 * 0.94, 200 / 180),
                hours=RecentWeeklyHours(swim=1, bike=0, run=0))

def reported():
    return compute_baseline(REPORTED["anchors"], fixture_distributions("synthetic-703", "M", "18-24"),
                            physio_config(), REPORTED["hours"])

def test_the_reported_case_starts_as_the_design_predicts():
    b = reported().sports
    assert b["bike"].extrapolated and b["bike"].potential_z == pytest.approx(-0.84, abs=0.01)
    assert b["bike"].z == pytest.approx(-1.537, abs=0.005) and b["bike"].split_s == pytest.approx(12494, abs=5)   # 3:28:14
    assert b["run"].potential_split_s == pytest.approx(7345, abs=2)                                               # 2:02:25
    assert b["run"].z == pytest.approx(-0.944, abs=0.005) and b["run"].split_s == pytest.approx(8976, abs=5)      # 2:29:36
    assert b["swim"].split_s == pytest.approx(1846, abs=3)                                                        # 0:30:46
    assert b["bike"].split_s >= 3 * 3600 + 15 * 60 and b["run"].split_s >= 2 * 3600 + 20 * 60                     # acceptance 1

def test_beginner_anchor_is_the_ability_before_carryover():
    bike = reported().sports["bike"]
    dist = fixture_distributions("synthetic-703", "M", "18-24").segments["bike"]
    assert bike.anchor == pytest.approx(anchor_from_split_s("bike", dist.z_to_time(-1.5), event_type("ironman_70_3"), physio_config()), rel=1e-3)

def test_at_or_above_reference_nothing_changes():                       # acceptance 2, Review Focus 4
    dists = fixture_distributions("synthetic-703", "M", "18-24")
    at = compute_baseline(Anchors(250, 3.6, 0.87), dists, physio_config(), RecentWeeklyHours(swim=2, bike=5, run=3))
    far = compute_baseline(Anchors(250, 3.6, 0.87), dists, physio_config(), RecentWeeklyHours(swim=20, bike=20, run=20))
    for s in ("swim", "bike", "run"):
        assert at.sports[s].z == at.sports[s].potential_z == far.sports[s].z
        dist = dists.segments[s]
        assert at.sports[s].split_s == dist.z_to_time(dist.time_to_z(at.sports[s].benchmark_split_s))   # today's split_s

@given(hours=st.tuples(*[st.floats(0, 12)] * 3), extra=st.tuples(*[st.floats(0, 3)] * 3),
       missing=st.sampled_from([None, "bike", "swim"]))
def test_more_recent_hours_is_never_slower(hours, extra, missing):      # acceptance 3
    ...  # finish(hours + extra) <= finish(hours) + 1e-6, with the `missing` sport's anchor set to None

def test_no_jump_at_the_reference_volume_or_at_zero_hours():            # acceptance 4
    ...  # |finish(reference − 1e-6 h) − finish(reference + 1e-6 h)| < 1 s for each sport in turn;
    ...  # and for a missing bike benchmark: |finish(bike 0 h) − finish(bike 0.05 h)| < 60 s, and
    ...  # |finish(bike 0 h) − finish(bike 1e-6 h)| < 1 s

def test_a_marathon_runner_with_no_recent_running_starts_slower():       # acceptance 5
    ...  # split_s > benchmark_split_s on the marathon fixture, with recent run hours 0

def test_a_start_below_the_slowest_one_percent_is_capped_and_flagged():  # Review Focus 1
    ...  # Anchors(None, slow run, None), 0 hours: run.z < -Z_MAX, run.clamped, run.split_s == dist.quantiles[98]
```

`fixture_distributions(event_id, gender, age_group)` is a small helper added to `tests/physio_fixtures.py` that opens the fixture database (`fixture_db_path()`) and returns `get_event_distributions(...)` with the configured minimum counts.

In `tests/unit/test_prepare.py`: `baseline_finish_seconds` for the reported profile is `pytest.approx(23866, abs=10)` (6:37:46); replace the example profile's pinned 19156 with the value the new code gives, with a comment that the example athlete trains 1.5 / 4 / 2.5 hours against a reference of 2 / 5 / 3.

- [ ] **Step 2: Run** `uv run pytest tests/unit/test_baseline.py tests/unit/test_prepare.py -q`. Expected: FAIL (signature).

- [ ] **Step 3: Implement** the rules above in `baseline.py`, `prepare.py` and `cli/data_commands.py`.

- [ ] **Step 4: Run** `uv run pytest tests/unit/test_baseline.py tests/unit/test_prepare.py tests/integration/test_cli_data.py -q`. Expected: PASS. Tests that pin only the baseline are updated here. The full suite is run at the end of Part B.

- [ ] **Step 5a: Commit** — `feat: starting estimate from potential, recent training and a beginner rule` (the suite is not yet green; Part B follows in the same task).

#### Part B: the model

**Files:**
- Modify: `engine/optimiser/model/physio_v1.py` (`_set_initial_state`, `_set_race_and_boxes`, `race_splits`, parameter validation)
- Test: `tests/unit/test_physio_model.py`, `tests/property/test_physio_contract.py`, `tests/property/test_batch_search.py`, `tests/unit/test_plan.py`

**Interfaces:**
- Consumes: `inputs.baseline.sports[s].potential_z`, `.potential_split_s`, `.deficit_z`; Task 1's `compute_readiness`.
- Produces: `PhysioModelV1.readiness: Readiness` (computed from the model's own config, so the model stays self-consistent when a test overrides parameters). No other public change.

Rules:

- `_set_initial_state`: `readiness = compute_readiness(event, hours, config)`; initial fitness is `readiness.now`; `z_floor[s] = potential_z[s] − max(readiness.now[s], readiness.reference[s])`. Initial fatigue as today. For an athlete at or above the reference this is today's expression, `potential_z − fitness`.
- `race_splits`: `penalty = self.readiness.carryover_penalty(fitness)`; the sport's z is `z_floor[i] + fitness[i] − drag − penalty[i]`.
- `_set_race_and_boxes`, per sport with `start_z = potential_z − deficit_z`: `lo = dist.time_to_z(dist.z_to_time(start_z) * (1 + slower/100))`; `hi = dist.time_to_z(potential_split_s * (1 − faster/100))`; minutes per z taken at `start_z`. For an athlete at or above the reference these are today's values. The range does not depend on the block's length.

- [ ] **Step 5: Write the failing tests.**

```python
# tests/unit/test_physio_model.py
def test_without_fatigue_the_prediction_is_the_baseline_finish():        # existing test: must still pass, for the
    ...                                                                   # example athlete AND for the reported profile

def test_fifteen_weeks_of_rest_does_not_meet_the_reported_goal():         # acceptance 1
    inputs = reported_inputs()          # the reported profile, see below
    m = PhysioModelV1(inputs, physio_config())
    problem = build_problem(inputs, m)
    state, _ = replay(m, problem, ["rest"] * problem.num_days)
    assert m.race_performance(state) > 21600

def test_training_at_the_reference_reaches_the_potential():
    # fitness set to the reference vector, no fatigue: every measured sport's split equals its potential split
    ...

def test_a_weak_earlier_leg_slows_the_run():                              # acceptance 6
    # same benchmarks, recent bike hours 0 vs 5: the run split differs by more with the configured carry-over
    # than with physio_config(race_carryover_z={})
    ...

def test_trained_athlete_floor_and_boxes_are_unchanged():
    # recent hours 2 / 5 / 3 with all benchmarks: z_floor == potential_z − initial fitness, and default_eps(1.0)
    # equals the eps built from the pre-change formula written out in the test
    ...

def test_a_start_below_the_curve_still_builds_and_predicts():             # Review Focus 1
    ...
```

`reported_inputs()` goes in `tests/physio_fixtures.py`: the profile `{"goal_event_id": "synthetic-703", "goal_time_seconds": 21600, "block_start_date": "2026-12-03", "race_date": "2027-03-19", "weekly_hours_ceiling": 12, "gender": "M", "age_group": "18-24", "benchmarks": {"bike": null, "run": {"five_k_seconds": 1440}, "swim": {"css_400_seconds": 300, "css_200_seconds": 120}}, "recent_weekly_hours": {"swim": 1, "bike": 0, "run": 0}}` prepared against the fixture database with `physio_config()`. Also save it as `cli/examples/profile_703_untrained.json`.

In `tests/property/test_physio_contract.py`, add the reported profile's model to the models the contract properties run on. In `tests/property/test_batch_search.py`, add a comparison of `solve_batch` and `solve(mode="eps")` on the reported profile cut to a 10-day block (labels per layer, schedule, cost, predicted time all equal) — Review Focus 5.

- [ ] **Step 6: Run** the three test files. Expected: the new tests FAIL.

- [ ] **Step 7: Implement** the three rules.

- [ ] **Step 8: Run** `uv run pytest -q`. Tests that pin the example athlete's prediction or plan (for instance `tests/unit/test_plan.py`, `tests/integration/test_cli_plan.py`, `tests/integration/test_benchmarks.py`, `tests/api/`) now give different numbers: update each pin to the new value, and state old and new in the report. A pin may only move in the direction the design predicts (the example athlete is below the reference, so slower); anything else is a finding to report, not a pin to update.

- [ ] **Step 9: Commit** — `feat: model floor at the reference volume, race-day carry-over, wider box range`.

---

### Task 3: The reported case end to end, the command, the documents

**Files:**
- Test: `tests/integration/test_reported_case.py`
- Modify: `pyproject.toml` (a `slow` marker, only if Step 2 requires it)
- Modify: `docs/spec.md` (§5.2, §6.3), `docs/decisions.md`, `api/README.md` and `web/README.md` only where a statement is now false

**Interfaces:**
- Consumes: `make_plan(profile, session, config, catalogue, eps_scale=4.0)`; `cli/examples/profile_703_untrained.json` from Task 2.

- [ ] **Step 1: Write the test** (acceptance 8 and design section 6):

```python
def test_the_reported_case_gets_a_real_training_plan():
    result = plan_reported_case(eps_scale=4.0)
    full_weeks = [w for w in result.weekly_summary if is_full_week(w)]
    sessions = sessions_per_full_week(result)
    assert sum(sessions) / len(sessions) >= 3
    assert any(day.sport == "bike" for day in result.days)

def test_the_reported_plan_does_not_sit_in_an_edge_box():
    # replay the plan; on no day does floor + fitness for any sport fall outside the model's box range
    ...

def test_plan_command_reports_an_unusable_configuration_in_one_line(tmp_path):   # Review Focus 3
    # run `optimiser plan` with a config whose reference_weekly_hours lacks the event: exit code 2,
    # stderr is one line starting "optimiser: error:", stdout empty
    ...
```

- [ ] **Step 2: Run and time it.** `uv run pytest tests/integration/test_reported_case.py -q --durations=5`.
  - If the plan test takes more than 30 s: register a `slow` marker in `pyproject.toml`, mark the test, add `addopts = "-m 'not slow'"`, and document `uv run pytest -m slow` in the report.
  - If the first assertion fails: run the same plan at `eps_scale=1.0` and at `2.0` and record sessions per week and the predicted finish at each scale. If a finer scale passes, mark the test `xfail(strict=True)` with the reason "ε-mode under-training at scale 4, decision M3-16" and report the numbers. Do not change a placeholder to make it pass. If no scale passes, stop and report BLOCKED with the numbers.

- [ ] **Step 3: Record the outcome** for the report: for the reported case at ε scale 4 — predicted finish, whether 6:00 is met, the starting estimate, hours and sessions per week, share of minutes per sport, and the run time.

- [ ] **Step 4: Amend the documents.**
  - `docs/spec.md` §5.2 "Missing benchmarks": the rule of design section 3, labelled as the spec labels its neighbours, with a pointer to the design document.
  - `docs/spec.md` §6.3: the floor at the reference volume and the race-day carry-over, as two bullet points in the section's style.
  - `docs/decisions.md`: a new section "Realistic starting estimate [PROPOSED — flag in the PR]" in the table format of the M4 section, rows RS-1 … covering: the reference volume and its placeholders; the floor rule; the missing-benchmark formula and `beginner_z`; the carry-over and its placeholders; `baseline_finish_seconds` now includes carry-over at day-0 fitness; the box range from the starting split to 12 % faster than the potential; plans for already-trained athletes may change; the plan-level check is reported, not a gate; the capped slow end as a known limit. Amend M2-18 and M3-7 where their wording is now incomplete.

- [ ] **Step 5: Run** `uv run pytest -q`. Expected: PASS (slow tests excluded if marked), then the slow tests on their own if any.

- [ ] **Step 6: Commit** — `test: the reported case end to end` and `docs: spec and decisions for the realistic starting estimate`.

---

## After the tasks (controller)

- Regenerate `benchmarks/report.md` and `benchmarks/report.json` with `uv run python -m benchmarks.report --json benchmarks/report.json` (about an hour, in the background), read the report, and commit it unedited.
- Update `CLAUDE.md` on disk (it is untracked).
