# M7 Real Race Data Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fill the events database with real IRONMAN 70.3 and marathon distributions read from two CC BY 4.0 Zenodo files, without any identifier reaching disk.

**Architecture:** Each source is one large CSV. An adapter streams it once through a polite HTTP client, maps each line to an anonymised `ResultRow`, and writes rows to a cache split by race and year. Ingestion reads selected races from the cache, writes the normalised CSV the existing `ingest_results` expects, and a generator writes a counts-only quality report.

**Tech Stack:** Python 3.12, `httpx` (new), SQLAlchemy, PyYAML, pytest. Run everything with `uv run`.

**Spec:** `docs/data/m7-design.md` (approved design), `docs/data/source-review.md` (source approvals), `docs/spec.md` §5.1. The owner's brief is summarised in Global Constraints.

> **Note (3 Dec 2026):** this plan was executed as written, then amended by one fix wave after the final review. Where the code differs from a task below (the marathon `Agegroup` column, the report header and `Years:` line, name and year checks, parser versions), see "Amendments after the final review" in `docs/data/m7-design.md`.

## Global Constraints

- May create or change only: `engine/optimiser/events/scrapers/**`, `engine/optimiser/events/ingest.py` (additive only), `tests/events/**`, `docs/data/**`, `docs/plans/m7-data-plan.md`, `pyproject.toml` and `uv.lock` (add `httpx` only), `.gitignore`.
- Must not change: `engine/optimiser/model/**`, `search/**`, `config/**`, `events/db.py`, `events/quantiles.py`, `events/types.py`, `events/fixture.py`, `api/**`, `web/**`, `benchmarks/**`, `cli/**`, existing tests, `docs/spec.md`, `docs/decisions.md`.
- `ingest.py` changes are additive: every existing call and test behaves exactly as before. The one exception is Task 7's memory change, which alters how `ingest_results` reads its files but not what it returns or writes.
- Names, bib numbers, ranks, countries and home towns are never written to disk, logs, the DB, error messages or test output. Parsers drop them as each line is read. Error and log messages carry counts and race ids only, never row contents.
- Test fixtures are synthetic files written by hand, with made-up names such as `Test Athlete 1`. Never save real data into the repository.
- No test touches the network. HTTP is tested through `httpx.MockTransport`; time through an injected clock and sleep.
- Nothing under `data/` is committed.
- No request goes to any host except `zenodo.org` and hosts it redirects to.
- New test files go in `tests/events/`. Do not add `__init__.py` there, and do not reuse a basename that exists under `tests/unit/`, `tests/property/` or `tests/integration/` (pytest imports test files by basename).
- Commit after each task with the trailer `Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>`.

## Review Focus

1. **The download drops half-way.** Expected: no cache directory is left, the error says to rerun, and a rerun works. (Task 4)
2. **Zenodo serves a different file version.** Expected: a checksum error naming the expected and actual md5, and no cache. (Task 4)
3. **Ingest is pointed at the synthetic fixture database.** Ingest rebuilds a whole event type, so it would strip the synthetic events' curves. Expected: refusal naming the other events, database untouched. (Task 8)
4. **Ingest runs before fetch, or the settings name a race key the cache lacks.** Expected: one-line error naming the source or key, database untouched. (Task 8)
5. **A previous run was killed and left a partial cache.** Expected: the next run removes it and starts cleanly; a reader never sees partial data. (Task 3)

## File Structure

| File | Responsibility |
|---|---|
| `engine/optimiser/events/scrapers/__init__.py` | Source registry: `SOURCES`, `get_source` |
| `scrapers/base.py` | `RaceRef`, `ResultRow`, `ResultsScraper`, `RowExcluded`, time and age helpers |
| `scrapers/http.py` | `PoliteClient`: User-Agent, robots, rate limit, back-off, streaming |
| `scrapers/cache.py` | `RowCacheWriter`, `RowCache`: anonymised rows and manifest on disk |
| `scrapers/zenodo.py` | `ZenodoCsvSource`: stream once, verify md5, fill the cache |
| `scrapers/zenodo_ironman.py` | Column mapping for the IRONMAN file |
| `scrapers/zenodo_marathons.py` | Column mapping for the marathon file |
| `scrapers/__main__.py` | `fetch` and `inventory` commands |
| `scrapers/settings.py`, `scrapers/real_data.yaml` | Race selection and M7 settings |
| `scrapers/quality.py` | Quality report generator |
| `engine/optimiser/events/ingest.py` | Sum check, `IngestDetail`, `ingest_scraped`, `main` |

---

### Task 1: Shared row types and parsing helpers

**Files:**
- Modify: `pyproject.toml` (add `"httpx>=0.27"` to `dependencies`; run `uv sync`)
- Create: `engine/optimiser/events/scrapers/__init__.py` (empty for now), `engine/optimiser/events/scrapers/base.py`
- Test: `tests/events/test_scraper_base.py`

**Interfaces — Produces:**

```python
EXCLUSION_REASONS: tuple[str, ...] = (
    "professional", "relay_or_team", "other_subevent", "no_stratum", "under_18",
    "did_not_start", "unknown_status", "other_race_type", "malformed")

class RowExcluded(Exception):
    reason: str                      # one of EXCLUSION_REASONS; __init__(reason)

@dataclass(frozen=True)
class RaceRef:
    race_id: str                     # slug, matches ^[a-z0-9][a-z0-9_-]{0,63}$
    name: str
    event_type: str
    year: int
    url: str

@dataclass(frozen=True)
class ResultRow:                     # exactly the normalised columns, in order
    event_id: str
    year: int
    gender: str
    age_group: str
    swim_s: int | None
    t1_s: int | None
    bike_s: int | None
    t2_s: int | None
    run_s: int | None
    total_s: int | None
    status: str                      # finisher | dnf | dsq
    def cells(self) -> list[str]     # NORMALISED_COLUMNS order; None -> ""
    @classmethod
    def from_cells(cls, cells: Sequence[str]) -> "ResultRow"

class ResultsScraper(Protocol):
    source_id: str
    def list_races(self) -> list[RaceRef]: ...
    def fetch_results(self, race: RaceRef) -> Iterator[ResultRow]: ...

def slugify(text: str) -> str                     # lower-case, runs of non-alphanumerics -> "-", trimmed, max 64 chars; "" -> RowExcluded("malformed")
def parse_time_s(text: str) -> int | None
def age_group_for(age: int) -> str                # RowExcluded("under_18") below 18
def parse_division(code: str) -> tuple[str, str]  # (gender, age_group); raises RowExcluded
```

