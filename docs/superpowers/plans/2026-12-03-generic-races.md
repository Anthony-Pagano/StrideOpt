# Generic Races and README Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The race picker offers generic races by distance ("70.3 triathlon", "Marathon", "Half marathon", "10 km") instead of "Synthetic 70.3 (not a real race)", says what field the athlete is compared against, and the repository gets a root README that explains the project and how to run it.

**Architecture:** A generic race is an `Event` row whose id is its event type's name and which has no results of its own, so the existing lookup falls through to the pooled curve of that type. The synthetic fixture gains two races so all four types have a field. The API lists generic races with a description of the field behind each; the web picker shows them and one line about the field.

**Tech Stack:** Python 3.12, uv, SQLAlchemy 2, FastAPI, pydantic v2, pytest; web: Vite, React, TypeScript, Vitest, Playwright, MSW.

**Spec:** the owner's request of 2026-12-03 ("races should be generic, like 70.3, marathon and others") and their choice of "generic names with a swappable field"; `docs/spec.md` §5.1 (events database, pooled lookup) stays binding.

## Design in brief

- **Why the names were "Synthetic …":** the fixture's races are deliberately labelled so made-up results are not mistaken for real ones. That honesty stays; it moves from the race's name to a statement of the field.
- **Generic race:** one per event type that has a pooled curve in the database. Its id is the event type's name (`ironman_70_3`, `marathon`, `half_marathon`, `10k`); its display name comes from the event type ("70.3 triathlon", "Marathon", "Half marathon", "10 km"). No database schema change, so existing database files keep working.
- **The field behind it:** the pooled curve of that type (rows with no `event_id`), which the ingest already writes. An ingest replaces every curve of the types it covers (`delete_event_type_distributions`), so a type's field is either the synthetic fixture or real results, never a mix.
- **Specific races** (the synthetic ones, and real races once ingested) stay in the database and remain valid as `goal_event_id`; the API lists them only on request.

## Global Constraints

- No database schema change. A database built before this change must still open; the API then lists whatever events it has.
- The existing synthetic races `synthetic-703` and `synthetic-marathon` keep their ids, parameters and results: every number computed from them today is unchanged.
- A generic race's numbers for a stratum equal the pooled curve's for that type and stratum.
- The interface never presents synthetic results as real: wherever a race is offered or a plan shown, the field's source is stated.
- No physiological constant in code (spec §0); fixture parameters live in `engine/optimiser/events/fixtures/synthetic_v1.json`.
- Privacy rules of spec §5.1 are untouched: no names or bib numbers anywhere.
- API changes are additive: existing fields keep their names and meaning.
- The repository owner is the only author: commit messages carry no `Co-Authored-By` line and no other attribution trailer, and no file credits an AI tool.
- Work on branch `generic-races` only. Do not push.

## Review Focus

1. **A database built before this change** (no generic rows): the API still starts and lists its events; nothing raises.
2. **A type with results in too few strata:** a generic race whose pooled curve is missing or below `events_min_n_pooled` for the chosen gender and age group gives the same clear "not enough results" answer a specific race gives today, not a crash.
3. **A real ingest after the fixture:** the type's field becomes real, its description changes from synthetic to the real source, and the other types stay synthetic.
4. **The picker with no events, or with only specific races:** the page still works and says what it is showing.
5. **Old links and saved state in the web app** that hold `synthetic-703` as the chosen race: the app does not crash; the user can pick again.

---

### Task 1: Engine — generic races and a four-distance fixture

**Files:**
- Modify: `engine/optimiser/events/types.py` (display names), `engine/optimiser/events/db.py`, `engine/optimiser/events/fixture.py`, `engine/optimiser/events/fixtures/synthetic_v1.json`, `engine/optimiser/events/ingest.py` (call the sync after an ingest)
- Test: `tests/unit/test_event_types.py`, `tests/unit/test_events_db.py`, `tests/unit/test_fixture.py`, `tests/events/test_ingest_scraped.py`

**Interfaces:**
- Produces:

```python
# types.py
EventType.display_name: str        # "70.3 triathlon", "Marathon", "Half marathon", "10 km"

# db.py
def is_generic(event: Event) -> bool                     # event.id == event.event_type
def sync_generic_events(session: Session) -> list[str]   # upsert one generic Event per type that has a pooled curve;
                                                         # delete a generic Event whose type has none; returns their ids
@dataclass(frozen=True)
class FieldInfo:
    source: str          # the distributions' source text
    synthetic: bool      # source is the synthetic fixture's
    races: int           # distinct specific races of the type that have results
    years: str           # as stored, e.g. "2025" or "2015,2016,2017"
def field_info(session: Session, event_id: str) -> FieldInfo   # EventNotFound / DistributionNotFound as get_event_distributions
def list_events(session: Session, *, generic_only: bool = False) -> list[Event]
```

