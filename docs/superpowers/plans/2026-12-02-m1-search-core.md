# M1 — Search Core Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the schedule search (layered DP in exact and ε modes), a brute-force reference, the athlete-model interface and a hand-checkable ToyModel, and prove DP exact mode equals brute force with property tests.

**Architecture:** A pure Python library (`engine/optimiser`) with no I/O. The DP owns the calendar and the weekly-minutes counter; the athlete model owns everything else and is reached only through the six-method interface of spec §6.1. A thin CLI (`cli/`) loads a toy instance from JSON and prints the plan.

**Tech Stack:** Python 3.12, uv, NumPy (backpointer arrays), pydantic v2 (instance parsing), pytest + hypothesis.

**Spec:** `docs/spec.md` — this plan implements §13 milestone M1 (§2, §4, §6.1, §6.2, §7.1–7.5, §7.7, §7.8, and the M1 parts of §9). M2–M7 each get their own plan after M1 lands.

## Global Constraints

- Python 3.12; dependencies limited to NumPy, pydantic v2, pytest, hypothesis. No numba/Rust (spec §3: optimise only after profiling).
- The engine has no HTTP and no file handling. JSON/CSV reading and writing lives in `cli/`.
- No physiological constant is hard-coded (spec §0). Every ToyModel parameter is a required constructor field with no default.
- Workout durations are multiples of 15 minutes. The weekly counter is an exact integer in 15-minute units.
- Weeks are calendar weeks, Monday–Sunday. The weekly ceiling applies to every week, including partial ones. "At least one session" applies to full weeks only (all seven days are slots).
- Backpointers: workout code `uint8` (so K ≤ 255), parent index `uint32`.
- Ranking is spec §2 exactly: predicted time ≤ goal qualifies (equality qualifies); qualifiers ranked by lowest cost; otherwise best time, ties → lower cost. No tolerance.
- Same input → same output, every run.
- Every [PROPOSED] item this plan adds (listed in Task 1's `docs/decisions.md` step) must be named in the PR description.
- Work on branch `m1-search-core`, not `main`.

## Review Focus

Input classes the spec implies but does not spell out. Each has a test in the task named.

1. **No feasible schedule exists** (e.g. a full week but the ceiling is too small for any session). Expected: a `NoFeasibleSchedule` error with a clear message, from DP and brute force alike; CLI exits with code 2. → Tasks 3, 5, 7.
2. **Block starts or ends mid-week.** Expected: the partial week is exempt from the one-session rule but still obeys the ceiling. → Tasks 5, 6.
3. **Ceiling is not a multiple of 15 minutes** (e.g. 50). Expected: rounded down to whole 15-minute units (50 → 45 usable). → Task 5.
4. **Predicted time exactly equals the goal.** Expected: it qualifies. → Task 3.
5. **Degenerate problem sizes:** zero days, empty catalogue, more than 255 workouts, duplicate workout ids, a duration that is not a multiple of 15. Expected: `ValueError` naming the bad field, before any search runs. → Task 3.

---

## File Structure

```
pyproject.toml                         project, deps, `optimiser` script, pytest config
.gitignore
CLAUDE.md                              (modify) resolved decisions, commands
docs/decisions.md                      spec §11 + M1 proposed details
engine/optimiser/__init__.py
engine/optimiser/model/__init__.py
engine/optimiser/model/interface.py    WorkoutLike, StepResult, AthleteModel
engine/optimiser/model/toy.py          ToyWorkout, ToyEps, ToyModel
engine/optimiser/search/__init__.py
engine/optimiser/search/problem.py     SearchProblem, SearchResult, SearchMeta, NoFeasibleSchedule, weekly_minutes
engine/optimiser/search/brute_force.py brute_force()
engine/optimiser/search/labels.py      Candidate, prune_exact(), prune_eps()
engine/optimiser/search/dp.py          solve()
cli/__init__.py
cli/main.py                            `optimiser solve-toy`
cli/toy_instance.py                    ToyInstance (pydantic) → SearchProblem
cli/examples/toy_instance.json
tests/toy_fixtures.py                  DAY, MODEL, REST, HARD, tiny_problem()
tests/unit/test_toy_model.py
tests/unit/test_problem.py
tests/unit/test_brute_force.py
tests/unit/test_labels.py
tests/unit/test_dp.py
tests/property/strategies.py           hypothesis strategies for toy problems
tests/property/contract.py             reusable P1–P4 checks (PhysioModelV1 reuses them in M3)
tests/property/checks.py               independent schedule re-simulation
tests/property/test_toy_contract.py
tests/property/test_dp_vs_brute.py
tests/property/test_plan_rules.py
tests/integration/test_cli.py
```

Brute force, DP and `tests/property/checks.py` each implement the calendar rules separately on purpose: brute force and `checks.py` group days by `date.isocalendar()`, the DP detects Sundays. Do not factor them into a shared helper — the property tests are only worth something if the three do not share a bug.

---

### Task 1: Project scaffold and docs

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `docs/decisions.md`, `engine/optimiser/__init__.py`, `engine/optimiser/model/__init__.py`, `engine/optimiser/search/__init__.py`, `cli/__init__.py`, `tests/unit/test_smoke.py`
- Modify: `CLAUDE.md`

**Interfaces:**
- Produces: importable packages `optimiser`, `optimiser.model`, `optimiser.search`, `cli`; commands `uv sync` and `uv run pytest`.

- [ ] **Step 1: Create the branch**

```bash
git switch -c m1-search-core
```

- [ ] **Step 2: Write the failing test** in `tests/unit/test_smoke.py`

```python
def test_packages_import():
    import optimiser, optimiser.model, optimiser.search, cli  # noqa: F401
```

- [ ] **Step 3: Write `pyproject.toml`**

```toml
[project]
name = "strideopt"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = ["numpy>=2.0", "pydantic>=2.7"]

[project.scripts]
optimiser = "cli.main:main"

[dependency-groups]
dev = ["pytest>=8", "hypothesis>=6.100"]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["engine/optimiser", "cli"]

[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["tests"]
```

`.gitignore`: `.venv/`, `__pycache__/`, `.pytest_cache/`, `.hypothesis/`, `*.egg-info/`, `dist/`. Create the four empty `__init__.py` files.

- [ ] **Step 4: Run** `uv sync && uv run pytest -q` — Expected: `1 passed`.

- [ ] **Step 5: Write `docs/decisions.md`**

Copy the table of spec §11 verbatim under the heading `# Decision log`, then add this section:

```markdown
## M1 implementation details [PROPOSED — flag in the PR]

| # | Detail | Why |
|---|---|---|
| M1-1 | The DP owns the weekly-minutes counter. The model's `State` holds only the model's own quantities; labels are grouped by counter value before `dominates` / `box_key` are called. | Keeps the hard constraint exact and out of every model implementation. "Same discrete part" in P3 holds by construction. |
| M1-2 | "A week has a session" means the week's minutes are > 0. Non-rest workouts must therefore last ≥ 15 min. | Lets the exact counter double as the session check; no extra state. |
| M1-3 | Tie-break: qualifiers by (cost, time); non-qualifiers by (time, cost); then first found in generation order (parent order, then catalogue order). | Deterministic, and cheaper than comparing whole sequences. |
| M1-4 | No feasible schedule at all → `NoFeasibleSchedule` error. | Spec §2 covers "none qualifies" but not "none is feasible". |
| M1-5 | A ceiling that is not a multiple of 15 min is rounded down to 15-min units. | All durations are multiples of 15, so the remainder is unusable anyway. |
| M1-6 | ToyModel: integer-friendly linear decay clamped at 0, fitness capped at `fitness_cap`. | Clamp + cap keep ranges fixed (P4) and keep toy states exact in floating point. |
| M1-7 | M1 CLI command is `optimiser solve-toy --instance …`. `optimiser plan --profile …` arrives with M2/M3, when profiles exist. | Spec §3's `plan` command needs the profile and events DB. |
| M1-8 | Tooling: uv, hatchling, single root `pyproject.toml`. | Spec §3 names Python 3.12 but no packaging tool. |
```

- [ ] **Step 6: Update `CLAUDE.md`**

Replace the sections "Version 1 scope", "Open design decisions", "Status" and "Working conventions" so that the file says, in this order: `docs/spec.md` is the source of truth and wins over anything older; V1 scope as in spec §1 (input = goal event, goal time, block dates, weekly hours ceiling, gender/age group, benchmarks; no availability days, no per-workout explanations); the five former open decisions are settled by spec §2, §6, §7 and §3 and logged in `docs/decisions.md` (single file, not a `docs/decisions/` folder); status = M1 in progress, with the build order of spec §13; commands `uv sync`, `uv run pytest`, `uv run optimiser solve-toy --instance cli/examples/toy_instance.json`. Keep the first two paragraphs and the "Engineering goal" section, changing "schedule + explanation" to "schedule + model provenance".

- [ ] **Step 7: Commit**

```bash
git add -A && git commit -m "chore: scaffold project, add spec and decision log"
```

---

### Task 2: Model interface and ToyModel

**Files:**
- Create: `engine/optimiser/model/interface.py`, `engine/optimiser/model/toy.py`, `tests/toy_fixtures.py`
- Test: `tests/unit/test_toy_model.py`

**Interfaces:**
- Produces, in `optimiser.model.interface`:

```python
class WorkoutLike(Protocol):
    @property
    def id(self) -> str: ...
    @property
    def duration_min(self) -> int: ...

class StepResult[S](NamedTuple):
    feasible: bool
    next_state: S | None      # None iff not feasible
    cost: float               # 0.0 when not feasible

class AthleteModel[S, W](Protocol):
    def initial_state(self, profile: Any, event: Any) -> S: ...
    def step(self, state: S, day: date, workout: W) -> StepResult[S]: ...
    def overnight(self, state: S) -> S: ...
    def race_performance(self, state: S, event: Any, stratum: Any) -> float: ...
    def dominates(self, a: S, b: S) -> bool: ...     # reflexive: dominates(a, a) is True
    def box_key(self, state: S, eps: Any) -> tuple: ...
```

- Produces, in `optimiser.model.toy`:

```python
ToyState = tuple[float, float]          # (fitness, fatigue)

@dataclass(frozen=True)
class ToyWorkout:
    id: str
    duration_min: int
    gain: float
    load: float

@dataclass(frozen=True)
class ToyEps:
    fitness: float
    fatigue: float

@dataclass(frozen=True)
class ToyModel:                         # all fields required, no defaults
    fitness_decay: float
    fatigue_decay: float
    fatigue_cap: float
    fitness_cap: float
    base_time_s: float
    seconds_per_fitness: float
    race_fatigue_penalty_s: float
    initial_fitness: float
    initial_fatigue: float
```

ToyModel rules (the whole model — spec §6.2):

```
step((fit, fat), day, w):
    pre      = max(0, fat − fatigue_decay)
    feasible = pre + w.load ≤ fatigue_cap
    fit'     = min(fitness_cap, max(0, fit − fitness_decay) + w.gain)
    fat'     = pre + w.load
    cost     = fat'
overnight((fit, fat))        = (max(0, fit − fitness_decay), max(0, fat − fatigue_decay))
race_performance((fit, fat)) = base_time_s − seconds_per_fitness·fit + race_fatigue_penalty_s·fat
dominates(a, b)              = a.fit ≥ b.fit and a.fat ≤ b.fat
box_key((fit, fat), eps)     = (int(min(fit, fitness_cap) // eps.fitness), int(min(fat, fatigue_cap) // eps.fatigue))
initial_state(profile, event) = (initial_fitness, initial_fatigue)      # both arguments ignored
```

`day`, `event` and `stratum` are ignored by ToyModel.

- [ ] **Step 1: Write the shared fixtures and the failing tests**

`tests/toy_fixtures.py` (importable from every test because `pythonpath = ["tests"]`):

```python
from datetime import date
from optimiser.model.toy import ToyModel, ToyWorkout

DAY = date(2026, 1, 5)                  # a Monday
MODEL = ToyModel(fitness_decay=1, fatigue_decay=2, fatigue_cap=10, fitness_cap=20,
                 base_time_s=1000, seconds_per_fitness=10, race_fatigue_penalty_s=2,
                 initial_fitness=0, initial_fatigue=0)
HARD = ToyWorkout("hard", 60, gain=3, load=6)
REST = ToyWorkout("rest", 0, gain=0, load=0)
```

`tests/unit/test_toy_model.py`:

```python
from optimiser.model.toy import ToyEps
from toy_fixtures import DAY, HARD, MODEL, REST

def test_step_applies_decay_then_workout():
    r = MODEL.step((5, 4), DAY, HARD)
    assert (r.feasible, r.next_state, r.cost) == (True, (7, 8), 8)

def test_step_feasible_exactly_at_cap():
    assert MODEL.step((5, 6), DAY, HARD).feasible          # 4 + 6 == 10

def test_step_infeasible_above_cap():
    r = MODEL.step((5, 7), DAY, HARD)                       # 5 + 6 > 10
    assert (r.feasible, r.next_state) == (False, None)

def test_rest_decays_and_clamps_at_zero():
    r = MODEL.step((5, 1), DAY, REST)
    assert (r.next_state, r.cost) == ((4, 0), 0)

def test_fitness_is_capped():
    assert MODEL.step((19, 0), DAY, HARD).next_state == (20, 6)

def test_overnight_and_race_performance():
    assert MODEL.overnight((7, 8)) == (6, 6)
    assert MODEL.race_performance((7, 8), None, None) == 1000 - 70 + 16

def test_dominates_is_reflexive_and_directional():
    assert MODEL.dominates((5, 2), (5, 2))
    assert MODEL.dominates((5, 2), (4, 3))
    assert not MODEL.dominates((4, 3), (5, 2))
    assert not MODEL.dominates((5, 3), (4, 2))             # fitter but more tired

def test_box_key_floors_and_clamps():
    eps = ToyEps(fitness=2.0, fatigue=3.0)
    assert MODEL.box_key((7.0, 8.0), eps) == (3, 2)
    assert MODEL.box_key((25.0, 0.0), eps) == (10, 0)      # fitness clamped to cap 20

def test_initial_state():
    assert MODEL.initial_state(None, None) == (0, 0)
```

- [ ] **Step 2: Run** `uv run pytest tests/unit/test_toy_model.py -q` — Expected: FAIL, `ModuleNotFoundError: optimiser.model.toy`.
- [ ] **Step 3: Implement** `interface.py` and `toy.py` exactly as in the Interfaces block. `ToyModel` holds no mutable state.
- [ ] **Step 4: Run** the same command — Expected: `9 passed`.
- [ ] **Step 5: Commit** — `git commit -am "feat: athlete model interface and ToyModel"` (after `git add` of the new files).

---

### Task 3: Problem types and brute-force reference

**Files:**
- Create: `engine/optimiser/search/problem.py`, `engine/optimiser/search/brute_force.py`
- Modify: `tests/toy_fixtures.py`
- Test: `tests/unit/test_problem.py`, `tests/unit/test_brute_force.py`

**Interfaces:**
- Consumes: `AthleteModel`, `WorkoutLike` (Task 2).
- Produces, in `optimiser.search.problem`:

```python
class NoFeasibleSchedule(Exception): ...

@dataclass(frozen=True)
class SearchProblem[S, W: WorkoutLike]:
    model: AthleteModel[S, W]
    workouts: tuple[W, ...]        # position = workout code in backpointers
    start_date: date               # slot d is start_date + d days
    num_days: int                  # D
    ceiling_minutes: int
    goal_seconds: float
    initial_state: S
    event: Any = None
    stratum: Any = None
    # __post_init__ raises ValueError when: num_days < 1; workouts empty or more than 255;
    # duplicate ids; a duration negative or not a multiple of 15; ceiling_minutes < 0.
    # The message names the offending field.

    @property
    def ceiling_units(self) -> int: ...       # ceiling_minutes // 15

@dataclass(frozen=True)
class SearchMeta:
    mode: str                      # "exact" | "eps" | "brute_force"
    eps: str | None                # repr(eps) in eps mode, else None
    layers: int                    # D
    max_labels: int                # largest layer after pruning (brute force: schedules evaluated)
    labels_per_layer: tuple[int, ...]   # empty for brute force
    runtime_s: float

@dataclass(frozen=True)
class SearchResult:
    qualified: bool
    predicted_seconds: float
    total_cost: float
    schedule: tuple[str, ...]      # workout id per slot, length D
    meta: SearchMeta

def weekly_minutes(problem: SearchProblem, schedule: Sequence[str]) -> list[tuple[date, int]]:
    """(Monday of the week, minutes used) for each calendar week touched by the block, in order."""
```

- Produces, in `optimiser.search.brute_force`:

```python
def brute_force(problem: SearchProblem, max_schedules: int = 10_000_000) -> SearchResult
# Raises ValueError if K**D > max_schedules; NoFeasibleSchedule if no schedule passes every rule.
```

- Produces, in `tests/toy_fixtures.py`: `tiny_problem(goal_seconds, ceiling_minutes=120, start=date(2026, 1, 5), num_days=3)` — a plain function returning a `SearchProblem` with `MODEL`, workouts `(REST, HARD)` in that order, initial state `(0, 0)`.

Hand-computed truth for `tiny_problem` (Monday start, 3 days, ceiling 120; r = rest, h = hard):

| Schedule | Cost | Predicted time |
|---|---|---|
| r r r | 0 | 1000 |
| r r h | 6 | 988 |
| r h r | 10 | 994 |
| h r r | 12 | 1000 |
| r h h | 16 | 976 |
| h r h | 18 | 982 |
| h h r | 24 | 982 |
| h h h | — | over the ceiling (180 > 120) |

- [ ] **Step 1: Write the failing tests**

`tests/unit/test_problem.py`:

```python
import dataclasses, pytest
from datetime import date
from toy_fixtures import tiny_problem
from optimiser.model.toy import ToyWorkout
from optimiser.search.problem import weekly_minutes

@pytest.mark.parametrize("change, field", [
    ({"num_days": 0}, "num_days"),
    ({"workouts": ()}, "workouts"),
    ({"workouts": tuple(ToyWorkout(f"w{i}", 15, 1, 1) for i in range(256))}, "workouts"),
    ({"workouts": (ToyWorkout("a", 15, 1, 1), ToyWorkout("a", 30, 1, 1))}, "id"),
    ({"workouts": (ToyWorkout("a", 20, 1, 1),)}, "duration_min"),
    ({"ceiling_minutes": -15}, "ceiling_minutes"),
])
def test_invalid_problem_is_rejected(change, field):
    with pytest.raises(ValueError, match=field):
        dataclasses.replace(tiny_problem(990), **change)

def test_ceiling_rounds_down_to_15_minute_units():
    assert tiny_problem(990, ceiling_minutes=50).ceiling_units == 3

def test_weekly_minutes_groups_by_calendar_week():
    p = tiny_problem(990, start=date(2026, 1, 10), num_days=3)      # Sat, Sun, Mon
    assert weekly_minutes(p, ("hard", "rest", "hard")) == [(date(2026, 1, 5), 60), (date(2026, 1, 12), 60)]
```

`tests/unit/test_brute_force.py`:

```python
import dataclasses, pytest
from toy_fixtures import REST, tiny_problem
from optimiser.model.toy import ToyWorkout
from optimiser.search.brute_force import brute_force
from optimiser.search.problem import NoFeasibleSchedule

JUNK = ToyWorkout("junk", 15, gain=0, load=1)     # tires, never improves the time

def outcome(r):
    return (r.qualified, r.schedule, r.total_cost, r.predicted_seconds)

def test_cheapest_qualifier_wins_over_faster_one():
    assert outcome(brute_force(tiny_problem(990))) == (True, ("rest", "rest", "hard"), 6, 988)

def test_only_qualifier_is_returned():
    assert outcome(brute_force(tiny_problem(980))) == (True, ("rest", "hard", "hard"), 16, 976)

def test_time_equal_to_goal_qualifies():
    assert outcome(brute_force(tiny_problem(976))) == (True, ("rest", "hard", "hard"), 16, 976)

def test_no_qualifier_returns_best_time():
    assert outcome(brute_force(tiny_problem(970))) == (False, ("rest", "hard", "hard"), 16, 976)

def test_ceiling_removes_the_two_session_schedules():
    # ceiling 60 leaves rrr (0, 1000), rrh (6, 988), rhr (10, 994), hrr (12, 1000)
    assert outcome(brute_force(tiny_problem(900, ceiling_minutes=60))) == (False, ("rest", "rest", "hard"), 6, 988)

def test_no_qualifier_tie_on_time_takes_lower_cost():
    # every schedule predicts 1000; junk is listed first, so "first found" alone would return junk ×3 (cost 3)
    p = dataclasses.replace(tiny_problem(900), workouts=(JUNK, REST))
    assert outcome(brute_force(p)) == (False, ("rest", "rest", "rest"), 0, 1000)

def test_full_week_needs_a_session():
    # Mon–Sun is a full week; cheapest way to hold one session is hard on the last day
    r = brute_force(tiny_problem(2000, num_days=7))
    assert r.schedule.count("hard") == 1 and r.total_cost == 6

def test_partial_week_may_be_all_rest():
    r = brute_force(tiny_problem(2000, num_days=6))               # Mon–Sat
    assert r.schedule == ("rest",) * 6 and r.total_cost == 0

def test_no_feasible_schedule_raises():
    with pytest.raises(NoFeasibleSchedule):
        brute_force(tiny_problem(2000, ceiling_minutes=45, num_days=7))   # full week, hard is 60 min

def test_refuses_oversized_instance():
    with pytest.raises(ValueError, match="max_schedules"):
        brute_force(tiny_problem(990, num_days=30))
```

- [ ] **Step 2: Run** `uv run pytest tests/unit/test_problem.py tests/unit/test_brute_force.py -q` — Expected: FAIL on import.
- [ ] **Step 3: Implement `problem.py`** as in the Interfaces block.
- [ ] **Step 4: Implement `brute_force.py`**

Depth-first over workout codes in catalogue order, carrying (state, cost) down the tree so shared prefixes are computed once; abandon a prefix as soon as `model.step` is infeasible. Work out each slot's week group once, before the search, from `date.isocalendar()[:2]`. For each complete schedule: reject it if any group's minutes exceed `ceiling_units * 15`, or if a group with 7 slots has 0 minutes. For survivors: `time = race_performance(overnight(state), event, stratum)`. Keep the best under this key, first found wins ties: `(0, cost, time)` if `time <= goal_seconds` else `(1, time, cost)`. `meta.max_labels` = number of schedules that reached the ranking step.

- [ ] **Step 5: Run** the same command — Expected: `18 passed`.
- [ ] **Step 6: Commit** — `git commit -m "feat: search problem types and brute-force reference"`.

---

### Task 4: Label pruning

**Files:**
- Create: `engine/optimiser/search/labels.py`
- Test: `tests/unit/test_labels.py`

**Interfaces:**
- Consumes: `AthleteModel.dominates`, `AthleteModel.box_key` (Task 2).
- Produces:

```python
class Candidate[S](NamedTuple):
    state: S
    week_units: int     # 15-min units used so far this calendar week
    cost: float
    parent: int         # index into the previous layer's survivors
    code: int           # workout code

def prune_exact[S](cands: list[Candidate[S]], model: AthleteModel) -> list[Candidate[S]]
def prune_eps[S](cands: list[Candidate[S]], model: AthleteModel, eps: Any) -> list[Candidate[S]]
```

Both return survivors **in their input order** and never compare candidates with different `week_units`.

- [ ] **Step 1: Write the failing tests** in `tests/unit/test_labels.py`

```python
from optimiser.model.toy import ToyEps
from optimiser.search.labels import Candidate, prune_eps, prune_exact
from toy_fixtures import MODEL

def c(fit, fat, cost, week=0, parent=0, code=0):
    return Candidate((fit, fat), week, cost, parent, code)

def test_exact_drops_dominated_and_costlier():
    a, b = c(5, 2, 3), c(4, 3, 4)
    assert prune_exact([b, a], MODEL) == [a]

def test_exact_keeps_dominated_but_cheaper():
    a, b = c(5, 2, 3), c(4, 3, 2)
    assert prune_exact([a, b], MODEL) == [a, b]

def test_exact_keeps_incomparable_states():
    a, b = c(5, 3, 1), c(4, 2, 1)
    assert prune_exact([a, b], MODEL) == [a, b]

def test_exact_never_compares_across_week_counters():
    a, b = c(5, 2, 3, week=0), c(4, 3, 4, week=2)
    assert prune_exact([a, b], MODEL) == [a, b]

def test_exact_keeps_exactly_one_of_identical_labels():
    a, b = c(5, 2, 3, parent=0), c(5, 2, 3, parent=1)
    assert prune_exact([a, b], MODEL) == [a]

def test_eps_keeps_cheapest_per_box_with_exact_values():
    eps = ToyEps(2.0, 2.0)
    a, b, d = c(4.0, 2.0, 5), c(5.5, 3.5, 4), c(6.0, 2.0, 9)      # a, b share box (2, 1); d is box (3, 1)
    assert prune_eps([a, b, d], MODEL, eps) == [b, d]              # b unrounded

def test_eps_tie_keeps_first_and_separates_week_counters():
    eps = ToyEps(2.0, 2.0)
    a, b, d = c(4, 2, 5), c(5, 3, 5), c(4, 2, 7, week=1)
    assert prune_eps([a, b, d], MODEL, eps) == [a, d]
```

- [ ] **Step 2: Run** `uv run pytest tests/unit/test_labels.py -q` — Expected: FAIL on import.
- [ ] **Step 3: Implement `labels.py`**

`prune_exact`: bucket by `week_units`; inside a bucket visit candidates in order of (cost, input position) and keep one unless an already-kept candidate dominates it (every kept one has cost ≤ its cost; when a candidate is kept, also drop already-kept candidates of equal cost that it dominates, so the result is the §7.3 non-dominated set whatever the input order; reflexive `dominates` removes duplicates). `prune_eps`: dict keyed by `(week_units, model.box_key(state, eps))`, replace only on strictly lower cost.

- [ ] **Step 4: Run** the same command — Expected: `7 passed`.
- [ ] **Step 5: Commit** — `git commit -m "feat: exact and epsilon label pruning"`.

---

### Task 5: Layered DP

**Files:**
- Create: `engine/optimiser/search/dp.py`
- Test: `tests/unit/test_dp.py`

**Interfaces:**
- Consumes: `SearchProblem`, `SearchResult`, `SearchMeta`, `NoFeasibleSchedule` (Task 3); `Candidate`, `prune_exact`, `prune_eps` (Task 4).
- Produces:

```python
def solve(problem: SearchProblem,
          mode: Literal["exact", "eps"] = "exact",
          eps: Any = None,
          progress: Callable[[int, int], None] | None = None) -> SearchResult
# ValueError if mode == "eps" and eps is None, or mode == "exact" and eps is not None.
# NoFeasibleSchedule if a layer ends up empty.
# progress(layers_done, D) is called once per day, after that day's layer is pruned.
```

Algorithm (spec §7.2, §7.5, §7.7), for day d = 0 … D−1 with `day = start_date + d`:

1. For each survivor of the previous layer (index order), for each workout (code order): skip if `week_units + duration_min // 15 > ceiling_units`; skip if `model.step` is infeasible; otherwise emit a `Candidate` with the new counter and `cost + r.cost`.
2. If `day` is a Sunday: when `d >= 6` (the week's Monday is a slot, so the week is full) drop candidates whose counter is 0; then set every remaining counter to 0. Do this **before** pruning so labels from different weekly totals can prune each other.
3. Prune with the active mode. Empty result → `NoFeasibleSchedule` naming the day.
4. Store that layer's `parent` column as a NumPy `uint32` array and `code` column as `uint8`; keep states and costs only for the current layer.

Final: for each last-layer label compute `time = race_performance(overnight(state), event, stratum)`; pick the minimum of `(0, cost, time)` if `time <= goal_seconds` else `(1, time, cost)`, first label wins ties; walk the backpointer arrays to rebuild the schedule.

- [ ] **Step 1: Write the failing tests** in `tests/unit/test_dp.py`

```python
import dataclasses, pytest
from datetime import date
from toy_fixtures import REST, tiny_problem
from optimiser.model.toy import ToyEps, ToyWorkout
from optimiser.search.dp import solve
from optimiser.search.problem import NoFeasibleSchedule

EASY = ToyWorkout("easy", 30, gain=1, load=1)

def outcome(r):
    return (r.qualified, r.schedule, r.total_cost, r.predicted_seconds)

@pytest.mark.parametrize("goal, expected", [
    (990, (True, ("rest", "rest", "hard"), 6, 988)),
    (980, (True, ("rest", "hard", "hard"), 16, 976)),
    (976, (True, ("rest", "hard", "hard"), 16, 976)),     # equality qualifies
    (970, (False, ("rest", "hard", "hard"), 16, 976)),    # fallback: best time
])
def test_matches_hand_computed_table(goal, expected):
    assert outcome(solve(tiny_problem(goal))) == expected

def with_easy(p):
    return dataclasses.replace(p, workouts=p.workouts + (EASY,))

def test_partial_first_week_exempt_full_second_week_needs_session():
    # Wed 7 Jan … Sun 18 Jan: slots 0–4 are a partial week, slots 5–11 a full one
    r = solve(with_easy(tiny_problem(2000, start=date(2026, 1, 7), num_days=12)))
    assert r.schedule[:5] == ("rest",) * 5
    assert sorted(r.schedule[5:]) == ["easy"] + ["rest"] * 6
    assert r.total_cost == 1

def test_partial_last_week_exempt():
    r = solve(with_easy(tiny_problem(2000, num_days=6)))           # Mon–Sat
    assert r.schedule == ("rest",) * 6

def test_ceiling_applies_inside_a_partial_week():
    # Wed–Fri, ceiling 60: at most one hard, so the 976 plan (two hards) is unreachable
    r = solve(tiny_problem(900, ceiling_minutes=60, start=date(2026, 1, 7)))
    assert outcome(r) == (False, ("rest", "rest", "hard"), 6, 988)

def test_counter_resets_on_monday():
    # Sat, Sun, Mon with ceiling 60. Two hards fit only if they sit in different weeks:
    # r h h (16, 976) and h r h (18, 982) are allowed, h h r is not. Without the reset nothing beats 988.
    r = solve(tiny_problem(985, ceiling_minutes=60, start=date(2026, 1, 10)))
    assert outcome(r) == (True, ("rest", "hard", "hard"), 16, 976)

def test_no_qualifier_tie_on_time_takes_lower_cost():
    # every schedule predicts 1000; junk is listed first, so label order alone would return junk ×3 (cost 3)
    junk = ToyWorkout("junk", 15, gain=0, load=1)
    p = dataclasses.replace(tiny_problem(900), workouts=(junk, REST))
    assert outcome(solve(p)) == (False, ("rest", "rest", "rest"), 0, 1000)

def test_ceiling_not_multiple_of_15_rounds_down():
    p = with_easy(tiny_problem(2000, ceiling_minutes=50, num_days=7))   # 45 usable: easy fits, hard does not
    r = solve(p)
    assert "hard" not in r.schedule and r.schedule.count("easy") == 1

def test_no_feasible_schedule_raises():
    with pytest.raises(NoFeasibleSchedule):
        solve(tiny_problem(2000, ceiling_minutes=45, num_days=7))

def test_eps_mode_with_fine_boxes_matches_exact():
    for goal in (990, 980, 970):
        assert outcome(solve(tiny_problem(goal), "eps", ToyEps(0.5, 0.5))) == outcome(solve(tiny_problem(goal)))

def test_mode_and_eps_must_agree():
    with pytest.raises(ValueError):
        solve(tiny_problem(990), "eps")
    with pytest.raises(ValueError):
        solve(tiny_problem(990), "exact", ToyEps(1, 1))

def test_progress_and_meta():
    calls = []
    r = solve(tiny_problem(990), progress=lambda done, total: calls.append((done, total)))
    assert calls == [(1, 3), (2, 3), (3, 3)]
    assert (r.meta.mode, r.meta.eps, r.meta.layers) == ("exact", None, 3)
    assert len(r.meta.labels_per_layer) == 3 and r.meta.max_labels == max(r.meta.labels_per_layer)

def test_same_input_gives_same_schedule():
    p = with_easy(tiny_problem(985, num_days=10))
    assert solve(p).schedule == solve(p).schedule
```

- [ ] **Step 2: Run** `uv run pytest tests/unit/test_dp.py -q` — Expected: FAIL on import.
- [ ] **Step 3: Implement `solve`** following the algorithm above.
- [ ] **Step 4: Run** the same command — Expected: `15 passed`.
- [ ] **Step 5: Commit** — `git commit -m "feat: layered DP search with exact and epsilon modes"`.

---

### Task 6: Property tests

**Files:**
- Create: `tests/property/strategies.py`, `tests/property/contract.py`, `tests/property/checks.py`
- Test: `tests/property/test_toy_contract.py`, `tests/property/test_dp_vs_brute.py`, `tests/property/test_plan_rules.py`

**Interfaces:**
- Consumes: everything from Tasks 2–5.
- Produces (test-side, reused by M3 and M4):

```python
# strategies.py
def toy_models() -> SearchStrategy[ToyModel]
def toy_workouts(max_k: int) -> SearchStrategy[tuple[ToyWorkout, ...]]
def toy_problems(max_days: int, max_k: int) -> SearchStrategy[SearchProblem]
def dominating_toy_pairs(model: ToyModel) -> SearchStrategy[tuple[ToyState, ToyState]]   # (a, b), a dominates b

# contract.py — model-agnostic; each raises AssertionError on violation
def check_markov(model, state, day, workout) -> None            # P1
def check_non_negative_cost(model, state, day, workout) -> None # P2
def check_monotone(model, a, b, day, workout, event=None, stratum=None) -> None   # P3, given dominates(a, b)

# checks.py — third, independent implementation of the rules
def simulate(problem, schedule) -> tuple[float, float]   # (total_cost, predicted_seconds); AssertionError if any rule is broken
```

Strategy ranges (all integers, so toy arithmetic is exact in floats): `fitness_decay` 0–3, `fatigue_decay` 0–4, `fatigue_cap` 4–15, `fitness_cap` 5–30, `base_time_s` 1000, `seconds_per_fitness` 1–20, `race_fatigue_penalty_s` 0–10, initial fitness 0–`fitness_cap`, initial fatigue 0–`fatigue_cap`. Workouts: 1–`max_k` entries, ids `w0…`; with probability ½ the first is rest `(0 min, 0, 0)`; the others have duration 15–120 in steps of 15, gain 0–5, load 0–8. Problems: `start_date` any day of 2026, `num_days` 1–`max_days`, `ceiling_minutes` any integer 0–300, `goal_seconds` = 1000 + an integer in −60…20.

`check_markov`: call `step` twice with equal arguments, interleaving a call on a different state, and assert equal results. `check_monotone` asserts the four bullets of spec P3 plus `dominates(overnight(a), overnight(b))`. `simulate` replays the schedule through `model.step`, asserts every step feasible, groups slots by `isocalendar()`, asserts each week's minutes ≤ `(ceiling_minutes // 15) * 15` and each 7-slot week has minutes > 0, and returns the totals.

- [ ] **Step 1: Write the tests**

`tests/property/test_toy_contract.py`:

```python
from datetime import date
from hypothesis import given, strategies as st
from contract import check_markov, check_monotone, check_non_negative_cost
from strategies import dominating_toy_pairs, toy_models, toy_workouts
from optimiser.model.toy import ToyEps

DAY = date(2026, 1, 5)

@given(st.data())
def test_toy_model_satisfies_p1_p2_p3(data):
    model = data.draw(toy_models())
    a, b = data.draw(dominating_toy_pairs(model))
    for w in data.draw(toy_workouts(max_k=4)):
        check_markov(model, b, DAY, w)
        check_non_negative_cost(model, b, DAY, w)
        check_monotone(model, a, b, DAY, w)

@given(st.data())
def test_toy_box_keys_stay_in_a_range_fixed_by_parameters(data):      # P4
    model = data.draw(toy_models())
    eps = ToyEps(data.draw(st.sampled_from([0.5, 1.0, 2.5])), data.draw(st.sampled_from([0.5, 1.0, 2.5])))
    state = (data.draw(st.floats(0, 1e6)), data.draw(st.floats(0, 1e6)))   # far beyond any block length
    kf, kt = model.box_key(state, eps)
    assert 0 <= kf <= model.fitness_cap // eps.fitness
    assert 0 <= kt <= model.fatigue_cap // eps.fatigue
```

`tests/property/test_dp_vs_brute.py`:

```python
import pytest
from hypothesis import given, settings
from checks import simulate
from strategies import toy_problems
from optimiser.model.toy import ToyEps
from optimiser.search.brute_force import brute_force
from optimiser.search.dp import solve
from optimiser.search.problem import NoFeasibleSchedule

def agree(problem, dp_run):
    try:
        ref = brute_force(problem)
    except NoFeasibleSchedule:
        with pytest.raises(NoFeasibleSchedule):
            dp_run(problem)
        return
    got = dp_run(problem)
    assert got.qualified == ref.qualified
    assert got.total_cost == pytest.approx(ref.total_cost, abs=1e-9)
    assert got.predicted_seconds == pytest.approx(ref.predicted_seconds, abs=1e-9)
    assert simulate(problem, got.schedule) == pytest.approx((got.total_cost, got.predicted_seconds), abs=1e-9)

@settings(max_examples=200, deadline=None)
@given(toy_problems(max_days=7, max_k=6))
def test_exact_dp_equals_brute_force(problem):
    agree(problem, solve)

@settings(max_examples=200, deadline=None)
@given(toy_problems(max_days=10, max_k=3))                 # long enough to cross a full week from any start day
def test_exact_dp_equals_brute_force_across_week_boundaries(problem):
    agree(problem, solve)

@settings(max_examples=200, deadline=None)
@given(toy_problems(max_days=7, max_k=6))
def test_eps_to_zero_reproduces_exact(problem):            # toy states are integers; 0.5-wide boxes never merge two
    agree(problem, lambda p: solve(p, "eps", ToyEps(0.5, 0.5)))
```

`tests/property/test_plan_rules.py`:

```python
import pytest
from hypothesis import given, settings, strategies as st
from checks import simulate
from strategies import toy_problems
from optimiser.model.toy import ToyEps
from optimiser.search.dp import solve
from optimiser.search.problem import NoFeasibleSchedule

@settings(max_examples=100, deadline=None)
@given(toy_problems(max_days=35, max_k=5), st.sampled_from([None, ToyEps(2.0, 2.0), ToyEps(5.0, 3.0)]))
def test_returned_plans_obey_every_rule_and_report_true_totals(problem, eps):
    try:
        r = solve(problem, "eps", eps) if eps else solve(problem)
    except NoFeasibleSchedule:
        return
    assert len(r.schedule) == problem.num_days
    assert simulate(problem, r.schedule) == pytest.approx((r.total_cost, r.predicted_seconds), abs=1e-9)
    assert r.qualified == (r.predicted_seconds <= problem.goal_seconds)
```

- [ ] **Step 2: Implement** `strategies.py`, `contract.py`, `checks.py` as specified in the Interfaces block.
- [ ] **Step 3: Check the tests can fail.** Temporarily change `prune_exact` to keep only the single cheapest candidate per bucket and run `uv run pytest tests/property/test_dp_vs_brute.py -q` — Expected: FAIL with a hypothesis counterexample. Revert the change.
- [ ] **Step 4: Run** `uv run pytest tests/property -q` — Expected: `6 passed`. If the brute-force comparison takes over two minutes, lower `max_examples` to 100 rather than shrinking `max_days`/`max_k`.
- [ ] **Step 5: Commit** — `git commit -m "test: contract, DP-vs-brute-force and plan-rule property tests"`.

---

### Task 7: CLI

**Files:**
- Create: `cli/toy_instance.py`, `cli/main.py`, `cli/examples/toy_instance.json`
- Test: `tests/integration/test_cli.py`
- Modify: `CLAUDE.md` (status line)

**Interfaces:**
- Consumes: `solve`, `brute_force`, `SearchProblem`, `weekly_minutes`, `NoFeasibleSchedule`, `ToyModel`, `ToyWorkout`, `ToyEps`.
- Produces:

```python
# cli/toy_instance.py
class ToyInstance(BaseModel):          # pydantic, extra="forbid"
    model: ToyModelParams              # the nine ToyModel fields, all required
    workouts: list[ToyWorkoutParams]   # id, duration_min, gain, load
    start_date: date
    num_days: int
    ceiling_minutes: int
    goal_seconds: float
    def to_problem(self) -> SearchProblem: ...

# cli/main.py
def main(argv: list[str] | None = None) -> int
```

Command: `optimiser solve-toy --instance PATH [--mode exact|eps] [--eps-fitness F --eps-fatigue F] [--brute-force] [--out PATH]`. `--mode eps` requires both eps flags. `--out` ending `.csv` writes columns `date,workout_id,duration_min`; ending `.json` writes the JSON below; anything else is an error. Without `--out`, the JSON goes to stdout.

```json
{ "qualified": true, "predicted_seconds": 988.0, "goal_seconds": 990.0, "miss_seconds": null,
  "total_cost": 6.0,
  "days": [ {"date": "2026-01-05", "workout_id": "rest", "duration_min": 0} ],
  "weekly_summary": [ {"week_start": "2026-01-05", "minutes_used": 60, "ceiling_minutes": 120} ],
  "search_meta": {"mode": "exact", "eps": null, "layers": 3, "max_labels": 4, "runtime_s": 0.001} }
```

`miss_seconds` = `predicted_seconds − goal_seconds` when not qualified, else `null`. Exit codes: 0 success (qualified or not); 2 for `NoFeasibleSchedule`, an invalid instance or bad flags, with a one-line message on stderr and nothing on stdout.

`cli/examples/toy_instance.json` is `tiny_problem(990)` written out: the `MODEL` parameters from `tests/toy_fixtures.py`, workouts rest then hard, `start_date` `2026-01-05`, `num_days` 3, `ceiling_minutes` 120, `goal_seconds` 990.

- [ ] **Step 1: Write the failing tests** in `tests/integration/test_cli.py`

```python
import csv, json
from pathlib import Path
from cli.main import main

EXAMPLE = Path(__file__).parents[2] / "cli" / "examples" / "toy_instance.json"

def edited(tmp_path, **changes):
    path = tmp_path / "instance.json"
    path.write_text(json.dumps(json.loads(EXAMPLE.read_text()) | changes))
    return str(path)

def test_prints_plan_json(capsys):
    assert main(["solve-toy", "--instance", str(EXAMPLE)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert (out["qualified"], out["predicted_seconds"], out["total_cost"], out["miss_seconds"]) == (True, 988, 6, None)
    assert [d["workout_id"] for d in out["days"]] == ["rest", "rest", "hard"]
    assert out["days"][2] == {"date": "2026-01-07", "workout_id": "hard", "duration_min": 60}
    assert out["weekly_summary"] == [{"week_start": "2026-01-05", "minutes_used": 60, "ceiling_minutes": 120}]
    assert out["search_meta"]["mode"] == "exact"

def test_reports_miss_when_nothing_qualifies(tmp_path, capsys):
    assert main(["solve-toy", "--instance", edited(tmp_path, goal_seconds=970)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert (out["qualified"], out["miss_seconds"]) == (False, 6)

def test_writes_csv(tmp_path):
    target = tmp_path / "plan.csv"
    assert main(["solve-toy", "--instance", str(EXAMPLE), "--out", str(target)]) == 0
    rows = list(csv.DictReader(target.open()))
    assert rows[2] == {"date": "2026-01-07", "workout_id": "hard", "duration_min": "60"}

def test_eps_mode_and_brute_force_agree_with_exact(tmp_path, capsys):
    for flags in (["--mode", "eps", "--eps-fitness", "0.5", "--eps-fatigue", "0.5"], ["--brute-force"]):
        assert main(["solve-toy", "--instance", str(EXAMPLE), *flags]) == 0
        assert json.loads(capsys.readouterr().out)["total_cost"] == 6

def test_no_feasible_schedule_exits_2(tmp_path, capsys):
    assert main(["solve-toy", "--instance", edited(tmp_path, num_days=7, ceiling_minutes=45)]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and "no feasible schedule" in captured.err.lower()

def test_invalid_instance_exits_2(tmp_path, capsys):
    assert main(["solve-toy", "--instance", edited(tmp_path, num_days=0)]) == 2
    assert "num_days" in capsys.readouterr().err

def test_eps_mode_without_eps_flags_exits_2(capsys):
    assert main(["solve-toy", "--instance", str(EXAMPLE), "--mode", "eps"]) == 2
```

- [ ] **Step 2: Run** `uv run pytest tests/integration -q` — Expected: FAIL on import.
- [ ] **Step 3: Implement** `cli/toy_instance.py`, `cli/main.py` (argparse, subcommand `solve-toy`) and the example file.
- [ ] **Step 4: Run** `uv run pytest -q` — Expected: every test passes (smoke 1, toy 9, problem 8, brute force 10, labels 7, dp 15, property 6, cli 7 = 63).
- [ ] **Step 5: Run it by hand** — `uv run optimiser solve-toy --instance cli/examples/toy_instance.json` — Expected: the JSON above with schedule rest, rest, hard.
- [ ] **Step 6: Update `CLAUDE.md` status** to "M1 complete; next M2 (data)" and commit — `git commit -m "feat: solve-toy CLI"`.

---

## Done when

- `uv run pytest -q` passes, including `test_exact_dp_equals_brute_force` (spec §13: "exact mode == brute force across property tests").
- The PR description lists M1-1 … M1-8 from `docs/decisions.md` as [PROPOSED] details for the owner to confirm.