`ResultRow.__post_init__` raises `ValueError` if `gender` is not in `GENDERS`, `age_group` not in `AGE_GROUPS`, `status` not one of the three, or `event_id` is not a slug. Import `GENDERS`, `AGE_GROUPS` from `optimiser.events.types` and `NORMALISED_COLUMNS` from `optimiser.events.ingest`.

- [ ] **Step 1: Write the failing tests**

```python
def test_result_row_fields_are_exactly_the_normalised_columns():
    assert tuple(f.name for f in dataclasses.fields(ResultRow)) == NORMALISED_COLUMNS

def test_cells_round_trip():
    row = ResultRow("r1", 2019, "F", "30-34", 2100, None, 9000, 150, 6000, 17500, "finisher")
    assert row.cells() == ["r1", "2019", "F", "30-34", "2100", "", "9000", "150", "6000", "17500", "finisher"]
    assert ResultRow.from_cells(row.cells()) == row

@pytest.mark.parametrize("kw", [{"gender": "X"}, {"age_group": "12-17"}, {"status": "dns"}, {"event_id": "Jane Doe"}])
def test_result_row_rejects_values_outside_the_contract(kw): ...   # ValueError

@pytest.mark.parametrize("text,expected", [
    ("1:02:03", 3723), ("62:03", 3723), ("3723", 3723), ("3723.4", 3723), (" 1:02:03 ", 3723),
    ("", None), ("0", None), ("0:00:00", None), ("--", None), ("DNF", None), ("-5", None),
    ("1:75:00", None), ("1:02:99", None)])
def test_parse_time_s(text, expected): ...

@pytest.mark.parametrize("age,group", [(18, "18-24"), (24, "18-24"), (25, "25-29"), (69, "65-69"), (70, "70+"), (95, "70+")])
def test_age_group_for(age, group): ...
def test_age_group_for_under_18_is_excluded(): ...   # RowExcluded, reason "under_18"

@pytest.mark.parametrize("code,expected", [
    ("M45-49", ("M", "45-49")), ("F18-24", ("F", "18-24")), ("M70-74", ("M", "70+")),
    ("M75-79", ("M", "70+")), ("F80+", ("F", "70+")), (" m45-49 ", ("M", "45-49"))])
def test_parse_division(code, expected): ...

@pytest.mark.parametrize("code,reason", [
    ("MPRO", "professional"), ("FPRO", "professional"), ("PRO", "professional"),
    ("MRELAY", "relay_or_team"), ("TEAM", "relay_or_team"), ("M16-17", "under_18"),
    ("", "no_stratum"), ("PC", "no_stratum"), ("X30-34", "no_stratum"), ("M30-39", "no_stratum")])
def test_parse_division_exclusions(code, reason): ...

def test_slugify():
    assert slugify("IRONMAN 70.3 St. Croix") == "ironman-70-3-st-croix"
    assert len(slugify("x" * 200)) == 64
```

- [ ] **Step 2: Run to verify failure** — `uv run pytest tests/events/test_scraper_base.py -q`; expected: import error.
- [ ] **Step 3: Implement `base.py`.** `parse_division` accepts `[MF]` followed by `NN-NN` or `NN+`; a lower bound of 70 or more maps to `70+`; any other range must equal an entry of `AGE_GROUPS`.
- [ ] **Step 4: Run to verify pass**, then the whole suite: `uv run pytest -q`.
- [ ] **Step 5: Commit** — `feat: scraper row types and parsing helpers`.

---

### Task 2: Polite HTTP client

**Files:**
- Create: `engine/optimiser/events/scrapers/http.py`
- Test: `tests/events/test_polite_http.py`

**Interfaces — Produces:**

```python
class FetchError(Exception): ...
class SourceBlocked(FetchError): ...       # 401, 403, or an HTML page where a file was expected
class RobotsDisallowed(FetchError): ...
class MissingContact(FetchError): ...

ROBOTS_TOKEN = "StrideOpt"

class PoliteClient:
    def __init__(self, *, contact: str, min_interval_s: float = 2.0, max_retries: int = 5,
                 backoff_base_s: float = 2.0, backoff_cap_s: float = 300.0,
                 transport: httpx.BaseTransport | None = None,
                 clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep) -> None
    user_agent: str      # f"StrideOpt/0.1 (race-results research; contact: {contact})"
    def stream(self, url: str) -> ContextManager[Iterator[bytes]]   # yields body chunks
    def close(self) -> None
```

Behaviour:

- A blank or whitespace `contact` raises `MissingContact` in `__init__`.
- Before the first request to a host, fetch `https://<host>/robots.txt` with the same User-Agent and rate limit. 404 means everything is allowed. 401 or 403 raises `SourceBlocked`. Parse with `urllib.robotparser`; a URL that `can_fetch(ROBOTS_TOKEN, url)` rejects raises `RobotsDisallowed` and is never requested. The host's interval is `max(min_interval_s, crawl_delay or 0)`.
- Every request to a host, including `robots.txt` and retries, starts at least the host's interval after the previous one. Hosts do not delay each other.
- 429 and 5xx are retried up to `max_retries` times. Wait `Retry-After` seconds if the header is present (integer seconds or an HTTP date), otherwise `min(backoff_cap_s, backoff_base_s * 2**attempt)`. Then `FetchError`.
- 401 and 403 raise `SourceBlocked` with no retry. A 200 whose `Content-Type` starts with `text/html` raises `SourceBlocked`. Any other 4xx raises `FetchError`.
- Redirects are followed by hand, at most five, and each hop passes the robots check and rate limit of its own host.
- A transport error while reading the body raises `FetchError`.

- [ ] **Step 1: Write the failing tests.** Use a helper that builds an `httpx.MockTransport` from a dict of URL to response (or list of responses, consumed in order), records every requested URL, and a fake clock whose `sleep(d)` advances it.

