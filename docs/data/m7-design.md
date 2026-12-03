# M7 design — real race data from open datasets

Status: approved by the owner on 3 December 2026, including the Zenodo IRONMAN dataset as a source.

## Intent

Replace the synthetic race distributions with real ones for IRONMAN 70.3 and the marathon, so a goal time means something. The project is a portfolio piece: the data has to be real, defensible and obtained cleanly. It does not have to be exhaustive.

## What changed since the brief

The brief assumed scraping results websites. The source review (`source-review.md`) found that no results website permits it, and that two openly licensed research datasets hold what is needed. So M7 reads **two published files** and scrapes no website. The brief's structure (adapters, polite fetching, anonymised cache, ingestion, quality report) still applies.

## Goals

- Real quantile distributions for Australian IRONMAN 70.3 races and the pooled `ironman_70_3` type.
- Real distributions for ten US marathons and the pooled `marathon` type.
- No name, bib number or other identifier on disk, in logs, in the DB or in fixtures.
- The test suite needs no network and no downloaded data. The synthetic fixture stays.

## Not doing

- Any request to a race-results website (IRONMAN, Sportstats, CoachCox, Mika Timing and the rest).
- London Marathon (`.xlsx` needs a dependency the brief does not allow, and ten marathons are enough), the Kaggle datasets, half marathons, 10 km.
- Changes to the DB schema, `model/`, `search/`, `api/`, `web/`, `benchmarks/`.

## Approaches

| Approach | Trade-off | Verdict |
|---|---|---|
| **Stream each file once and keep only anonymised rows** | One pass over a large download; names never reach the disk | **Chosen** |
| Download the file, then parse it locally | Simpler and resumable, but the marathon file contains names, so saving it breaks the brief's personal-data rule | Rejected |
| Owner downloads by hand; adapters read a local path | No network code at all, but the same names-on-disk problem, and the polite-fetch requirement goes untested | Rejected |

## Sources

| `source_id` | File | Licence | Used for |
|---|---|---|---|
| `zenodo_ironman` | Zenodo record 23421027, v4.0.0, `ironman_dataset_deidentified.csv`, 626 MB, md5 pinned | CC BY 4.0 | `ironman_70_3` |
| `zenodo_marathons` | Zenodo record 6959864, `all_marathons_final.csv`, 354 MB, md5 pinned | CC BY 4.0 | `marathon` |

Each adapter's module docstring records the licence, the record URL, the date checked, the `robots.txt` result and the owner's approval date. The `source` field on every distribution carries the attribution CC BY requires (authors, DOI, version).

## How it works

```
Zenodo file ──stream──> adapter ──ResultRow──> data/scraped/<source_id>/…  ──> ingest ──> events DB ──> quality report
                          │                      (anonymised rows + manifest)
                          └ drops identifying columns line by line
```

**Polite fetching (`scrapers/http.py`).** One client used by both adapters:

- User-Agent names the project and a contact address. The address comes from an environment variable or a command-line flag, never from a committed file. Without it, the client refuses to fetch.
- Checks `robots.txt` before a host's first request and refuses disallowed paths.
- Waits at least 2 s between requests to a host, or the host's `Crawl-delay` if that is longer (Zenodo asks for 10 s).
- Retries 429 and 5xx with exponential back-off, honouring `Retry-After`. A 401, 403 or challenge page stops the source with a clear error; nothing is retried under another identity.

**Adapters (`scrapers/zenodo_ironman.py`, `scrapers/zenodo_marathons.py`).** Both implement the brief's `ResultsScraper` protocol. `ResultRow` has exactly the eleven normalised fields. On first use an adapter streams its file once, verifies the checksum, and writes every usable row to the cache, split by race and year; `fetch_results(race)` then reads from the cache. A failed checksum or an interrupted stream leaves no cache behind.

Rows are mapped as follows:

| Case | Handling |
|---|---|
| Gender and age group | 70.3: parsed from the division code (`M45-49`). Marathon: from `Sex` and integer `Age`. Ages 70 and over go to `70+`. |
| Professionals, relays, teams, under-18s, unreadable divisions | Excluded and counted |
| Did not start | Excluded and counted; not a non-finisher |
| DNF, disqualified | Kept as `dnf` / `dsq` with blank times |
| Split recorded as `0` or blank | Treated as missing |
| Full-distance IRONMAN rows | Skipped |