- Fixture: two more races in `synthetic_v1.json`, in the existing shape: `synthetic-half-marathon` (event type `half_marathon`, total median 7200 s) and `synthetic-10k` (event type `10k`, total median 3300 s), each with the marathon's `sigma` and a `rank_multiplier` coprime with `finishers_per_stratum`; name and notes in the style of the existing two. `build_fixture_db` calls `sync_generic_events` after the ingest; so does `ingest_scraped`.

- [ ] **Step 1: Write the failing tests**

```python
def test_display_names():
    assert [event_type(n).display_name for n in ("ironman_70_3", "marathon", "half_marathon", "10k")] == \
        ["70.3 triathlon", "Marathon", "Half marathon", "10 km"]

def test_fixture_has_a_generic_race_per_distance(fixture_session):
    generic = list_events(fixture_session, generic_only=True)
    assert [(e.id, e.name) for e in generic] == [("10k", "10 km"), ("half_marathon", "Half marathon"),
                                                 ("ironman_70_3", "70.3 triathlon"), ("marathon", "Marathon")]
    assert all(is_generic(e) for e in generic)
    assert {e.id for e in list_events(fixture_session)} >= {"synthetic-703", "synthetic-marathon",
                                                             "synthetic-half-marathon", "synthetic-10k"}

def test_a_generic_race_uses_the_pooled_curve(fixture_session):
    s = Stratum("M", "30-34")
    generic = get_event_distributions(fixture_session, "ironman_70_3", s, min_n=200, min_n_pooled=30)
    specific = get_event_distributions(fixture_session, "synthetic-703", s, min_n=10**9, min_n_pooled=30)  # forced to pooled
    assert generic.pooled and generic.segments["total"].quantiles == specific.segments["total"].quantiles

def test_existing_synthetic_races_are_unchanged(fixture_session):
    # literal quantiles of synthetic-703 M 30-34 total and synthetic-marathon F 40-44 total, captured before this change
    ...

def test_field_info_for_the_fixture(fixture_session):
    info = field_info(fixture_session, "half_marathon")
    assert info == FieldInfo(source=SYNTHETIC_SOURCE, synthetic=True, races=1, years="2025")

def test_sync_is_idempotent_and_removes_a_generic_race_with_no_curve(session):
    # run twice: same rows; delete a type's distributions, run again: its generic event is gone, the others stay
    ...

def test_generic_race_with_too_few_results_reports_not_enough(session):          # Review Focus 2
    # a type whose pooled total has n < min_n_pooled for the stratum: DistributionNotFound naming the race and stratum
    ...

def test_a_real_ingest_replaces_the_synthetic_field_for_its_type_only(...):      # Review Focus 3
    # after ingest_scraped for marathon from the test cache: field_info("marathon").synthetic is False and its source is the
    # attribution; field_info("ironman_70_3").synthetic is still True
    ...
```

Tests whose body is `...` are specified by their comment and must be written as real assertions. For "unchanged", capture the literals from the code before changing anything.

- [ ] **Step 2: Run** the four test files. Expected: FAIL.
- [ ] **Step 3: Implement.** `EventType` gains `display_name`. `sync_generic_events` reads which event types have a pooled `total` curve and upserts or deletes generic `Event` rows (name = display name, location empty, course notes "Generic race: compared against every result of this distance in the database."). `upsert_event` refuses an id equal to an event type's name unless it is that type's generic race.
- [ ] **Step 4: Run** `uv run pytest tests/unit tests/events -q`. Expected: PASS, with no existing pin changed.
- [ ] **Step 5: Commit** — `feat: generic races by distance over the pooled field; fixture covers four distances`.

---

### Task 2: API — list generic races and describe the field

**Files:**
- Modify: `api/schemas.py`, `api/main.py`, `api/README.md`
- Test: `tests/api/test_events.py`, `tests/api/test_plans.py`

**Interfaces:**
- Consumes: Task 1's `list_events(generic_only=)`, `field_info`, `is_generic`.
- Produces: `GET /api/events` returns generic races when the database has any, otherwise every event; `GET /api/events?all=true` returns every event, generic first. `EventOut` gains `generic: bool`, `field_source: str`, `field_synthetic: bool`, `field_races: int`, `field_years: str`. The plan result gains nothing; `POST /api/plans` accepts a generic id like any event id.