```python
def test_user_agent_names_the_project_and_contact()        # header == "StrideOpt/0.1 (race-results research; contact: ops@example.org)" on robots and file requests
def test_blank_contact_is_refused()                         # MissingContact; no request made
def test_robots_is_read_once_per_host_before_the_first_request()   # requested == [robots, file1, file2]
def test_disallowed_path_is_refused_without_requesting_it() # robots "User-agent: *\nDisallow: /private"; RobotsDisallowed; "/private/x" not in requested
def test_missing_robots_allows_everything()                 # robots 404 -> file fetched
def test_forbidden_robots_blocks_the_source()               # robots 403 -> SourceBlocked; file never requested
def test_two_requests_to_a_host_are_at_least_two_seconds_apart()   # clock advance between file1 and file2 >= 2.0
def test_crawl_delay_raises_the_interval()                  # robots "Crawl-delay: 10" -> >= 10.0
def test_hosts_do_not_delay_each_other()                    # a.example then b.example: no sleep >= 2 between the two file requests
def test_retry_after_is_honoured()                          # 429 with Retry-After: 7, then 200 -> a single sleep of >= 7 between them; body returned
def test_backoff_doubles_without_retry_after()              # 503, 503, 200 -> waits of 2 then 4 (each also >= host interval)
def test_gives_up_after_max_retries()                       # six 503s with max_retries=5 -> FetchError; exactly 6 file requests
def test_forbidden_file_is_not_retried()                    # 403 -> SourceBlocked; exactly 1 file request
def test_html_where_a_file_was_expected_blocks_the_source() # 200 text/html -> SourceBlocked
def test_redirect_to_another_host_checks_that_hosts_robots()
def test_stream_yields_the_whole_body()                     # b"".join(chunks) == body for a 200 KB body
def test_transport_error_mid_body_is_a_fetch_error()
```

- [ ] **Step 2: Run to verify failure** — `uv run pytest tests/events/test_polite_http.py -q`.
- [ ] **Step 3: Implement `http.py`** with `httpx.Client(transport=transport, follow_redirects=False, timeout=60)` and `client.stream("GET", url)`.
- [ ] **Step 4: Run to verify pass**, then `uv run pytest -q`.
- [ ] **Step 5: Commit** — `feat: polite HTTP client with robots, rate limit and back-off`.

---

### Task 3: Anonymised row cache

**Files:**
- Create: `engine/optimiser/events/scrapers/cache.py`
- Test: `tests/events/test_row_cache.py`

**Interfaces — Consumes:** `RaceRef`, `ResultRow` (Task 1). **Produces:**

```python
class RowCacheWriter:
    def __init__(self, root: Path, source_id: str) -> None   # stages under root/<source_id>.partial/, deleting any stale one
    def add(self, race: RaceRef, row: ResultRow) -> None
    def commit(self, manifest: dict) -> dict                  # returns the manifest as written
    def abort(self) -> None

class RowCache:
    def __init__(self, root: Path, source_id: str) -> None
    def manifest(self) -> dict | None                         # None when there is no committed cache
    def is_complete(self, url: str, md5: str) -> bool
    def races(self) -> list[RaceRef]                          # sorted by (race_id, year)
    def rows(self, race_id: str, year: int) -> Iterator[ResultRow]
```

Layout after `commit`: `root/<source_id>/manifest.json` and `root/<source_id>/rows/<race_id>/<year>.csv`, each CSV starting with the `NORMALISED_COLUMNS` header and holding `row.cells()`, with `event_id` equal to the `race_id`. `commit` adds `"races": [{"race_id", "name", "event_type", "year", "url", "rows"}]` to the caller's manifest, writes it, then replaces any existing `root/<source_id>/` with the staged directory. A race's `name` is the first one seen for that `(race_id, year)`. `RowCache` ignores `.partial` directories. The writer keeps at most 2,000 buffered rows per file and holds no file open between flushes.

- [ ] **Step 1: Write the failing tests**

```python
def test_rows_round_trip_by_race_and_year()
def test_manifest_lists_races_with_row_counts()             # commit({"url": U, "md5": M}) -> races entry rows == number added
def test_is_complete_needs_matching_url_and_md5()
def test_abort_leaves_nothing_on_disk()                     # root has no entries after abort
def test_reader_sees_nothing_before_commit()                # manifest() is None while a writer has rows added
def test_commit_replaces_an_older_cache()                   # old race gone, new race present
def test_a_new_writer_removes_a_stale_partial_directory()   # create root/src.partial/junk first
def test_many_race_years_and_buffer_flushes()               # 300 race-years x 20 rows, plus one race-year of 5,000 rows; all read back in order
def test_cache_files_have_exactly_the_normalised_header()
```

- [ ] **Step 2: Run to verify failure.**
- [ ] **Step 3: Implement `cache.py`.**
- [ ] **Step 4: Run to verify pass**, then `uv run pytest -q`.
- [ ] **Step 5: Commit** — `feat: anonymised row cache with manifest`.

---

### Task 4: Streaming Zenodo source and the IRONMAN adapter

**Files:**
- Create: `engine/optimiser/events/scrapers/zenodo.py`, `engine/optimiser/events/scrapers/zenodo_ironman.py`
- Create: `tests/events/fixtures/zenodo_ironman_sample.csv`
- Test: `tests/events/test_zenodo_ironman.py`

**Interfaces — Consumes:** Tasks 1–3. **Produces:**

```python
# zenodo.py
class ChecksumMismatch(FetchError): ...

class ZenodoCsvSource:                      # satisfies ResultsScraper
    source_id: str                          # class attributes set by subclasses
    url: str
    md5: str
    attribution: str
    def __init__(self, cache_root: Path, client: PoliteClient | None = None, *,
                 url: str | None = None, md5: str | None = None) -> None
    def map_record(self, record: Mapping[str, str]) -> tuple[RaceRef, ResultRow]   # subclass; raises RowExcluded
    def materialise(self) -> dict           # the manifest
    def list_races(self) -> list[RaceRef]
    def fetch_results(self, race: RaceRef) -> Iterator[ResultRow]

# zenodo_ironman.py
def race_key(event_name: str) -> tuple[str, str]   # (race_id, display name)
class ZenodoIronman(ZenodoCsvSource):
    source_id = "zenodo_ironman"
    url = "https://zenodo.org/records/23421027/files/ironman_dataset_deidentified.csv?download=1"
    md5 = "e72f60e8412dc2dc85b81200ea338bd4"
    attribution = ("Seffrin et al., IRONMAN triathlon records 2002-2026, v4.0.0, Zenodo, "
                   "doi:10.5281/zenodo.23421027, CC BY 4.0")
```

