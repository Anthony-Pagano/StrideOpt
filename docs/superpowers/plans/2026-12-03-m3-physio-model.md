# M3 — PhysioModelV1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the first physiological athlete model and connect it to the search, so that `optimiser plan --profile me.json --db events.sqlite` returns a dated training plan with predicted splits, absolute targets and the provenance of every model parameter.

**Architecture:** `PhysioModelV1` implements the six-method `AthleteModel` interface from M1, so the search (`engine/optimiser/search/`) is used unchanged. The model is built once per plan from M2's `PlanInputs` and the labelled `Config`; every number it uses comes from `physio_v1.yaml`. A new `planning` package turns a profile into a `PlanResult`: prepare inputs → build model → build `SearchProblem` → `solve` → replay the winning schedule → assemble the result.

**Tech Stack:** Python 3.12, uv, NumPy, pydantic v2, SQLAlchemy 2, PyYAML, pytest + hypothesis. No new dependency.

**Spec:** `docs/spec.md` — this plan implements §13 milestone M3: §6.3 (PhysioModelV1), the PhysioModelV1 part of §9's property tests, §7.4 (ε sizing), the `PlanResult` of §10.1 and the `plan` command of §3. Benchmarks and performance work are M4; the HTTP API is M5.

## Global Constraints

- Python 3.12. Dependencies stay as they are: NumPy, pydantic v2, SQLAlchemy ≥ 2.0, PyYAML ≥ 6, pytest, hypothesis.
- No physiological or modelling constant is hard-coded (spec §0). Every one is an entry in `engine/optimiser/config/physio_v1.yaml` with `value`, `status` and `source`. The model reads the `Config` once, in its constructor.
- Nothing under `engine/optimiser/search/` changes. `engine/optimiser/model/interface.py` and `toy.py` do not change.
- The model must satisfy the contract on `AthleteModel` (P1–P4, monotone `overnight`, reflexive and transitive `dominates`, finite cost, hashable `box_key`). A config under which it cannot is refused when the model is built.
- A model state is a flat tuple of floats: fitness per sport in scope (in the event type's sport order), then fatigue per component in scope. Components are `overall`, `legs`, and `upper` only when swim is in scope.
- The engine has no HTTP; JSON and CSV writing lives in `cli/`.
- Same input → same output, every run. No random number generator in `engine/`.
- Commit messages carry no `Co-Authored-By` line and no other attribution trailer.
- Work on branch `m3-physio-model`, created from `main`.
- Every [PROPOSED] item this plan adds (M3-1 … M3-14, Task 1) must be named in the PR description.

## Review Focus

Input classes the spec implies but does not spell out. Each has a test in the task named.

1. **A config that breaks the contract** (a gain curve steep enough that more fitness today means less tomorrow). Expected: refused when the model is built, with a `ConfigError` naming the parameter and the sport — never a silently wrong plan. → Task 3.
2. **An athlete with no recent training** (all recent hours zero). Expected: zero decayable fitness and zero fatigue, floor equal to the baseline, and a plan is still produced. → Tasks 3, 7.
3. **An athlete whose recent training puts fatigue above the caps.** Expected: rest stays feasible, sessions are infeasible until fatigue clears, nothing crashes. → Task 4.
4. **ε-mode finds no schedule although one may exist** (decision M1-10). Expected: automatic retry with a finer ε, then a clear error. → Task 7.
5. **A block of a single day, or shorter than a week.** Expected: a plan is produced; the partial week needs no session. → Tasks 7, 8.

## Verified design

The equations below were prototyped against the M2 fixture before this plan was written. With the config values of Task 1 and the example profile `cli/examples/profile_703.json`: 20,000 random dominating state pairs gave no contract violation, and exact-mode search equalled brute force on small instances. The numbers in the tasks' tests come from that prototype.

**State.** `sports` = the event type's sports. `components` = `("overall", "legs")` plus `"upper"` when swim is in scope. `λ_s = exp(−1 / fitness_tau_days[s])`, `μ_c = exp(−1 / fatigue_tau_days[c])`.

**Per workout w** (computed once, when the model is built), with `stim_t(w)` and `load_c(w)` the catalogue's numbers:

```
own_s(w) = stim_s(w)                                             for s in scope
eff_s(w) = Σ_{t in scope} transfer[t][s] · stim_t(w)             effective stimulus for sport s
```

**Step** from state (f, fat) with workout w:

```
f_s'    = λ_s · f_s + gain_s(eff_s(w), f_s)
f̄       = Σ_s own_s(w) · f_s / Σ_s own_s(w)        (pre-step fitness; relief = 1 when Σ own = 0)
relief  = 1 / (1 + fatigue_fitness_relief · f̄)
fat_c'  = μ_c · fat_c + load_c(w) · relief
feasible = w is rest, or
           ( own_s(w) ≤ session_tolerance.base[s] + session_tolerance.per_fitness_z[s] · f_s   for every s with own_s(w) > 0
             and fat_c' ≤ fatigue_cap[c]                                                       for every c in scope )
cost    = Σ_c fatigue_cost.weight[c] · (fat_c' / fatigue_cap[c]) ^ fatigue_cost.exponent
```

**Overnight** = the step with rest: `f_s' = λ_s · f_s`, `fat_c' = μ_c · fat_c`.

**Gain curves** (diminishing returns; k = `gain_per_stimulus`, φ = `scale_z`, p = `power_exponent`, m = `logistic_midpoint_z`):

| family | gain(s, f) | max slope: sup over f ≥ 0 of −∂gain/∂f |
|---|---|---|
| `exponential` | k · s · exp(−f / φ) | k · s / φ |
| `power` | k · s · (1 + f / φ)^(−p) | k · s · p / φ |
| `logistic` | k · s / (1 + exp((f − m) / φ)) | k · s / (4 · φ) |

Contract condition (P3), checked when the model is built: for every sport, `max_slope(largest eff_s over the workouts) ≤ λ_s`.

**Race.** `z_s = z_floor_s + f_s − Σ_c race_fatigue_penalty_z[s][c] · fat_c / fatigue_cap[c]`; `split_s = dist_s.z_to_time(z_s)`; total = Σ splits + Σ transition medians.

**Initial state** (steady-state assumption), with h = `recent_weekly_hours` and r = `recent_training`; hours in sports outside the event are ignored:

```
daily_s   = h_s / 7 · r.stimulus_per_hour                                   for s in scope
f0_s      = the fitness f solving  f · (1 − λ_s) = gain_s( Σ_{t in scope} transfer[t][s] · daily_t , f )
z_floor_s = baseline z_s − f0_s
ℓ_s       = daily_s / (1 + fatigue_fitness_relief · f0_s)
fat0_c    = Σ_s ℓ_s · factor_c[s] / (1 − μ_c)       factor_overall = 1, factor_legs = r.leg_factor, factor_upper = r.upper_factor
```

**ε boxes** (spec §7.4), for a scale factor σ (1 = the spec's sizes):

```
fitness, per sport:  z_lo = dist.time_to_z(baseline split · (1 + slower/100)),  z_hi = dist.time_to_z(baseline split · (1 − faster/100))
                     width = eps_fitness_minutes[s] / dist.minutes_per_z(baseline z) · σ
                     key   = floor( (clamp(z_floor_s + f_s, z_lo, z_hi) − z_lo) / width )
fatigue, per comp.:  boxes = ceil(eps_fatigue_boxes[c] / σ),  width = fatigue_cap[c] / boxes
                     key   = min(boxes − 1, floor(fat_c / width))
```

---

## File Structure

```
engine/optimiser/config/loader.py            (modify) reject duplicate keys; value() returns a copy; with_values()
engine/optimiser/config/physio_v1.yaml       (modify) 14 model and search parameters
engine/optimiser/events/db.py                (modify) read-only URI for paths starting with //
docs/decisions.md                            (modify) M3 section
engine/optimiser/model/response.py           GainCurve, gain_curve, steady_state_fitness
engine/optimiser/model/physio_v1.py          PhysioEps, PhysioModelV1
engine/optimiser/planning/__init__.py
engine/optimiser/planning/result.py          PlanResult and its parts (pydantic)
engine/optimiser/planning/plan.py            build_problem, replay, make_plan
cli/plan_command.py                          `optimiser plan`
cli/main.py                                  (modify) register the command
cli/examples/profile_703_3weeks.json
tests/physio_fixtures.py                     pinned config, cached fixture database, model builders
tests/unit/test_config.py                    (modify)
tests/unit/test_events_db.py                 (modify)
tests/unit/test_response.py
tests/unit/test_physio_model.py              construction, initial state, step, race, boxes
tests/property/test_physio_contract.py       P1–P4 on PhysioModelV1; exact DP == brute force with the real model
tests/unit/test_plan.py
tests/integration/test_cli_plan.py
```

---

### Task 1: Config housekeeping, model parameters, decision log

**Files:**
- Modify: `engine/optimiser/config/loader.py`, `engine/optimiser/config/physio_v1.yaml`, `engine/optimiser/events/db.py`, `docs/decisions.md`, `tests/unit/test_config.py`, `tests/unit/test_events_db.py`

**Interfaces:**
- Produces, in `optimiser.config.loader`:
  - `load_config` raises `ConfigError` naming the key when a mapping in the YAML repeats a key (at any depth).
  - `Config.value(name)` returns a deep copy, so a caller cannot change the config through it.
  - `Config.with_values(overrides: Mapping[str, Any]) -> Config` — a new `Config` in which each named parameter has the given value and keeps its status and source; `ConfigError` naming an unknown parameter; the original is unchanged.
- Produces, in `optimiser.events.db`: `open_db(path, create=False)` also opens a path that begins with `//` (today the read-only URI fails on it).

- [ ] **Step 1: Create the branch** — `git switch -c m3-physio-model main`.

- [ ] **Step 2: Append to `engine/optimiser/config/physio_v1.yaml`** (exact content)

```yaml
fitness_tau_days:
  value: {swim: 42, bike: 42, run: 42}
  status: assumption
  source: "impulse-response decay; the form has published support (spec §6.3), the value is a common default and is not fitted"
fatigue_tau_days:
  value: {overall: 7, legs: 5, upper: 4}
  status: assumption
  source: "placeholder: overall follows the common 7-day acute-load constant; local components assumed to clear faster; not validated"
diminishing_returns:
  value:
    family: exponential
    gain_per_stimulus: {swim: 0.0012, bike: 0.0012, run: 0.0012}
    scale_z: {swim: 0.6, bike: 0.6, run: 0.6}
    power_exponent: 2.0
    logistic_midpoint_z: {swim: 0.8, bike: 0.8, run: 0.8}
  status: assumption
  source: "placeholder: z gained per unit of stimulus at zero fitness, shrinking as fitness rises; family (exponential | power | logistic) and values not fitted"
transfer:
  value:
    swim: {swim: 1.0, bike: 0.0, run: 0.0}
    bike: {swim: 0.0, bike: 1.0, run: 0.25}
    run: {swim: 0.0, bike: 0.15, run: 1.0}
  status: assumption
  source: "transfer[from][to]; direction has published support (swim highly specific, some cycling-to-running carry-over, spec §6.3); magnitudes are placeholders"
fatigue_fitness_relief:
  value: 0.3
  status: assumption
  source: "placeholder: a session's fatigue load is divided by 1 + relief · (fitness in the sports it trains); not validated"
fatigue_cap:
  value: {overall: 900, legs: 800, upper: 400}
  status: assumption
  source: "placeholder: a session is infeasible if it would push a fatigue component above its cap; not validated"
session_tolerance:
  value:
    base: {swim: 60, bike: 90, run: 60}
    per_fitness_z: {swim: 60, bike: 120, run: 70}
  status: assumption
  source: "placeholder: largest single-session stimulus a sport supports = base + per_fitness_z · fitness; not validated"
fatigue_cost:
  value:
    weight: {overall: 1.0, legs: 0.5, upper: 0.25}
    exponent: 2
  status: assumption
  source: "placeholder: daily cost = Σ weight · (fatigue / cap)^exponent, from the fatigue experienced after the day (spec §6.3); not validated"
race_fatigue_penalty_z:
  value:
    swim: {overall: 0.3, legs: 0.0, upper: 0.3}
    bike: {overall: 0.3, legs: 0.3, upper: 0.0}
    run: {overall: 0.3, legs: 0.5, upper: 0.0}
  status: assumption
  source: "placeholder: z lost on race day per unit of fatigue / cap, by sport and component; not validated"
recent_training:
  value:
    stimulus_per_hour: 50
    leg_factor: {swim: 0.2, bike: 1.0, run: 1.3}
    upper_factor: {swim: 1.0, bike: 0.1, run: 0.1}
  status: assumption
  source: "placeholder: recent weekly hours are converted to a daily stimulus at this rate to set the initial fitness and fatigue (steady state); not validated"
eps_fitness_minutes:
  value: {swim: 1, bike: 2, run: 2}
  status: decision
  source: "spec §7.4"
eps_fatigue_boxes:
  value: {overall: 15, legs: 15, upper: 5}
  status: decision
  source: "spec §7.4"
fitness_box_range_pct:
  value: {slower: 5, faster: 12}
  status: assumption
  source: "spec §7.4 example range around the baseline split; not tuned"
search_eps_retries:
  value: 2
  status: assumption
  source: "decision M3-10: when eps-mode finds no schedule, retry with eps halved, this many times; not tuned"
```

- [ ] **Step 3: Write the failing tests**

Add to `tests/unit/test_config.py` (and change the parameter count in `test_param_metadata_and_sorted_provenance` from 12 to 26):

```python
def test_model_parameters_are_present():
    cfg = load_config()
    assert cfg.value("fitness_tau_days") == {"swim": 42, "bike": 42, "run": 42}
    assert cfg.value("diminishing_returns")["family"] == "exponential"
    assert cfg.value("transfer")["bike"]["run"] == 0.25
    assert cfg.param("eps_fatigue_boxes").status == "decision"

def test_value_returns_a_copy():
    cfg = load_config()
    cfg.value("transfer")["bike"]["run"] = 99
    assert cfg.value("transfer")["bike"]["run"] == 0.25

def test_with_values_overrides_and_keeps_provenance():
    cfg = load_config()
    changed = cfg.with_values({"fatigue_fitness_relief": 0.0})
    assert (changed.value("fatigue_fitness_relief"), cfg.value("fatigue_fitness_relief")) == (0.0, 0.3)
    assert changed.param("fatigue_fitness_relief").source == cfg.param("fatigue_fitness_relief").source
    assert len(changed.provenance()) == 26
    with pytest.raises(ConfigError, match="no_such_param"):
        cfg.with_values({"no_such_param": 1})

@pytest.mark.parametrize("text, key", [
    ("x:\n  value: 1\n  status: assumption\n  source: s\nx:\n  value: 2\n  status: assumption\n  source: s\n", "x"),
    ("x:\n  value: {a: 1, a: 2}\n  status: assumption\n  source: s\n", "a"),
])
def test_duplicate_keys_are_rejected(tmp_path, text, key):
    path = tmp_path / "dup.yaml"
    path.write_text(text)
    with pytest.raises(ConfigError, match=key):
        load_config(path)
```

Add to `tests/unit/test_events_db.py`:

```python
def test_read_path_accepts_a_path_starting_with_two_slashes(tmp_path):
    path = tmp_path / "events.sqlite"
    with Session(open_db(path)) as s:
        upsert_event(s, id="m1", name="City Marathon", event_type="marathon")
        s.commit()
    with Session(open_db("/" + str(path), create=False)) as s:        # str(path) is absolute, so this starts with //
        assert [e.id for e in list_events(s)] == ["m1"]
```

- [ ] **Step 4: Run** `uv run pytest tests/unit/test_config.py tests/unit/test_events_db.py -q` — Expected: the new tests FAIL.
- [ ] **Step 5: Implement.** Duplicate keys: a `yaml.SafeLoader` subclass whose mapping constructor raises on a repeated key. Read-only URI: do not normalise the path (no `abspath`: it would collapse `..` through a symlink and open a different file from the one checked); prefix the current directory to a relative path and collapse only the leading run of slashes.
- [ ] **Step 6: Run** `uv run pytest -q` — Expected: `278 passed` (272 + 6).
- [ ] **Step 7: Append to `docs/decisions.md`** this section, verbatim:

```markdown
## M3 implementation details [PROPOSED — flag in the PR]

| # | Detail | Why |
|---|---|---|
| M3-1 | A model state is a flat tuple: fitness per sport in scope, then fatigue `overall`, `legs`, and `upper` only when swim is in scope. Fitness is the decayable part, in z units above a per-sport floor. | Spec §6.1's state table; a tuple keeps the search's per-label cost low. |
| M3-2 | Fitness: `f' = λ·f + gain(effective stimulus, f)`, with three selectable gain families (exponential, power, logistic). A config whose curve is steep enough to break monotonicity (max slope > λ) is refused when the model is built. | Spec §6.3 and contract P3: more fitness today must never mean less tomorrow. |
| M3-3 | Fatigue: `fat' = μ·fat + load · relief`, with `relief = 1 / (1 + fatigue_fitness_relief · f̄)` and f̄ the stimulus-weighted fitness in the sports the session trains. | Spec §6.3 writes the load as a function of workout and fitness; this is the simplest form that is monotone in the right direction. |
| M3-4 | Feasibility: each sport's own stimulus must not exceed `base + per_fitness_z · fitness`, and no fatigue component may end the day above its cap. Rest is always feasible. | Spec §6.3 "tolerance / feasibility"; rest must stay available or an over-reached athlete would have no schedule at all. |
| M3-5 | Daily cost = Σ weight · (fatigue / cap)^exponent, from the fatigue after the day. | Spec decision 5 (cost from current fatigue levels); normalising by the cap makes the weights comparable. |
| M3-6 | Race-day z per sport = floor + fitness − Σ penalty · fatigue / cap; the split comes from the event's curve; total adds the transition medians. | Spec §6.3. |
| M3-7 | Initial state: recent weekly hours become a daily stimulus (config rate); initial fitness is the steady state of the fitness equation at that stimulus; the floor is baseline z minus that; initial fatigue is the steady state of the fatigue equation. Recent hours in sports outside the event are ignored. | Spec §6.3 "steady-state assumption". Ignoring out-of-scope sports keeps the state to the sports in scope. |
| M3-8 | ε boxes follow spec §7.4. Fitness boxes span the baseline split +5 % … −12 % (config); a state outside that range shares the edge box. | Keeps the box count independent of block length (P4). |
| M3-9 | `eps_scale` multiplies every box width (1 = the spec's sizes; 2 = coarser and faster). | One knob for trading precision against run time until M4 has measured both. |
| M3-10 | When ε-mode finds no schedule, the plan is retried with `eps_scale` halved, up to `search_eps_retries` times, before reporting failure. Owner-approved default for the open item M1-10. | Finer boxes merge fewer labels, so the label that can still meet the weekly rule is less likely to be dropped. |
| M3-11 | After the search, the winning schedule is replayed through the model. The replay gives the final state for the predicted splits, and the plan is refused if its cost or time differs from what the search reported. | The splits need the final state, which the search does not return; the check costs nothing and catches any inconsistency. |
| M3-12 | `PlanResult` (spec §10.1) is built in the engine now and written by the CLI; it also carries `baseline_finish_seconds`. `model_provenance` lists every config parameter plus one entry for the catalogue. | The CLI `plan` command needs it in M3; the API in M5 will reuse it. |
| M3-13 | Exact mode is only usable on very small problems with this model: continuous states almost never coincide, so dominance prunes little. | Measured in the M3 prototype: a 4-day, 4-workout problem keeps all 256 labels. Spec §8 already says exact mode has no polynomial bound. |
| M3-14 | Performance is not addressed in M3. A two-week block at the spec's ε sizes takes about 20 s in pure Python and a full 16-week block is not yet practical; `eps_scale` is the interim workaround. | Spec §3: optimise hot loops only after profiling, which is M4. |
```

- [ ] **Step 8: Commit** — `git add -A && git commit -m "feat: model parameters, config overrides and duplicate-key check"`.

---

### Task 2: Gain curves and steady state

**Files:**
- Create: `engine/optimiser/model/response.py`
- Test: `tests/unit/test_response.py`

**Interfaces:**
- Consumes: `ConfigError` (Task 1).
- Produces:

```python
FAMILIES: tuple[str, ...] = ("exponential", "power", "logistic")

@dataclass(frozen=True)
class GainCurve:
    family: str
    gain_per_stimulus: float       # k
    scale_z: float                 # φ
    power_exponent: float          # p
    logistic_midpoint_z: float     # m
    def gain(self, stimulus: float, fitness: float) -> float: ...
    def max_slope(self, stimulus: float) -> float: ...        # the table in "Verified design"

def gain_curve(params: Mapping[str, Any], sport: str) -> GainCurve
    # from config.value("diminishing_returns"); ConfigError naming `diminishing_returns` for an unknown family,
    # a non-positive scale_z or power_exponent, or a negative gain_per_stimulus

def steady_state_fitness(curve: GainCurve, decay: float, daily_stimulus: float) -> float
    # the f ≥ 0 solving f · (1 − decay) = curve.gain(daily_stimulus, f); 0.0 when daily_stimulus is 0;
    # bisection on [0, gain(daily, 0) / (1 − decay)] until the bracket is narrower than 1e-12, or the midpoint is no longer strictly inside it; a non-finite upper bracket is a `ValueError`
```

- [ ] **Step 1: Write the failing tests** in `tests/unit/test_response.py`

```python
import math, pytest
from hypothesis import given, strategies as st
from optimiser.config.loader import ConfigError
from optimiser.model.response import GainCurve, gain_curve, steady_state_fitness

PARAMS = {"family": "exponential", "gain_per_stimulus": {"bike": 0.0012}, "scale_z": {"bike": 0.6},
          "power_exponent": 2.0, "logistic_midpoint_z": {"bike": 0.8}}
def curve(family="exponential"): return gain_curve(PARAMS | {"family": family}, "bike")

@pytest.mark.parametrize("family, expected", [
    ("exponential", 0.0432 * math.exp(-0.5 / 0.6)),              # 0.018775
    ("power",       0.0432 * (1 + 0.5 / 0.6) ** -2),             # 0.012853
    ("logistic",    0.0432 / (1 + math.exp((0.5 - 0.8) / 0.6))), # 0.026890
])
def test_gain_values(family, expected):
    assert curve(family).gain(36.0, 0.5) == pytest.approx(expected)

def test_gain_literals():
    assert curve("exponential").gain(36.0, 0.5) == pytest.approx(0.018775, abs=1e-6)
    assert curve("power").gain(36.0, 0.5) == pytest.approx(0.012853, abs=1e-6)
    assert curve("logistic").gain(36.0, 0.5) == pytest.approx(0.026890, abs=1e-6)

@pytest.mark.parametrize("family, expected", [("exponential", 0.0432 / 0.6), ("power", 0.0432 * 2 / 0.6), ("logistic", 0.0432 / 2.4)])
def test_max_slope(family, expected):
    assert curve(family).max_slope(36.0) == pytest.approx(expected)

@pytest.mark.parametrize("family", ["exponential", "power", "logistic"])
@given(s=st.floats(0, 300), f=st.floats(0, 3), h=st.floats(1e-4, 0.5))
def test_gain_shrinks_with_fitness_no_faster_than_max_slope(family, s, f, h):
    c = curve(family)
    drop = c.gain(s, f) - c.gain(s, f + h)
    assert -1e-12 <= drop <= c.max_slope(s) * h + 1e-12
    assert c.gain(0.0, f) == 0.0 and c.gain(s, f) >= 0.0

def test_steady_state_matches_the_prototype_and_solves_its_equation():
    decay = math.exp(-1 / 42)
    f = steady_state_fitness(curve(), decay, 31.25)
    assert f == pytest.approx(0.593109, abs=1e-5)
    assert f * (1 - decay) == pytest.approx(curve().gain(31.25, f), abs=1e-10)

def test_steady_state_edges():
    decay = math.exp(-1 / 42)
    assert steady_state_fitness(curve(), decay, 0.0) == 0.0
    assert steady_state_fitness(curve(), decay, 60.0) > steady_state_fitness(curve(), decay, 30.0) > 0

@pytest.mark.parametrize("change", [{"family": "linear"}, {"scale_z": {"bike": 0.0}}, {"power_exponent": 0},
                                    {"gain_per_stimulus": {"bike": -0.001}}])
def test_bad_curve_parameters_are_config_errors(change):
    with pytest.raises(ConfigError, match="diminishing_returns"):
        gain_curve(PARAMS | change, "bike")
```

- [ ] **Step 2: Run** `uv run pytest tests/unit/test_response.py -q` — Expected: FAIL on import.
- [ ] **Step 3: Implement `response.py`.**
- [ ] **Step 4: Run** the same command — Expected: `16 passed`.
- [ ] **Step 5: Commit** — `git commit -m "feat: diminishing-returns gain curves and steady state"`.

---

### Task 3: PhysioModelV1 — construction and initial state

**Files:**
- Create: `engine/optimiser/model/physio_v1.py`, `tests/physio_fixtures.py`
- Test: `tests/unit/test_physio_model.py`

**Interfaces:**
- Consumes: `PlanInputs` (`profile`, `event_type`, `distributions`, `baseline`, `workouts`, `transition_seconds`) from M2; `Config`, `ConfigError`; `GainCurve`, `gain_curve`, `steady_state_fitness` (Task 2).
- Produces, in `optimiser.model.physio_v1`:

```python
PhysioState = tuple[float, ...]

class PhysioModelV1:
    def __init__(self, inputs: PlanInputs, config: Config) -> None: ...
    sports: tuple[str, ...]            # inputs.event_type.sports
    components: tuple[str, ...]        # ("overall", "legs") + ("upper",) when swim is in scope
    z_floor: tuple[float, ...]         # per sport
    def initial_state(self, profile: Any = None, event: Any = None) -> PhysioState: ...   # arguments ignored
```

The constructor reads every parameter once, pre-computes `own`, `eff` and the loads for each workout in `inputs.workouts` (keyed by workout id), computes the initial state as in "Verified design", and raises `ConfigError` naming `diminishing_returns` and the sport when `max_slope(largest eff_s) > λ_s`.

- Produces, in `tests/physio_fixtures.py`:

```python
PINNED: dict[str, Any]          # the 14 parameters of Task 1 with exactly the values of Task 1 (so later tuning of the YAML does not move these tests)
def physio_config(**overrides) -> Config            # load_config().with_values(PINNED | overrides)
def fixture_db_path() -> Path                       # functools.lru_cache: builds the synthetic fixture once into a temp dir kept for the process
def physio_inputs(**profile_changes) -> PlanInputs  # the example profile cli/examples/profile_703.json, with top-level changes, through prepare_inputs
def tri_model(**config_overrides) -> PhysioModelV1  # physio_inputs() with physio_config(**overrides)
def marathon_model() -> PhysioModelV1               # goal_event_id="synthetic-marathon", goal_time_seconds=13000
```

The model is immutable, so cache what is built without arguments (`physio_inputs()`, `tri_model()`, `marathon_model()`): the property tests call them hundreds of times.

- [ ] **Step 1: Write the failing tests** in `tests/unit/test_physio_model.py`

```python
import pytest
from optimiser.config.loader import ConfigError
from optimiser.model.physio_v1 import PhysioModelV1
from physio_fixtures import PINNED, marathon_model, physio_config, physio_inputs, tri_model

F0 = (0.320375, 0.593109, 0.528464)                      # swim, bike, run — from the M3 prototype
FAT0 = (371.4175, 255.1347, 62.1237)                     # overall, legs, upper
S0 = F0 + FAT0

def test_scope_for_a_triathlon_and_a_marathon():
    assert (tri_model().sports, tri_model().components) == (("swim", "bike", "run"), ("overall", "legs", "upper"))
    assert (marathon_model().sports, marathon_model().components) == (("run",), ("overall", "legs"))

def test_initial_state_of_the_example_athlete():
    m = tri_model()
    assert m.initial_state() == pytest.approx(S0, abs=1e-3)
    assert m.initial_state()[:3] == pytest.approx(F0, abs=1e-5)
    assert m.z_floor == pytest.approx((-0.369421, -0.123439, 0.160867), abs=1e-5)

def test_floor_plus_initial_fitness_is_the_baseline_z():
    m, x = tri_model(), physio_inputs()
    for i, sport in enumerate(m.sports):
        assert m.z_floor[i] + m.initial_state()[i] == pytest.approx(x.baseline.sports[sport].z)

def test_marathon_ignores_recent_hours_in_other_sports():
    m = marathon_model()
    assert m.initial_state() == pytest.approx((0.438521, 118.5457, 113.1762), abs=1e-3)
    assert m.z_floor == pytest.approx((0.190443,), abs=1e-5)

def test_athlete_with_no_recent_training():
    x = physio_inputs(recent_weekly_hours={"swim": 0, "bike": 0, "run": 0})
    m = PhysioModelV1(x, physio_config())
    assert m.initial_state() == (0.0,) * 6
    assert m.z_floor == pytest.approx(tuple(x.baseline.sports[s].z for s in m.sports))

def test_initial_state_ignores_its_arguments_and_is_stable():
    m = tri_model()
    assert m.initial_state("anything", object()) == m.initial_state()

def test_config_that_breaks_monotonicity_is_refused():
    steep = PINNED["diminishing_returns"] | {"gain_per_stimulus": {"swim": 0.0012, "bike": 0.01, "run": 0.0012}}
    with pytest.raises(ConfigError) as err:                # 0.01 · 169 / 0.6 = 2.8 > λ
        tri_model(diminishing_returns=steep)
    assert "diminishing_returns" in str(err.value) and "bike" in str(err.value)

@pytest.mark.parametrize("family", ["power", "logistic"])
def test_other_gain_families_build(family):
    m = tri_model(diminishing_returns=PINNED["diminishing_returns"] | {"family": family})
    assert all(f > 0 for f in m.initial_state()[:3])
```

- [ ] **Step 2: Run** `uv run pytest tests/unit/test_physio_model.py -q` — Expected: FAIL on import.
- [ ] **Step 3: Implement** `tests/physio_fixtures.py` and the constructor and `initial_state` of `PhysioModelV1`.
- [ ] **Step 4: Run** the same command — Expected: `9 passed`.
- [ ] **Step 5: Commit** — `git commit -m "feat: PhysioModelV1 construction and initial state"`.

---

### Task 4: PhysioModelV1 — step and overnight

**Files:**
- Modify: `engine/optimiser/model/physio_v1.py`, `tests/unit/test_physio_model.py`

**Interfaces:**
- Consumes: `StepResult` (M1), the model of Task 3.
- Produces, on `PhysioModelV1`:

```python
def step(self, state: PhysioState, day: date, workout: Workout) -> StepResult[PhysioState]: ...
    # the equations of "Verified design"; `day` is not used (P1); infeasible → StepResult(False, None, 0.0);
    # a workout whose id the model was not built with → ValueError naming the id
def overnight(self, state: PhysioState) -> PhysioState: ...
```

- [ ] **Step 1: Append the failing tests** to `tests/unit/test_physio_model.py`

```python
from datetime import date
from optimiser.catalogue.schema import load_catalogue

DAY = date(2027, 1, 4)
CAT = load_catalogue()

@pytest.mark.parametrize("wid, expected, cost", [
    ("rest",              (0.312837, 0.579154, 0.516030, 321.973613, 208.886657, 48.381980), 0.165730),
    ("bike_easy_60",      (0.312837, 0.595230, 0.520506, 352.535634, 239.448678, 51.438182), 0.202361),
    ("run_threshold_60",  (0.312837, 0.583588, 0.548955, 379.114536, 283.204383, 54.078809), 0.244671),
    ("brick_90",          (0.312837, 0.606668, 0.540973, 400.924521, 297.065594, 56.242893), 0.272331),
    ("swim_threshold_45", (0.352657, 0.579154, 0.516030, 373.610649, 219.195818, 100.019016), 0.225495),
])
def test_step_from_the_initial_state(wid, expected, cost):
    r = tri_model().step(tri_model().initial_state(), DAY, CAT.by_id(wid))
    assert r.feasible is True
    assert r.next_state[:3] == pytest.approx(expected[:3], abs=1e-5)
    assert r.next_state[3:] == pytest.approx(expected[3:], abs=1e-3)
    assert r.cost == pytest.approx(cost, abs=1e-5)

def test_bike_session_transfers_to_run_but_not_to_swim():
    m = tri_model()
    rest = m.step(m.initial_state(), DAY, CAT.by_id("rest")).next_state
    ride = m.step(m.initial_state(), DAY, CAT.by_id("bike_easy_60")).next_state
    assert ride[0] == rest[0] and ride[1] > rest[1] and ride[2] > rest[2]

def test_overnight_is_the_rest_step():
    m = tri_model()
    assert m.overnight(m.initial_state()) == m.step(m.initial_state(), DAY, CAT.by_id("rest")).next_state

def test_step_does_not_depend_on_the_day():
    m = tri_model()
    w = CAT.by_id("run_tempo_45")
    assert m.step(m.initial_state(), DAY, w) == m.step(m.initial_state(), date(2031, 7, 9), w)

def test_sessions_beyond_the_athletes_tolerance_are_infeasible_at_the_start():
    m = tri_model()
    blocked = [w.id for w in physio_inputs().workouts if not m.step(m.initial_state(), DAY, w).feasible]
    assert blocked == ["bike_long_240", "run_long_120", "run_long_150", "swim_long_75"]
    r = m.step(m.initial_state(), DAY, CAT.by_id("bike_long_240"))
    assert (r.feasible, r.next_state, r.cost) == (False, None, 0.0)

def test_fatigue_cap_blocks_a_session_the_athlete_could_otherwise_do():
    m = tri_model()
    tired = F0 + (900.0, 0.0, 0.0)                         # overall fatigue at its cap
    assert m.step(m.initial_state(), DAY, CAT.by_id("brick_race_150")).feasible is True
    assert m.step(tired, DAY, CAT.by_id("brick_race_150")).feasible is False     # 780 after decay + 137 > 900
    assert m.step(tired, DAY, CAT.by_id("bike_easy_60")).feasible is True

def test_rest_is_feasible_even_far_above_the_caps():
    m = tri_model()
    wrecked = F0 + (5000.0, 5000.0, 5000.0)
    assert m.step(wrecked, DAY, CAT.by_id("rest")).feasible is True
    assert not any(m.step(wrecked, DAY, w).feasible for w in physio_inputs().workouts if w.id != "rest")

def test_workout_the_model_was_not_built_with_is_an_error():
    with pytest.raises(ValueError, match="bike_easy_60"):
        marathon_model().step(marathon_model().initial_state(), DAY, CAT.by_id("bike_easy_60"))
```

- [ ] **Step 2: Run** `uv run pytest tests/unit/test_physio_model.py -q` — Expected: the new tests FAIL.
- [ ] **Step 3: Implement `step` and `overnight`.** Keep the per-call work to tuple arithmetic over pre-computed lists; `step` is the search's inner loop.
- [ ] **Step 4: Run** the same command — Expected: `21 passed`.
- [ ] **Step 5: Commit** — `git commit -m "feat: PhysioModelV1 daily step and overnight"`.

---

### Task 5: PhysioModelV1 — race prediction, dominance, ε boxes

**Files:**
- Modify: `engine/optimiser/model/physio_v1.py`, `tests/unit/test_physio_model.py`

**Interfaces:**
- Produces, in `optimiser.model.physio_v1`:

```python
@dataclass(frozen=True)
class PhysioEps:
    fitness: tuple[tuple[float, float, float], ...]     # per sport: (z_lo, z_hi, width)
    fatigue: tuple[tuple[float, int], ...]              # per component: (width, boxes)

class PhysioModelV1:
    def race_splits(self, state: PhysioState) -> dict[str, float]: ...
        # in the event's segment order without `total`: sport splits and transition medians.
        # Triathlon: {"swim", "t1", "bike", "t2", "run"}; single-sport: {"run"}
    def race_performance(self, state: PhysioState, event: Any = None, stratum: Any = None) -> float: ...   # Σ race_splits
    def dominates(self, a: PhysioState, b: PhysioState) -> bool: ...     # every fitness a ≥ b and every fatigue a ≤ b
    def default_eps(self, scale: float = 1.0) -> PhysioEps: ...          # "Verified design"; ValueError unless scale > 0
    def box_key(self, state: PhysioState, eps: PhysioEps) -> tuple[int, ...]: ...
```

The constructor additionally raises `ValueError` containing `flat` and the sport when `minutes_per_z(baseline z)` is not positive for a sport's curve (a flat curve cannot size a box).

- [ ] **Step 1: Append the failing tests** to `tests/unit/test_physio_model.py`

```python
import dataclasses
from optimiser.events.quantiles import QuantileDistribution

def test_race_prediction_from_the_initial_state():
    m = tri_model()
    splits = m.race_splits(m.overnight(m.initial_state()))
    assert list(splits) == ["swim", "t1", "bike", "t2", "run"]
    assert (splits["swim"], splits["bike"], splits["run"]) == pytest.approx((2363.532, 9875.952, 6962.435), abs=0.05)
    assert (splits["t1"], splits["t2"]) == pytest.approx((300, 240), abs=3)
    assert m.race_performance(m.overnight(m.initial_state())) == pytest.approx(19741.919, abs=0.1)

def test_without_fatigue_the_prediction_is_the_baseline_finish():
    m = tri_model()
    fresh = m.initial_state()[:3] + (0.0, 0.0, 0.0)
    assert m.race_performance(fresh) == pytest.approx(physio_inputs().baseline_finish_seconds, abs=1e-6)

def test_marathon_prediction():
    m = marathon_model()
    assert list(m.race_splits(m.initial_state())) == ["run"]
    assert m.race_performance(m.overnight(m.initial_state())) == pytest.approx(13305.547, abs=0.1)

def test_dominates():
    m = tri_model()
    s = m.initial_state()
    fitter = (s[0] + 0.1,) + s[1:]
    fresher = s[:3] + (s[3] - 10,) + s[4:]
    assert m.dominates(s, s) and m.dominates(fitter, s) and m.dominates(fresher, s)
    assert not m.dominates(s, fitter) and not m.dominates(s, fresher)
    assert not m.dominates((s[0] + 0.1,) + s[1:3] + (s[3] + 10,) + s[4:], s)        # fitter but more tired

def test_default_eps_follows_the_spec_sizes():
    eps = tri_model().default_eps()
    assert eps.fitness[0] == pytest.approx((-0.321046, 0.664002, 0.145127), abs=1e-4)      # swim: 1 minute
    assert eps.fitness[1] == pytest.approx((0.061429, 1.544577, 0.104151), abs=1e-4)       # bike: 2 minutes
    assert eps.fitness[2] == pytest.approx((0.401618, 1.448384, 0.106467), abs=1e-4)       # run: 2 minutes
    assert [(round(w, 3), n) for w, n in eps.fatigue] == [(60.0, 15), (53.333, 15), (80.0, 5)]

def test_eps_scale_widens_every_box():
    one, two = tri_model().default_eps(), tri_model().default_eps(2.0)
    assert [f[2] for f in two.fitness] == pytest.approx([2 * f[2] for f in one.fitness])
    assert [n for _, n in two.fatigue] == [8, 8, 3]
    assert [n for _, n in tri_model().default_eps(0.5).fatigue] == [30, 30, 10]
    with pytest.raises(ValueError):
        tri_model().default_eps(0)

def test_box_key_of_the_initial_state_and_at_the_range_edges():
    m = tri_model()
    eps = m.default_eps()
    assert m.box_key(m.initial_state(), eps) == (1, 3, 2, 6, 4, 0)
    assert m.box_key((0.0,) * 6, eps) == (0, 0, 0, 0, 0, 0)
    assert m.box_key((9.0, 9.0, 9.0, 9e9, 9e9, 9e9), eps) == (6, 14, 9, 14, 14, 4)     # range is fixed (P4)

def test_flat_curve_cannot_size_a_box():
    x = physio_inputs()
    flat = dict(x.distributions.segments) | {"swim": QuantileDistribution((2300.0,) * 99)}
    broken = dataclasses.replace(x, distributions=dataclasses.replace(x.distributions, segments=flat))
    with pytest.raises(ValueError) as err:
        PhysioModelV1(broken, physio_config())
    assert "flat" in str(err.value) and "swim" in str(err.value)
```

- [ ] **Step 2: Run** `uv run pytest tests/unit/test_physio_model.py -q` — Expected: the new tests FAIL.
- [ ] **Step 3: Implement** the four methods, `PhysioEps`, and the flat-curve guard.
- [ ] **Step 4: Run** the same command — Expected: `29 passed`.
- [ ] **Step 5: Commit** — `git commit -m "feat: PhysioModelV1 race prediction, dominance and epsilon boxes"`.

---

### Task 6: Contract and search tests on the real model

**Files:**
- Test: `tests/property/test_physio_contract.py`

**Interfaces:**
- Consumes: `check_markov`, `check_non_negative_cost`, `check_monotone`, `check_reflexive` from `tests/property/contract.py` (M1); `simulate` from `tests/property/checks.py` (M1); `solve`, `brute_force`, `SearchProblem`, `NoFeasibleSchedule`; the model builders of Task 3.

Strategies (in the test file):

Superseded during execution — see the test file and decision log: states come from three branches (ordinary, near the caps, very fit); small problems start from a random state three times in four and are full weeks one time in three; the P4 test compares boxes across block lengths.

- `states(model)`: fitness per sport uniform in [0, 1.5]; fatigue per component uniform in [0, cap].
- `dominating_pairs(model)`: draw `b` from `states`; build `a` by adding to each fitness either exactly 0 or a value in [1e-6, 0.5], and multiplying each fatigue by either exactly 1 or a value in [0, 0.999999]. (A difference is either exactly zero or far above floating-point rounding. The fitness update is a sum of an increasing and a decreasing term, so a difference of one unit in the last place could otherwise flip by rounding.)
- `small_problems(model)`: workouts = `rest` plus 2 or 3 drawn without replacement from `bike_easy_60, run_easy_45, bike_threshold_60, swim_easy_30, run_tempo_45, brick_60`; start date any day of 2027; `num_days` 1–5; `ceiling_minutes` an integer 0–600; `goal_seconds` = 19600 + an integer in −300…300; `initial_state = model.initial_state()`.

- [ ] **Step 1: Write the tests** in `tests/property/test_physio_contract.py`

```python
import pytest
from datetime import date
from hypothesis import given, settings, strategies as st
from checks import simulate
from contract import check_markov, check_monotone, check_non_negative_cost, check_reflexive
from optimiser.search.brute_force import brute_force
from optimiser.search.dp import solve
from optimiser.search.problem import NoFeasibleSchedule
from physio_fixtures import PINNED, marathon_model, physio_inputs, tri_model

DAY = date(2027, 1, 4)
MODELS = {
    "exponential": tri_model,
    "power": lambda: tri_model(diminishing_returns=PINNED["diminishing_returns"] | {"family": "power"}),
    "logistic": lambda: tri_model(diminishing_returns=PINNED["diminishing_returns"] | {"family": "logistic"}),
    "marathon": marathon_model,
}

@pytest.mark.parametrize("name", list(MODELS))
@settings(max_examples=150, deadline=None)
@given(data=st.data())
def test_physio_model_satisfies_the_contract(name, data):
    model = MODELS[name]()
    a, b = data.draw(dominating_pairs(model))
    workouts = physio_inputs().workouts if name != "marathon" else physio_inputs(
        goal_event_id="synthetic-marathon", goal_time_seconds=13000).workouts
    w = data.draw(st.sampled_from(workouts))
    for state in (a, b):
        check_markov(model, state, DAY, w)
        check_non_negative_cost(model, state, DAY, w)
        check_reflexive(model, state)
    check_monotone(model, a, b, DAY, w)

@settings(max_examples=200, deadline=None)
@given(data=st.data())
def test_box_keys_stay_in_a_fixed_range(data):                            # P4
    model = tri_model()
    eps = model.default_eps(data.draw(st.sampled_from([0.5, 1.0, 2.0])))
    state = tuple(data.draw(st.floats(0, 1e6)) for _ in range(6))
    key = model.box_key(state, eps)
    for k, (lo, hi, width) in zip(key[:3], eps.fitness):
        assert 0 <= k <= (hi - lo) // width
    for k, (_, boxes) in zip(key[3:], eps.fatigue):
        assert 0 <= k <= boxes - 1

def agree(problem, run):
    try:
        ref = brute_force(problem)
    except NoFeasibleSchedule:
        with pytest.raises(NoFeasibleSchedule):
            run(problem)
        return
    got = run(problem)
    assert got.qualified == ref.qualified
    assert got.total_cost == pytest.approx(ref.total_cost, abs=1e-9)
    assert got.predicted_seconds == pytest.approx(ref.predicted_seconds, abs=1e-6)
    assert simulate(problem, got.schedule) == pytest.approx((got.total_cost, got.predicted_seconds), abs=1e-6)

@settings(max_examples=60, deadline=None)
@given(data=st.data())
def test_exact_search_equals_brute_force_with_the_real_model(data):
    agree(data.draw(small_problems(tri_model())), solve)

@settings(max_examples=40, deadline=None)
@given(data=st.data())
def test_very_fine_eps_reproduces_exact_with_the_real_model(data):
    model = tri_model()
    agree(data.draw(small_problems(model)), lambda p: solve(p, "eps", model.default_eps(0.001)))

def test_pinned_small_instance():
    # Monday 4 Jan 2027, 4 days, rest + three sessions: nothing beats resting before the race
    model = tri_model()
    by_id = {w.id: w for w in physio_inputs().workouts}
    workouts = tuple(by_id[i] for i in ("rest", "bike_easy_60", "run_easy_45", "bike_threshold_60"))
    from optimiser.search.problem import SearchProblem
    p = SearchProblem(model=model, workouts=workouts, start_date=DAY, num_days=4, ceiling_minutes=240,
                      goal_seconds=19000, initial_state=model.initial_state())
    r = solve(p)
    assert (r.qualified, r.schedule) == (False, ("rest",) * 4)
    assert (r.predicted_seconds, r.total_cost) == pytest.approx((19596.5068, 0.44131), abs=1e-3)
```

Write the three strategies above the tests as `@st.composite` functions. Move the `SearchProblem` import to the top of the file.

- [ ] **Step 2: Check the tests can fail.** Temporarily change `PhysioModelV1.step` so that fatigue relief *increases* load with fitness (`relief = 1 + ρ·f̄`), run `uv run pytest tests/property/test_physio_contract.py -q -k contract` — Expected: FAIL with a hypothesis counterexample. Revert, and confirm `git diff -- engine` is empty.
- [ ] **Step 3: Run** `uv run pytest tests/property/test_physio_contract.py -q --durations=5` — Expected: `8 passed`. If the file takes over 90 seconds, lower `max_examples` of the brute-force comparison rather than shrinking the problems, and say so in your report.
- [ ] **Step 4: Commit** — `git commit -m "test: contract and brute-force agreement for PhysioModelV1"`.

---

### Task 7: Planning — from profile to PlanResult

**Files:**
- Create: `engine/optimiser/planning/__init__.py`, `engine/optimiser/planning/result.py`, `engine/optimiser/planning/plan.py`
- Test: `tests/unit/test_plan.py`

**Interfaces:**
- Consumes: `prepare_inputs`, `PlanInputs`; `PhysioModelV1`; `SearchProblem`, `SearchResult`, `solve`, `NoFeasibleSchedule`, `weekly_minutes`; `absolute_segments`; `Config`, `Catalogue`.
- Produces, in `optimiser.planning.result` (pydantic, `frozen=True, extra="forbid"`):

```python
class SegmentTarget(BaseModel):   sport: str; duration_s: int | None; distance_m: int | None; repeats: int; recovery_s: int; target: str
class PlanDay(BaseModel):         date: date; workout_id: str; name: str; sport: str; duration_min: int; segments_absolute: tuple[SegmentTarget, ...]
class WeekSummary(BaseModel):     week_start: date; minutes_used: int; ceiling_minutes: int
class ProvenanceEntry(BaseModel): parameter: str; value: Any; status: str; source: str
class SearchSummary(BaseModel):   mode: str; eps: str | None; eps_scale: float | None; retries: int; layers: int; max_labels: int; runtime_s: float

class PlanResult(BaseModel):
    qualified: bool
    predicted_finish_seconds: float
    goal_seconds: float
    miss_seconds: float | None                 # predicted − goal when not qualified, else None
    baseline_finish_seconds: float
    predicted_splits: dict[str, float]         # model.race_splits of the final state
    total_fatigue_cost: float
    days: tuple[PlanDay, ...]
    weekly_summary: tuple[WeekSummary, ...]
    model_provenance: tuple[ProvenanceEntry, ...]
    search_meta: SearchSummary
```

- Produces, in `optimiser.planning.plan`:

```python
def build_problem(inputs: PlanInputs, model: PhysioModelV1) -> SearchProblem
    # workouts=inputs.workouts, start_date=profile.block_start_date, num_days=profile.num_days,
    # ceiling_minutes=profile.ceiling_minutes, goal_seconds=profile.goal_time_seconds, initial_state=model.initial_state()

def replay(model: PhysioModelV1, problem: SearchProblem, schedule: Sequence[str]) -> tuple[PhysioState, float]
    # steps the schedule through the model; returns (state after the final overnight, total cost);
    # ValueError if a step is infeasible

def make_plan(profile: Profile, session: Session, config: Config, catalogue: Catalogue, *,
              mode: Literal["eps", "exact"] = "eps", eps_scale: float = 1.0,
              progress: Callable[[int, int], None] | None = None) -> PlanResult
```

`make_plan`:

1. `inputs = prepare_inputs(...)`; `model = PhysioModelV1(inputs, config)`; `problem = build_problem(inputs, model)`.
2. Always call the search positionally, as `solve(problem, mode, eps, progress)`. `mode="exact"`: `solve(problem, "exact", None, progress)`. `mode="eps"`: `solve(problem, "eps", model.default_eps(scale), progress)` starting at `scale = eps_scale`; on `NoFeasibleSchedule`, halve `scale` and try again, at most `config.value("search_eps_retries")` extra attempts; if the last attempt also fails, re-raise its error.
3. `replay` the winning schedule. If the replayed cost or predicted time differs from the search's by more than 1e-6, raise `RuntimeError` naming both pairs.
4. Assemble the `PlanResult`: `days` from the schedule (`segments_absolute` via `absolute_segments(workout, inputs.baseline.anchors)`); `weekly_summary` from `weekly_minutes`; `model_provenance` = one entry per `config.provenance()` parameter, in that order, then one entry `parameter="catalogue"`, `value=catalogue.version`, with the catalogue's status and source; `search_meta` from the search's meta plus the scale and retry count actually used (`eps_scale=None`, `retries=0` in exact mode).

- [ ] **Step 1: Write the failing tests** in `tests/unit/test_plan.py`

```python
import json, pytest
from datetime import date, timedelta
from pathlib import Path
from sqlalchemy.orm import Session
import optimiser.planning.plan as plan_module
from optimiser.catalogue.schema import Catalogue, load_catalogue
from optimiser.events.db import open_db
from optimiser.planning.plan import make_plan
from optimiser.profile.schema import Profile
from optimiser.search.problem import NoFeasibleSchedule
from physio_fixtures import fixture_db_path, physio_config

EXAMPLE = json.loads((Path(__file__).parents[2] / "cli" / "examples" / "profile_703.json").read_text())
CAT = load_catalogue()
SMALL = Catalogue(version="small", provenance=CAT.provenance,
                  workouts=tuple(CAT.by_id(i) for i in ("rest", "bike_easy_60", "run_easy_45", "bike_threshold_60")))

def plan(days, catalogue=CAT, start="2027-01-04", **kwargs):
    race = (date.fromisoformat(start) + timedelta(days=days)).isoformat()
    profile = Profile.model_validate(EXAMPLE | {"block_start_date": start, "race_date": race} | kwargs.pop("profile", {}))
    with Session(open_db(fixture_db_path(), create=False)) as s:
        return make_plan(profile, s, physio_config(), catalogue, **kwargs)

def test_exact_plan_on_a_tiny_problem_matches_the_prototype():
    r = plan(4, SMALL, mode="exact")
    assert [d.workout_id for d in r.days] == ["rest"] * 4
    assert (r.qualified, r.goal_seconds) == (False, 18000)
    assert r.predicted_finish_seconds == pytest.approx(19596.5068, abs=1e-3)
    assert r.total_fatigue_cost == pytest.approx(0.44131, abs=1e-5)
    assert r.miss_seconds == pytest.approx(1596.5068, abs=1e-3)
    assert (r.search_meta.mode, r.search_meta.eps_scale, r.search_meta.retries, r.search_meta.layers) == ("exact", None, 0, 4)

def test_plan_shape_for_a_full_week():
    r = plan(7, eps_scale=2.0)
    assert [d.date for d in r.days] == [date(2027, 1, 4) + timedelta(days=i) for i in range(7)]
    assert sum(d.workout_id != "rest" for d in r.days) >= 1                      # a full week needs a session
    assert r.weekly_summary[0].week_start == date(2027, 1, 4) and r.weekly_summary[0].ceiling_minutes == 600
    assert r.weekly_summary[0].minutes_used == sum(d.duration_min for d in r.days) <= 600
    assert list(r.predicted_splits) == ["swim", "t1", "bike", "t2", "run"]
    assert sum(r.predicted_splits.values()) == pytest.approx(r.predicted_finish_seconds)
    assert r.qualified == (r.predicted_finish_seconds <= r.goal_seconds)
    assert r.baseline_finish_seconds == pytest.approx(19156.46, abs=0.5)
    assert (r.search_meta.mode, r.search_meta.eps_scale, r.search_meta.retries) == ("eps", 2.0, 0)

def test_days_carry_names_and_absolute_targets():
    r = plan(7, eps_scale=2.0)
    for d in r.days:
        w = CAT.by_id(d.workout_id)
        assert (d.name, d.sport, d.duration_min) == (w.name, w.sport, w.total_duration_min)
        assert len(d.segments_absolute) == len(w.segments)
    session = next(d for d in r.days if d.workout_id != "rest")
    assert session.segments_absolute[0].target.endswith(("W", "/km", "/100m"))

def test_provenance_lists_every_parameter_and_the_catalogue():
    r = plan(1, SMALL, mode="exact")
    names = [p.parameter for p in r.model_provenance]
    assert names[:-1] == [p.name for p in physio_config().provenance()] and names[-1] == "catalogue"
    assert len(names) == 27 and all(p.status in ("decision", "assumption", "evidence") for p in r.model_provenance)
    assert r.model_provenance[-1].value == "small"

def test_one_day_block():
    r = plan(1, SMALL, mode="exact")
    assert len(r.days) == 1 and len(r.weekly_summary) == 1

def test_athlete_with_no_recent_training_still_gets_a_plan():
    r = plan(3, SMALL, mode="exact", profile={"recent_weekly_hours": {"swim": 0, "bike": 0, "run": 0}})
    assert len(r.days) == 3 and r.total_fatigue_cost >= 0

def test_marathon_plan_has_one_split():
    r = plan(3, mode="eps", eps_scale=2.0, profile={"goal_event_id": "synthetic-marathon", "goal_time_seconds": 13000})
    assert list(r.predicted_splits) == ["run"] and {d.sport for d in r.days} <= {"rest", "run"}

def test_eps_mode_retries_with_a_finer_eps(monkeypatch):
    real, scales = plan_module.solve, []
    def flaky(problem, mode, eps, progress=None):
        scales.append(eps.fitness[0][2])
        if len(scales) == 1:
            raise NoFeasibleSchedule("merged away")
        return real(problem, mode, eps, progress)
    monkeypatch.setattr(plan_module, "solve", flaky)
    r = plan(3, SMALL, eps_scale=2.0)
    assert (r.search_meta.retries, r.search_meta.eps_scale) == (1, 1.0)
    assert scales[1] == pytest.approx(scales[0] / 2)

def test_eps_mode_gives_up_after_the_configured_retries(monkeypatch):
    calls = []
    def never(problem, mode, eps, progress=None):
        calls.append(1)
        raise NoFeasibleSchedule("still nothing")
    monkeypatch.setattr(plan_module, "solve", never)
    with pytest.raises(NoFeasibleSchedule, match="still nothing"):
        plan(3, SMALL)
    assert len(calls) == 3                                   # the first attempt + search_eps_retries (2)

def test_replay_mismatch_is_refused(monkeypatch):
    import dataclasses
    real = plan_module.solve
    monkeypatch.setattr(plan_module, "solve",
                        lambda *a, **k: dataclasses.replace(real(*a, **k), total_cost=123.0))
    with pytest.raises(RuntimeError, match="123"):
        plan(2, SMALL, mode="exact")

def test_progress_is_passed_through():
    seen = []
    plan(3, SMALL, mode="exact", progress=lambda done, total: seen.append((done, total)))
    assert seen == [(1, 3), (2, 3), (3, 3)]
```

`plan_module.solve` must therefore be the name `make_plan` calls (import it as `from optimiser.search.dp import solve` in `plan.py`).

- [ ] **Step 2: Run** `uv run pytest tests/unit/test_plan.py -q` — Expected: FAIL on import.
- [ ] **Step 3: Implement** `result.py` and `plan.py`.
- [ ] **Step 4: Run** the same command — Expected: `11 passed`. Then `uv run pytest -q` — Expected: all pass.
- [ ] **Step 5: Commit** — `git commit -m "feat: plan assembly from profile to PlanResult"`.

---

### Task 8: The `plan` command

**Files:**
- Create: `cli/plan_command.py`, `cli/examples/profile_703_3weeks.json`
- Modify: `cli/main.py`, `CLAUDE.md` (untracked; edit on disk only)
- Test: `tests/integration/test_cli_plan.py`

**Interfaces:**
- Consumes: `make_plan`, `PlanResult`; `CliError`; `open_db(create=False)`, `NotAnEventsDatabase`; the profile loading of `cli/data_commands.py` (reuse it — move the shared profile/database helpers into one place both commands import, do not copy them).
- Produces: `cli/plan_command.py` with `add_parsers(sub)` and `run(args) -> int | None`, registered in `cli/main.py` the same way as `data_commands`.

Command: `optimiser plan --profile PATH --db PATH [--mode eps|exact] [--eps-scale F] [--out PATH] [--progress]`.

- Default mode `eps`, default `--eps-scale 1.0` (must be > 0). `--eps-scale` with `--mode exact` is a usage error.
- Without `--out`, the plan is printed as JSON: `json.dumps(result.model_dump(mode="json"), indent=2, ensure_ascii=False)` plus a newline. `--out` ending `.json` writes the same text; ending `.csv` writes the columns `date,workout_id,name,sport,duration_min`; any other suffix is rejected before the search runs.
- `--progress` writes `day N/D` lines to stderr while the search runs (nothing else goes to stderr on success).
- Exit code 0 for a plan, qualified or not. Exit code 2 with one stderr line and empty stdout for: every profile or database error `profile check` already handles, `NoFeasibleSchedule` (message starts `no schedule found`), `ConfigError`, a model-construction `ValueError`, and bad flags.

`cli/examples/profile_703_3weeks.json` is `cli/examples/profile_703.json` with `"block_start_date": "2027-04-05"` (a Monday; the race stays on 2027-04-25, so the block has 20 days).

- [ ] **Step 1: Write the failing tests** in `tests/integration/test_cli_plan.py`

```python
import csv, json, pytest
from pathlib import Path
from cli.main import main
from physio_fixtures import fixture_db_path

EXAMPLE = Path(__file__).parents[2] / "cli" / "examples" / "profile_703_3weeks.json"
DB = str(fixture_db_path())

def short(tmp_path, **changes):
    """A 5-day block (Mon–Fri) so the search takes a moment, not minutes."""
    data = json.loads(EXAMPLE.read_text()) | {"block_start_date": "2027-04-19", "race_date": "2027-04-24"} | changes
    path = tmp_path / "profile.json"
    path.write_text(json.dumps(data))
    return str(path)

def run(capsys, *argv):
    capsys.readouterr()
    code = main(["plan", *argv])
    return code, capsys.readouterr()

def test_example_profile_is_a_twenty_day_block():
    data = json.loads(EXAMPLE.read_text())
    assert (data["block_start_date"], data["race_date"]) == ("2027-04-05", "2027-04-25")

def test_plan_prints_a_plan(capsys, tmp_path):
    code, io = run(capsys, "--profile", short(tmp_path), "--db", DB, "--eps-scale", "2")
    out = json.loads(io.out)
    assert code == 0 and io.err == ""
    assert [d["date"] for d in out["days"]] == ["2027-04-19", "2027-04-20", "2027-04-21", "2027-04-22", "2027-04-23"]
    assert set(out) == {"qualified", "predicted_finish_seconds", "goal_seconds", "miss_seconds", "baseline_finish_seconds",
                        "predicted_splits", "total_fatigue_cost", "days", "weekly_summary", "model_provenance", "search_meta"}
    assert out["search_meta"]["mode"] == "eps" and out["search_meta"]["eps_scale"] == 2.0
    assert out["model_provenance"][-1]["parameter"] == "catalogue"
    assert sum(out["predicted_splits"].values()) == pytest.approx(out["predicted_finish_seconds"])

def test_plan_writes_json_and_csv(capsys, tmp_path):
    profile = short(tmp_path)
    as_json, as_csv = tmp_path / "plan.json", tmp_path / "plan.csv"
    assert run(capsys, "--profile", profile, "--db", DB, "--eps-scale", "2", "--out", str(as_json))[0] == 0
    code, io = run(capsys, "--profile", profile, "--db", DB, "--eps-scale", "2", "--out", str(as_csv))
    assert code == 0 and io.out == ""
    days = json.loads(as_json.read_text())["days"]
    with as_csv.open() as handle:
        rows = list(csv.DictReader(handle))
    assert list(rows[0]) == ["date", "workout_id", "name", "sport", "duration_min"]
    assert [(r["date"], r["workout_id"]) for r in rows] == [(d["date"], d["workout_id"]) for d in days]

def test_progress_goes_to_stderr(capsys, tmp_path):
    code, io = run(capsys, "--profile", short(tmp_path), "--db", DB, "--eps-scale", "2", "--progress")
    assert code == 0 and io.err.strip().splitlines()[-1] == "day 5/5"
    json.loads(io.out)

def test_no_schedule_found_exits_2(capsys, tmp_path):
    # a full week (Mon–Sun) with a 6-minute weekly ceiling: no session fits, but the week needs one
    path = short(tmp_path, block_start_date="2027-04-12", race_date="2027-04-19", weekly_hours_ceiling=0.1)
    code, io = run(capsys, "--profile", path, "--db", DB, "--eps-scale", "2")
    assert code == 2 and io.out == "" and io.err.startswith("optimiser: error: no schedule found")
    assert len(io.err.strip().splitlines()) == 1

@pytest.mark.parametrize("extra", [["--out", "plan.txt"], ["--eps-scale", "0"], ["--mode", "exact", "--eps-scale", "2"]])
def test_bad_flags_exit_2(capsys, tmp_path, extra):
    code, io = run(capsys, "--profile", short(tmp_path), "--db", DB, *extra)
    assert code == 2 and io.out == "" and len(io.err.strip().splitlines()) == 1

def test_profile_errors_exit_2(capsys, tmp_path):
    for argv in (["--profile", short(tmp_path, goal_event_id="nope"), "--db", DB],
                 ["--profile", str(tmp_path / "none.json"), "--db", DB],
                 ["--profile", short(tmp_path), "--db", str(tmp_path / "none.sqlite")]):
        code, io = run(capsys, *argv)
        assert code == 2 and io.out == "" and len(io.err.strip().splitlines()) == 1
```

- [ ] **Step 2: Run** `uv run pytest tests/integration/test_cli_plan.py -q` — Expected: FAIL (no `plan` command, no example file).
- [ ] **Step 3: Implement** `cli/plan_command.py`, the example profile, the shared CLI helpers and the registration in `cli/main.py`. The existing CLI tests must keep passing unchanged.
- [ ] **Step 4: Run** `uv run pytest -q` — Expected: every test passes.
- [ ] **Step 5: Run it by hand** and paste the first 40 lines of the output and the timing into your report:

```bash
uv run optimiser events build-fixture --db /tmp/strideopt-events.sqlite
time uv run optimiser plan --profile cli/examples/profile_703_3weeks.json --db /tmp/strideopt-events.sqlite --eps-scale 2 --progress
```

Expected: a 20-day plan in well under a minute. `--eps-scale 2` is a run-time setting, not a recommendation for accuracy: see decision M3-16.

- [ ] **Step 6: Update `CLAUDE.md` on disk** — status "M3 complete; next M4 (benchmarks)" and the `plan` command — then commit: `git commit -m "feat: the plan command"`.

---

## Done when

- `uv run pytest -q` passes, including the contract tests on `PhysioModelV1` and exact search == brute force with the real model.
- `optimiser plan` on the three-week example prints a dated plan with predicted splits, absolute targets and `model_provenance`.
- The PR description lists M3-1 … M3-14 from `docs/decisions.md` as [PROPOSED] details for the owner to confirm, and says plainly that every model value is an unfitted placeholder and that full-length blocks are not yet practical (M4).