- [ ] **Step 1: Write the failing tests**

```python
def test_events_lists_generic_races(client):
    body = client.get("/api/events").json()
    assert [(e["id"], e["name"], e["generic"]) for e in body] == [
        ("10k", "10 km", True), ("half_marathon", "Half marathon", True),
        ("ironman_70_3", "70.3 triathlon", True), ("marathon", "Marathon", True)]
    assert all(e["field_synthetic"] and e["field_races"] == 1 and "synthetic" in e["field_source"] for e in body)

def test_events_all_includes_specific_races(client): ...        # generic first, then the four synthetic races, generic False
def test_old_database_without_generic_rows_lists_its_events(...): ...   # Review Focus 1: build a DB, delete the generic rows
def test_strata_and_a_plan_for_a_generic_race(client): ...      # strata non-empty; a short plan job for "ironman_70_3" finishes
def test_unknown_all_value_is_a_422(client): ...                # ?all=maybe
```

- [ ] **Step 2: Run** `uv run pytest tests/api -q`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement**, and update `api/README.md` (endpoint table and one paragraph on generic races and the field description).
- [ ] **Step 4: Run** `uv run pytest tests/api -q`. Expected: PASS.
- [ ] **Step 5: Commit** — `feat(api): events endpoint lists generic races and describes the field behind each`.

---

### Task 3: Web — generic races in the picker, with the field stated

**Files:**
- Modify: `web/openapi.json`, `web/src/api/schema.d.ts` (regenerated with the web scripts against the running API), `web/src/mocks/data.ts`, `web/src/onboarding/steps/GoalStep.tsx`, the plan view's assumptions section, tests and the end-to-end spec that name the old events, `web/README.md`
- Test: the files' existing Vitest and Playwright tests, plus new cases

**Interfaces:**
- Consumes: Task 2's `EventOut` fields.
- Produces: the picker lists generic races by name; under it, one sentence about the chosen race's field — synthetic: "Compared against a synthetic field of finishers, not real race results." — real: "Compared against results from N races (YEARS). Source: SOURCE." The plan view's assumptions section carries the same sentence. The mock mirrors the fixture's four generic races.

- [ ] **Step 1: Write the failing tests:** the picker shows the four names and none containing "Synthetic"; choosing a race shows the synthetic sentence; with a mocked real field (`field_synthetic: false, field_races: 13, field_years: "2015,2016"`) it shows the real sentence with the count; with an empty event list the step explains that the server has no races (Review Focus 4); saved state holding an id the server no longer lists clears the selection without an error (Review Focus 5); the contract test passes against the regenerated `openapi.json`.
- [ ] **Step 2: Run** `npm test` in `web/`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.** Regenerate the snapshot and types with `npm run api:snapshot && npm run api:types` against the API started from this branch with a freshly built fixture database in a scratch directory.
- [ ] **Step 4: Run** `npm run typecheck && npm run lint && npm test && npm run e2e` in `web/`. Expected: PASS.
- [ ] **Step 5: Commit** — `feat(web): generic races in the picker, with the field stated`.

---

### Task 4: Root README

**Files:**
- Create: `README.md`
- Modify: `cli/examples/` only if an example profile is needed that uses a generic race (`profile_703.json` and its tests stay as they are)

The reader is someone arriving from the owner's CV, and anyone who wants to run the project: they have not seen the code or the spec.

Contents, in this order: one paragraph on what StrideOpt does; a short "How it works" (inputs → a model of fitness and fatigue → a search over one workout or rest per day → a dated plan), with the search and the model each in two or three sentences; "Run it" — prerequisites (Python 3.12 with uv, Node 22), then the fewest commands that give a working web app against the real optimiser, and the mock-only shortcut; "Use the command line" with one `profile check` and one `plan` example; "Project layout" as a short table of the top-level folders; "Tests and benchmarks" (commands and what the benchmark report is); "Status and limits", stated plainly: model parameters are unfitted placeholders, the default field is synthetic, the search under-trains at coarse ε scales, a 16-week plan takes minutes at the finest scale; "Further reading" pointing at `docs/spec.md`, `docs/decisions.md`, `benchmarks/report.md`, `api/README.md`, `web/README.md`.

- [ ] **Step 1: Run every command you intend to print**, from a fresh clone of the branch in a scratch directory, and record the output lines that show each worked.
- [ ] **Step 2: Write `README.md`.** Every number comes from a file in the repository (name the file in your report); every command is one you ran. No badge, no AI attribution, no personal details beyond what the repository already shows.
- [ ] **Step 3: Commit** — `docs: README with an overview and how to run`.