`materialise`:

- If `RowCache.is_complete(url, md5)`, return the manifest and make no request.
- If there is no client, raise `FetchError` saying there is no cache for `<source_id>` and to run the fetch command.
- Otherwise stream the file once. Hash the raw bytes with md5. Decode as UTF-8 with `errors="replace"`, strip a leading byte-order mark, and feed lines (line endings kept) to `csv.DictReader`. For each record call `map_record`; add the row, or count the `RowExcluded` reason. A record with missing or extra fields, or any other exception from `map_record`, counts as `malformed` and its message is discarded.
- On md5 mismatch, `abort()` and raise `ChecksumMismatch` naming the expected and actual md5 and saying the published file has changed. On any exception, `abort()` and re-raise.
- Commit the manifest `{"source_id", "url", "md5", "fetched_on" (ISO date), "attribution", "counts": {"read", "kept", "excluded": {reason: n}}}`.
- Log one INFO line on logger `optimiser.events.scrapers` with the source id and the counts. Log nothing else.

`list_races` and `fetch_results` call `materialise` first, then read from the cache.

IRONMAN column mapping (header: `bib,country,country_iso2,age_group,event_name,event_id,swim_sec,t1_sec,bike_sec,t2_sec,run_sec,overall_sec,finish_status,rank_overall,rank_gender,rank_group,swim_rank,bike_rank,run_rank,awa_points,swim_distance_km,bike_distance_km,run_distance_km,total_distance_km,race_type,race_year,source`):

| Step | Rule |
|---|---|
| 1 | `race_type` other than `him` → `other_race_type` |
| 2 | `finish_status`: `FIN` → `finisher`, `DNF` → `dnf`, `DQ` → `dsq`, `DNS` → `did_not_start`, anything else → `unknown_status` |
| 3 | `race_key(event_name)`; a non-integer `race_year` → `malformed` |
| 4 | `parse_division(age_group)` |
| 5 | Finisher times through `parse_time_s` (so `0` and blank become `None`); `dnf` and `dsq` rows get all times `None` |
| 6 | `RaceRef(race_id, name, "ironman_70_3", year, url)`; the row's `event_id` is the `race_id` |

`race_key`: strip; remove a leading `YYYY ` or a trailing ` YYYY`; if a `": "` remains, the text after the last one is the sub-event and must equal `triathlon` ignoring case, otherwise `RowExcluded("other_subevent")`; the remainder is the display name and `slugify` of it is the id. `bib`, `country`, `country_iso2`, the source's `event_id`, every rank, `awa_points`, the distances and `source` are never read into the row.

The module docstring of `zenodo_ironman.py` records: licence CC BY 4.0; record `https://zenodo.org/records/23421027` (v4.0.0); checked 2026-12-03; `zenodo.org/robots.txt` allows `/records/*/files/`, `Crawl-delay: 10`; owner approval 2026-12-03; the file is de-identified but carries bib numbers, which this adapter drops; the two caveats in `docs/data/source-review.md` §A7.

**Fixture** `zenodo_ironman_sample.csv`: the 27-column header and these rows, written by hand. Use bibs `7770001`…`7770016` and country `Testland` / `TL`, so the personal-data test can search for them. Give every rank the value `8880001`.

| # | Purpose | Key cells |
|---|---|---|
| 1–3 | Finishers, official name form | `event_name="2019 IRONMAN 70.3 Testville: Triathlon"`, `age_group` `M30-34`, `M30-34`, `F25-29`; splits `2100,240,9600,180,6300`; `overall_sec=18420`; `FIN`; `him`; `2019` |
| 4 | Finisher, aggregator name form | `event_name="Ironman 70.3 Testville 2011"`, `M30-34`, `race_year=2011`, valid splits |
| 5 | Missing transitions | `t1_sec=0`, `t2_sec=0`, other splits valid, `FIN` |
| 6 | Blank swim | `swim_sec=""`, `FIN` |
| 7 | DNF | `finish_status=DNF`, `overall_sec=0` |
| 8 | Disqualified | `finish_status=DQ` |
| 9 | Did not start | `finish_status=DNS` |
| 10 | Professional | `age_group=MPRO`, `FIN` |
| 11 | Relay division | `age_group=MRELAY` |
| 12 | Other sub-event | `event_name="2019 IRONMAN 70.3 Testville: Relay"` |
| 13 | Full distance | `race_type=im` |
| 14 | Over 70 | `age_group=M75-79`, `FIN`, valid splits |
| 15 | Unknown status | `finish_status=???` |
| 16 | Short row | only 5 cells |

- [ ] **Step 1: Write the fixture and the failing tests.** A helper serves the fixture bytes for `robots.txt` (404) and the file URL through `MockTransport`, builds a `PoliteClient` with a fake clock, and computes the fixture's md5.

```python
def test_race_key_handles_both_name_forms():
    assert race_key("2019 IRONMAN 70.3 Testville: Triathlon") == ("ironman-70-3-testville", "IRONMAN 70.3 Testville")
    assert race_key("Ironman 70.3 Testville 2011") == ("ironman-70-3-testville", "Ironman 70.3 Testville")
def test_race_key_rejects_other_subevents()                # ": Relay" -> RowExcluded("other_subevent")

def test_finisher_row_maps_to_a_result_row():
    # row 1 -> ResultRow("ironman-70-3-testville", 2019, "M", "30-34", 2100, 240, 9600, 180, 6300, 18420, "finisher")
def test_zero_and_blank_splits_become_missing()            # row 5: t1_s is None and t2_s is None; row 6: swim_s is None
def test_non_finishers_keep_status_and_lose_times()        # rows 7, 8: status "dnf", "dsq"; all six times None
def test_over_seventy_goes_to_the_open_group()             # row 14: age_group == "70+"

def test_manifest_counts():
    # counts == {"read": 16, "kept": 9, "excluded": {"did_not_start": 1, "professional": 1, "relay_or_team": 1,
    #            "other_subevent": 1, "other_race_type": 1, "unknown_status": 1, "malformed": 1}}
def test_races_are_split_by_year()                         # list_races() -> ids all "ironman-70-3-testville", years [2011, 2019], event_type "ironman_70_3"
def test_fetch_results_reads_one_race_year()               # 2011 -> 1 row; 2019 -> 8 rows
def test_second_run_makes_no_request()                     # requested URLs unchanged after a second materialise()
def test_checksum_mismatch_leaves_no_cache()               # md5="0"*32 -> ChecksumMismatch mentioning both md5s; cache_root has no entries
def test_dropped_connection_leaves_no_cache()              # transport raises httpx.ReadError mid-body -> FetchError; cache_root has no entries; a retry with a good transport succeeds
def test_no_cache_and_no_client_is_a_clear_error()         # FetchError mentioning "zenodo_ironman"
def test_byte_order_mark_and_crlf_are_accepted()           # same fixture re-encoded with BOM and \r\n -> same 9 rows
def test_one_log_line_with_counts_only(caplog)             # exactly one record; contains "kept=9"; contains none of "7770001", "Testland", "8880001"
```