**Cache (`data/scraped/`, gitignored).** Normalised rows only, plus a manifest per source: URL, checksum, date, and counts read, kept and excluded by reason. A rerun with a matching manifest makes no request. The cache holds every 70.3 race in the file, so widening the selection later needs no second download.

**Race selection (`scrapers/real_data.yaml`, committed).** Lists which cached races become events in the DB: id, name, location, event type and the source's race keys. The initial list is the Australian 70.3 races and all ten marathons. It is written after the first download, from a counts-only inventory of the cache. The same file holds the rate limit and the sum-of-segments tolerance, each with `status` and `source` like the main config.

**Ingestion (`ingest.py`, additive only).**

- `ingest_results` gains an optional sum-of-segments tolerance. With it unset, behaviour is unchanged, so every existing test and the fixture are untouched.
- `IngestReport` gains a mismatch count and per-race counts by reason. Counts are logged per race.
- A new entry point reads the selected races from the cache, creates their events, writes the normalised CSV and calls `ingest_results` once per event type.
- `python -m optimiser.events.ingest --sources zenodo_ironman zenodo_marathons --event-types ironman_70_3 marathon --db PATH`.

**Real versus fixture.** They are separate database files. `events build-fixture` is unchanged; the real DB is built by the command above into a gitignored path. Whichever path a command is given is the data it uses. A real ingest into the fixture database now replaces that distance's synthetic race, so `cli/examples/profile_703*.json` (which name `synthetic-703`) then fail with "unknown event" on that database: use `--db` with a fixture database for the examples, or the generic id `ironman_70_3`.

**Quality report (`docs/data/quality-report.md`, generated, committed).** Counts only. Per race and stratum: n, exclusions by reason, and p10/p50/p90 per segment, with strata under `min_n` flagged as falling back to the pooled curve.

## Calls I made (correct any of these)

1. Specific 70.3 events are the Australian races; the pooled curve comes from those same races. Adding races worldwide is a config edit.
2. All years in the files are pooled per race.
3. London is left out.
4. M7 settings live in `scrapers/real_data.yaml`, not `config/physio_v1.yaml`, because other milestones are editing that file in parallel.
5. Only one dependency is added: `httpx`. No HTML parser is needed.
6. Raw files are never cached, following the brief over spec §5.1's "cache raw pages locally". Spec §5.1 and `docs/decisions.md` should be amended at merge; I will not edit them on this branch.
7. Tests go in `tests/events/` and the plan in `docs/plans/m7-data-plan.md`, as the brief says.

## Tests

All offline, against synthetic CSV fixtures with made-up names such as "Test Athlete 1":

- Each adapter: missing splits, zero splits, DNF, DSQ, did-not-start, professionals, relay or team rows, odd time formats, under-18s, checksum mismatch, interrupted stream.
- Personal data: no fixture name or bib appears in the rows, the cache files, the manifest or the captured logs.
- HTTP: rate limit, `Crawl-delay`, back-off, `Retry-After`, `robots.txt` refusal, stop on 403, refusal without a contact address — all with a mocked transport and a fake clock.
- Ingestion: bounds, the sum check, DNF exclusion, pooled curves, monotone quantiles.
- The whole existing suite still passes.

## Left to the builder

Exact column-to-field mapping for the marathon time columns, the manifest layout, and the event-name-to-race-key rule, all of which depend on what the first download shows.

## Amendments after the final review (3 Dec 2026)

These were decided by the session lead during the final review and are the owner's to overturn.

- **Race names and years are checked before they reach the cache.** A marathon name must be one of the file's ten values; a 70.3 name must look like a race name; a year must be four digits; a record with a line break inside a cell is refused. A broken source file can no longer put a person's name into a cache path or the manifest.
- **Marathon rows with no age use the file's age band**, only when the whole band sits inside one of our age groups. Wider bands (`18-34`) are left out rather than guessed.
- **The report leaves quantile cells blank for a stratum with fewer than 30 finishers** (`report_min_n_quantiles` in `real_data.yaml`), and prints each race's year coverage.
- **The 2 s gap between requests is enforced**, not only a default.
- **A cache records the parser version that built it**; a cache from an older parser is fetched again rather than reused.