- [ ] **Step 2: Run to verify failure.**
- [ ] **Step 3: Implement `zenodo.py` and `zenodo_ironman.py`.**
- [ ] **Step 4: Run to verify pass**, then `uv run pytest -q`.
- [ ] **Step 5: Commit** — `feat: streaming Zenodo source and IRONMAN 70.3 adapter`.

---

### Task 5: Marathon adapter

**Files:**
- Create: `engine/optimiser/events/scrapers/zenodo_marathons.py`, `tests/events/fixtures/zenodo_marathons_sample.csv`
- Test: `tests/events/test_zenodo_marathons.py`

**Interfaces — Consumes:** `ZenodoCsvSource` (Task 4). **Produces:**

```python
class ZenodoMarathons(ZenodoCsvSource):
    source_id = "zenodo_marathons"
    url = "https://zenodo.org/records/6959864/files/all_marathons_final.csv?download=1"
    md5 = "fa8b968dd125a5fb298f0a3e434df82f"
    attribution = ("Albrecht, Ring-Jarvi and Hammerling, Marathon Data 2000-2019, Zenodo, "
                   "doi:10.5281/zenodo.6959864, CC BY 4.0")
```

Column mapping (header: `index,Name,Sex,Age,Gun Time,Place,Sex Place,Div Place,Sex1,Agegroup,Time,Country,data,Year,Marathon`):

| Field | Rule |
|---|---|
| Race | `Marathon` value, e.g. `Honolulu` or `Twin_Cities`. Display name: underscores to spaces, plus ` Marathon`. Id: `slugify` of the display name (`honolulu-marathon`). Blank → `malformed`. |
| Gender | `Sex` stripped and upper-cased; not `M` or `F` → `no_stratum` |
| Age group | `Age` as an integer through `age_group_for`; not an integer → `no_stratum` |
| Total | `Time` is minutes as a decimal: `round(float(Time) * 60)` when it is a finite number above 0; otherwise `parse_time_s(Gun Time)`; neither → `malformed` |
| Year | `Year` as an integer, else `malformed` |
| Other | `status="finisher"`; all five split fields `None`; `event_type="marathon"` |

`Name`, `Country`, `data`, `index`, the three place columns, `Sex1` and `Agegroup` are never read into the row. The module docstring records: licence CC BY 4.0; record `https://zenodo.org/record/6959864`; checked 2026-12-03; same robots result; owner approval 2026-12-03; **the file contains runners' names, so it is only ever streamed**.

**Fixture**: the 15-column header and these rows. Names `Test Athlete 1`…`Test Athlete 10`; `Country` values `Fakeburg,`; `data` values `FB, USA`.

| # | Purpose | Key cells |
|---|---|---|
| 1–4 | Finishers | `Marathon=Test_City`, `Year=2018`, `Sex` M,M,F,F, `Age` 31, 34, 28, 72, `Time` 185.5, 240.0, 215.25, 330.0 |
| 5 | Second year | `Year=2019`, `Age=45`, `Time=200.0` |
| 6 | Second race | `Marathon=Otherton`, `Year=2018`, `Age=52`, `Time=260.0` |
| 7 | `Time` blank, gun time used | `Time=""`, `Gun Time=3:30:15` |
| 8 | Under 18 | `Age=16` |
| 9 | Unknown sex | `Sex=U` |
| 10 | No usable time | `Time=""`, `Gun Time=""` |

- [ ] **Step 1: Write the fixture and the failing tests**

```python
def test_finisher_row_maps_to_a_result_row():
    # row 1 -> ResultRow("test-city-marathon", 2018, "M", "30-34", None, None, None, None, None, 11130, "finisher")
def test_age_seventy_two_goes_to_the_open_group()          # row 4 -> "70+"
def test_gun_time_is_used_when_time_is_blank()             # row 7 -> total_s == 12615
def test_manifest_counts()                                  # read 10, kept 7, excluded {"under_18": 1, "no_stratum": 1, "malformed": 1}
def test_races_and_years()                                  # [("otherton-marathon", 2018), ("test-city-marathon", 2018), ("test-city-marathon", 2019)]; name "Test City Marathon"
```

- [ ] **Step 2: Run to verify failure.**
- [ ] **Step 3: Implement `zenodo_marathons.py`.**
- [ ] **Step 4: Run to verify pass**, then `uv run pytest -q`.
- [ ] **Step 5: Commit** — `feat: marathon adapter for the Zenodo 2000-2019 file`.

---

### Task 6: Fetch command and the personal-data test

**Files:**
- Modify: `engine/optimiser/events/scrapers/__init__.py`
- Create: `engine/optimiser/events/scrapers/__main__.py`
- Test: `tests/events/test_scrapers_cli.py`, `tests/events/test_personal_data.py`

**Interfaces — Produces:**

```python
# scrapers/__init__.py
SOURCES: Mapping[str, type[ZenodoCsvSource]]     # {"zenodo_ironman": ZenodoIronman, "zenodo_marathons": ZenodoMarathons}
def get_source(source_id: str, cache_root: Path, client: PoliteClient | None = None) -> ZenodoCsvSource   # ValueError for an unknown id

# scrapers/__main__.py
def main(argv: Sequence[str] | None = None, *, transport: httpx.BaseTransport | None = None,
         sleep: Callable[[float], None] = time.sleep) -> int
```

Commands:

- `python -m optimiser.events.scrapers fetch --source ID [--scraped-dir data/scraped] [--contact ADDR] [--min-interval 2.0]`. The contact comes from `--contact`, else the environment variable `STRIDEOPT_CONTACT`. Prints the manifest's `counts` as one JSON line. Exit 0.
- `python -m optimiser.events.scrapers inventory --source ID [--scraped-dir data/scraped]`. Makes no request. Prints one tab-separated line per race id: `race_id`, display name, event type, first year, last year, number of years, total rows. Sorted by race id.
- Any `FetchError`, `ValueError` or `OSError` prints one line to stderr and exits 2. Messages never contain row contents.

- [ ] **Step 1: Write the failing tests**

```python
# test_scrapers_cli.py
def test_fetch_prints_counts_and_fills_the_cache()          # exit 0; json.loads(out)["kept"] == 9
def test_fetch_without_a_contact_exits_2(monkeypatch)       # env var unset, no flag; exit 2; one stderr line; no request
def test_fetch_reads_the_contact_from_the_environment(monkeypatch)
def test_unknown_source_exits_2()
def test_inventory_lists_races_without_any_request()        # after a fetch: "ironman-70-3-testville\t...\tironman_70_3\t2011\t2019\t2\t9"
def test_inventory_before_fetch_exits_2()
def test_blocked_source_exits_2_with_one_line()             # file URL returns 403

# test_personal_data.py
IDENTIFIERS = ["Test Athlete", "Athlete 1", "Fakeburg", "FB, USA", "Testland", "7770001", "7770016", "8880001"]

@pytest.mark.parametrize("source_id", ["zenodo_ironman", "zenodo_marathons"])
def test_no_identifier_reaches_rows_cache_logs_or_output(source_id, tmp_path, caplog, capsys):
    # run fetch then inventory through main() with caplog at DEBUG for the root logger;
    # collect: repr() of every row from fetch_results for every race, the bytes of every file under tmp_path,
    # caplog.text, captured stdout and stderr;
    # assert no IDENTIFIERS entry appears in any of them
def test_the_fixtures_do_contain_the_identifiers()          # guards the test above: each fixture file contains at least one identifier
```

Race names (`Testville`, `Test City`, `Otherton`) are not identifiers and do appear in the outputs, so no identifier may be a substring of one.

- [ ] **Step 2: Run to verify failure.**
- [ ] **Step 3: Implement the registry and `__main__.py`.**
- [ ] **Step 4: Run to verify pass**, then `uv run pytest -q`.
- [ ] **Step 5: Commit** — `feat: fetch and inventory commands; personal-data test`.

---

### Task 7: Sum-of-segments check and per-race counts in ingest

**Files:**
- Modify: `engine/optimiser/events/ingest.py`
- Test: `tests/events/test_ingest_checks.py`

**Interfaces — Produces:**

```python
INGEST_REASONS: tuple[str, ...] = (
    "read", "kept", "non_finisher", "invalid", "missing_segment", "out_of_bounds", "sum_mismatch")

class IngestDetail:
    per_race: dict[str, Counter[str]]                          # event_id -> reason -> count
    per_stratum: dict[tuple[str, str, str], Counter[str]]      # (event_id, gender, age_group) -> reason -> count

@dataclass(frozen=True)
class IngestReport:
    ...existing six fields, unchanged and in the same order...
    rows_sum_mismatch: int = 0

def ingest_results(session, csv_paths, *, source, bounds,
                   sum_tolerance_s: float | None = None,
                   detail: IngestDetail | None = None) -> IngestReport
```

Rules:

- With `sum_tolerance_s=None` and `detail=None`, behaviour is identical to today.
- The sum check applies to finisher rows of event types with more than one segment, after the bounds check: if `abs(sum of the non-total segments − total) > sum_tolerance_s`, drop the row and count it in `rows_sum_mismatch`.
- `detail`, when given, receives per-race counts for every row read. A finisher row with a blank or non-numeric segment counts as `missing_segment` (and still as `rows_invalid` in the report). Rows whose gender or age group is unreadable count under `per_race` only.
- When `detail` is given, log one INFO line per race on logger `optimiser.events.ingest`, in event-id order: the event id and its counts.
- **Memory.** The marathon file has over four million rows, and today's `ingest_results` keeps every raw row in a list. Change it to validate headers and event ids in a first pass that stores no rows, then read the files again to process them. Results, counts, error messages and the "a refused call leaves the database untouched" guarantee must be identical; the existing `tests/unit/test_ingest.py` is the proof and must pass unmodified.

- [ ] **Step 1: Write the failing tests.** Reuse the row-building style of `tests/unit/test_ingest.py` (copy the small `tri`, `marathon`, `write` helpers into this file; do not import from `tests/unit`).

```python
def test_without_a_tolerance_a_mismatched_row_is_kept()     # total off by 500 s -> n == 4, rows_sum_mismatch == 0
def test_mismatch_beyond_the_tolerance_is_dropped_and_counted()   # tol 5: total off by 6 -> dropped, rows_sum_mismatch == 1
def test_mismatch_equal_to_the_tolerance_is_kept()          # tol 5: off by exactly 5 -> kept
def test_single_sport_types_are_not_sum_checked()           # marathon rows with tol 5 -> all kept
def test_bounds_are_checked_before_the_sum()                # a row both out of bounds and mismatched counts once, as out_of_bounds
def test_detail_counts_per_race():
    # one triathlon race: 3 good finishers, 1 dnf, 1 blank swim, 1 impossible bike, 1 sum mismatch, 1 unknown gender
    # detail.per_race["t1"] == {"read": 8, "kept": 3, "non_finisher": 1, "missing_segment": 1,
    #                           "out_of_bounds": 1, "sum_mismatch": 1, "invalid": 1}
def test_detail_counts_per_stratum()                        # per_stratum[("t1", "M", "30-34")]["kept"] == 3
def test_one_log_line_per_race_with_counts(caplog)          # two races -> two records, each naming its event id and "kept="
def test_report_fields_are_backward_compatible():
    assert [f.name for f in dataclasses.fields(IngestReport)][:6] == [
        "rows_read", "rows_non_finisher", "rows_invalid", "rows_out_of_bounds",
        "strata_skipped_small", "distributions_written"]
def test_quantiles_are_non_decreasing_for_every_written_row()
def test_a_large_file_is_ingested_within_a_memory_budget(tmp_path):
    # 200,000 marathon finisher rows in one file; run under tracemalloc;
    # peak traced memory during ingest_results < 50 MB (holding the raw rows needs about 100 MB)
```

- [ ] **Step 2: Run to verify failure.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run to verify pass**, then `uv run pytest -q` (the 272 existing tests must still pass unchanged).
- [ ] **Step 5: Commit** — `feat: optional sum-of-segments check and per-race ingest counts`.

---

### Task 8: Race selection, `ingest_scraped` and the ingest command

**Files:**
- Create: `engine/optimiser/events/scrapers/settings.py`, `engine/optimiser/events/scrapers/real_data.yaml`
- Modify: `engine/optimiser/events/ingest.py`
- Test: `tests/events/test_real_data_settings.py`, `tests/events/test_ingest_scraped.py`

**Interfaces — Consumes:** `RowCache` (Task 3), `IngestDetail` (Task 7), `SOURCES` (Task 6). **Produces:**

```python
# settings.py
@dataclass(frozen=True)
class RaceSelection:
    id: str
    name: str
    event_type: str
    location: str
    source: str
    race_keys: tuple[str, ...]
    course_notes: str = ""

@dataclass(frozen=True)
class RealDataSettings:
    fetch_min_interval_s: float
    sum_tolerance_s: float
    races: tuple[RaceSelection, ...]

def load_real_data_settings(path: Path | None = None) -> RealDataSettings   # default: the packaged real_data.yaml

# ingest.py
def ingest_scraped(session: Session, *, scraped_dir: Path, sources: Sequence[str],
                   event_types: Sequence[str], settings: RealDataSettings,
                   bounds: Mapping[str, Mapping[str, Sequence[float]]],
                   detail: IngestDetail | None = None) -> dict[str, IngestReport]   # keyed by event type
def main(argv: Sequence[str] | None = None) -> int
```

`real_data.yaml` uses the main config's entry format (`value`, `status`, `source`) and is read with `optimiser.config.loader.load_config(path)`:

```yaml
fetch_min_interval_s:
  value: 2.0
  status: decision
  source: "M7 brief §5.3: at least 2 s between requests per host; a host's Crawl-delay raises it"
ingest_sum_tolerance_s:
  value: 5
  status: assumption
  source: "a finisher's five segments must add up to the total within this many seconds; allows per-segment rounding; not tuned"
races:
  value: []
  status: decision
  source: "races that become events; filled in from the first real download (plan Task 10)"
```

`load_real_data_settings` raises `ConfigError` for: a duplicate `id`; an `id` that is not a slug; an unknown `event_type` or `source`; empty `race_keys`; a `(source, race_key)` pair listed under two races.

`ingest_scraped`:

1. Select the races whose `source` is in `sources` and `event_type` in `event_types`. None selected → `ValueError`.
2. For each selected source, open `RowCache`. No manifest → `ValueError` naming the source and the fetch command. A `race_key` with no race in the manifest → `ValueError` naming the key.
3. For each event type about to be rebuilt, if the database holds an event of that type whose id is not among the selected races → `ValueError` naming those event ids and saying to use a separate `--db`.
4. Steps 1–3 finish before anything is written.
5. Upsert each selected race as an `Event`. Write one normalised CSV per event type to a temporary directory, with `event_id` rewritten to the selection's `id`. Call `ingest_results` once per event type with `source` set to the contributing manifests' `attribution` strings, sorted and joined with `"; "`, with `sum_tolerance_s=settings.sum_tolerance_s` and the given `detail`.

Import from `optimiser.events.scrapers` inside the functions, not at module top, because that package imports `NORMALISED_COLUMNS` from this module.

`main`: `python -m optimiser.events.ingest --sources ID [ID ...] --event-types TYPE [TYPE ...] --db PATH [--scraped-dir data/scraped] [--settings PATH]`. Opens the database with `open_db(path)`, loads bounds from `load_config().value("ingest_segment_bounds_s")`, runs `ingest_scraped`, commits, and prints one JSON object mapping event type to its report as a dict. `ValueError`, `ConfigError`, `OSError` and SQLAlchemy `DatabaseError` print one line to stderr and exit 2, with the session rolled back. End the module with `if __name__ == "__main__": raise SystemExit(main())`.

- [ ] **Step 1: Write the failing tests.** Build caches directly with `RowCacheWriter` and synthetic `ResultRow`s; write settings to a temporary YAML file.

```python
# test_real_data_settings.py
def test_packaged_settings_load()                           # fetch_min_interval_s == 2.0, sum_tolerance_s == 5
def test_races_parse_into_selections()
@pytest.mark.parametrize(...)                               # duplicate id, bad slug, unknown event type, unknown source, empty race_keys, key listed twice
def test_invalid_settings_are_refused_naming_the_problem(...)

# test_ingest_scraped.py
def test_selected_races_become_events_with_distributions():
    # two 70.3 races (ids "tri-a", "tri-b"), 5 finishers each in M/30-34, years 2018 and 2019 for tri-a
    # -> list_events ids == ["tri-a", "tri-b"]; get_event_distributions("tri-a", M3034, min_n=1, min_n_pooled=2):
    #    n == 5, pooled False, years == "2018,2019", set(segments) == the six 70.3 segments
def test_source_field_carries_the_attribution()             # d.source == the manifest's attribution string
def test_pooled_curve_combines_the_ingested_races()         # min_n=1000 -> pooled True, n == 10
def test_two_race_keys_merge_into_one_event()               # race_keys ("old-name", "new-name") -> n is the sum
def test_dnf_rows_are_excluded_and_counted()                # EventDistribution.n_non_finishers == 2
def test_out_of_bounds_and_mismatched_rows_are_dropped()    # report["ironman_70_3"].rows_out_of_bounds == 1 and rows_sum_mismatch == 1
def test_unselected_event_type_is_left_alone()              # marathon curves present before; ingest only ironman_70_3; marathon curves unchanged
def test_missing_cache_is_refused_before_any_write()        # ValueError mentioning the source id; no Event rows
def test_unknown_race_key_is_refused_naming_it()            # ValueError containing the key; no Event rows
def test_other_events_of_the_type_block_the_ingest()        # build the synthetic fixture DB first; ValueError naming "synthetic-703"; its curves still load afterwards
def test_main_prints_reports_and_exits_0(capsys)
def test_main_errors_exit_2_with_one_line(capsys)
def test_database_holds_no_identifier(tmp_path):
    # fetch both adapter fixtures through MockTransport, ingest them with a settings file selecting
    # "ironman-70-3-testville" and "test-city-marathon", then assert none of the Task 6 IDENTIFIERS
    # appears in the SQLite file's bytes
```

- [ ] **Step 2: Run to verify failure.**
- [ ] **Step 3: Implement `settings.py`, `real_data.yaml`, `ingest_scraped` and `main`.**
- [ ] **Step 4: Run to verify pass**, then `uv run pytest -q`.
- [ ] **Step 5: Commit** — `feat: race selection settings and ingestion from the row cache`.

---

### Task 9: Quality report

**Files:**
- Create: `engine/optimiser/events/scrapers/quality.py`
- Modify: `engine/optimiser/events/ingest.py` (`main` gains `--report PATH`)
- Test: `tests/events/test_quality_report.py`

**Interfaces — Consumes:** `IngestDetail`, `EventDistribution`, manifests. **Produces:**

```python
def format_hms(seconds: float) -> str        # 18420 -> "5:07:00"; 185 -> "0:03:05"
def render_quality_report(session: Session, *, event_types: Sequence[str], detail: IngestDetail,
                          manifests: Mapping[str, dict], min_n: int, generated_on: date) -> str
```

`main --report PATH` writes the rendered text to `PATH` after a successful ingest, with `min_n` from `load_config().value("events_min_n")` and today's date.

The report is Markdown, deterministic for fixed inputs, and has, in order:

1. Title `# Data quality report`, the generation date, and the sentence `Generated by python -m optimiser.events.ingest. Counts and quantiles only; no individual results.`
2. `## Sources`: one row per manifest — source id, attribution, fetch date, rows read, rows kept, and exclusions by reason.
3. For each event type, `## <event_type>`, then a `### Pooled` table, then `### <event name> (<event id>)` per race in id order. Each race starts with one line of its `detail.per_race` counts.
4. Every table has one row per stratum in `GENDERS` × `AGE_GROUPS` order with: gender, age group, n, non-finishers, `missing_segment`, `out_of_bounds`, `sum_mismatch` (the last three blank for the pooled table), a `Curve` column, and for each segment of the event type the p10 / p50 / p90 as `h:mm:ss` (`quantiles[9]`, `[49]`, `[89]`).
5. `Curve` is `race` when n ≥ `min_n`, `pooled fallback` when a curve exists with n < `min_n`, and `none` when no curve was stored (segment cells blank). In the pooled table it is `pooled` or `none`.

- [ ] **Step 1: Write the failing tests**

```python
def test_format_hms()
def test_report_has_a_section_per_event_type_and_race()
def test_stratum_row_shows_n_and_three_quantiles_per_segment()   # known linear data -> exact "h:mm:ss" strings
def test_strata_below_min_n_are_flagged_pooled_fallback()        # n=5, min_n=200
def test_strata_without_a_curve_say_none()
def test_sources_section_lists_exclusions_by_reason()
def test_report_is_deterministic()                               # two renders are equal
def test_report_has_no_identifier()                              # built from the adapter fixtures; none of the Task 6 IDENTIFIERS
def test_main_writes_the_report(tmp_path)
```

- [ ] **Step 2: Run to verify failure.**
- [ ] **Step 3: Implement `quality.py` and the `--report` flag.**
- [ ] **Step 4: Run to verify pass**, then `uv run pytest -q`.
- [ ] **Step 5: Commit** — `feat: counts-only data quality report`.

---

### Task 10: Real download, race selection and the first real ingest

Run by the session lead, not a subagent: it uses the network and the owner's contact address.

**Files:**
- Modify: `engine/optimiser/events/scrapers/real_data.yaml` (`races`), `.gitignore` (add `data/*.sqlite`)
- Create: `docs/data/quality-report.md` (generated)

- [ ] **Step 1: Fetch both sources.** With `STRIDEOPT_CONTACT` set in the shell only:
  `uv run python -m optimiser.events.scrapers fetch --source zenodo_ironman`, then `--source zenodo_marathons`. Expected: exit 0 and a counts line each. If either stops with a block, a checksum mismatch or a robots refusal, stop and report to the owner.
- [ ] **Step 2: Check the exclusions.** Read each manifest's `counts`. `malformed` and `unknown_status` above about 1 % of rows read means a mapping rule is wrong: fix it under TDD in the owning adapter task's files, then re-fetch.
- [ ] **Step 3: Choose the races.** `uv run python -m optimiser.events.scrapers inventory --source zenodo_ironman` and pick every Australian 70.3 race (venues such as Geelong, Cairns, Sunshine Coast, Western Sydney, Port Macquarie, Busselton / Western Australia, Melbourne, Tasmania, Mandurah, Ballarat, Canberra, Shepparton, Yeppoon), merging keys that are the same race under different names. Add all ten marathons. Write them into `races` with ids like `im703-geelong` and `chicago-marathon`.
- [ ] **Step 4: Ingest.** `uv run python -m optimiser.events.ingest --sources zenodo_ironman zenodo_marathons --event-types ironman_70_3 marathon --db data/events.sqlite --report docs/data/quality-report.md`. Expected: exit 0; at least one 70.3 race and the pooled `ironman_70_3` rows written.
- [ ] **Step 5: Sanity-check the report.** Median 70.3 totals between about 5 h and 7 h; median marathon totals between about 3 h 45 min and 5 h; no stratum with p10 > p50 or p50 > p90.
- [ ] **Step 6: Confirm nothing under `data/` is tracked** — `git status --short` shows only the YAML, `.gitignore` and the report.
- [ ] **Step 7: Run the whole suite** — `uv run pytest -q`.
- [ ] **Step 8: Commit** — `feat: real race selection and first quality report`.
