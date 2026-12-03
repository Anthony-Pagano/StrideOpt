"""Ingest normalised race-result CSVs into quantile distributions (spec §5.1).

Privacy guard: only the NORMALISED_COLUMNS are accepted; nothing from a row is
echoed in errors beyond the event id and the line number.
"""

from __future__ import annotations

import csv
import logging
import math
import re
import tempfile
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Iterator, Mapping, Sequence

import numpy as np
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from optimiser.events.db import (
    SYNTHETIC_SOURCE, Event, EventDistribution, check_generic_ids,
    delete_event_type_distributions, is_generic, list_events, sync_generic_events, upsert_event,
    write_distribution,
)
from optimiser.events.quantiles import LEVELS
from optimiser.events.types import AGE_GROUPS, EVENT_TYPES, GENDERS, Stratum, event_type

if TYPE_CHECKING:
    from optimiser.events.scrapers.settings import RealDataSettings

NORMALISED_COLUMNS: tuple[str, ...] = (
    "event_id", "year", "gender", "age_group", "swim_s", "t1_s",
    "bike_s", "t2_s", "run_s", "total_s", "status",
)
_SLUG = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_STATUSES = ("finisher", "dnf", "dsq")
_LOG = logging.getLogger(__name__)

INGEST_REASONS: tuple[str, ...] = (
    "read", "kept", "non_finisher", "invalid", "missing_segment", "out_of_bounds", "sum_mismatch")


@dataclass(frozen=True)
class IngestReport:
    rows_read: int
    rows_non_finisher: int
    rows_invalid: int
    rows_out_of_bounds: int
    strata_skipped_small: int
    distributions_written: int
    rows_sum_mismatch: int = 0
    synthetic_races_removed: tuple[str, ...] = ()  # synthetic fixture races this ingest replaced
    generic_races_removed: tuple[str, ...] = ()    # generic races left with no pooled curve


class IngestDetail:
    """Optional per-race and per-stratum counts; every row read has one outcome reason."""

    def __init__(self) -> None:
        self.per_race: dict[str, Counter[str]] = {}
        self.per_stratum: dict[tuple[str, str, str], Counter[str]] = {}


class _Group:
    def __init__(self) -> None:
        self.times: dict[str, list[float]] = defaultdict(list)
        self.years: set[int] = set()
        self.n = 0
        self.non_finishers = 0


def _check_header(path: Path, header: Sequence[str]) -> None:
    if tuple(header) == NORMALISED_COLUMNS:
        return
    if not header or header[0] != "event_id":
        raise ValueError(f"{path.name}: first line is not the normalised header")
    unexpected = [c for c in header if c not in NORMALISED_COLUMNS]
    missing = [c for c in NORMALISED_COLUMNS if c not in header]
    detail = f"unexpected columns {unexpected}, missing columns {missing}"
    if not unexpected and not missing:
        detail = "columns are in the wrong order or duplicated"
    raise ValueError(f"{path.name}: header must be exactly {list(NORMALISED_COLUMNS)}; {detail}")


def _number(text: str) -> float | None:
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def _data_rows(path: Path) -> Iterator[tuple[int, list[str]]]:
    """Yield (line number, row) for the non-empty data rows of one normalised file."""
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.reader(fh)
        header = next(reader, [])
        _check_header(Path(path), header)
        for row in reader:
            if row:
                yield reader.line_num, row


def ingest_results(
    session: Session, csv_paths: Sequence[Path], *, source: str,
    bounds: Mapping[str, Mapping[str, Sequence[float]]],
    sum_tolerance_s: float | None = None,
    detail: IngestDetail | None = None,
) -> IngestReport:
    csv_paths = list(csv_paths)  # read twice: a one-shot iterator would be empty the second time
    event_types = {e.id: e.event_type for e in session.scalars(select(Event))}
    col = {name: i for i, name in enumerate(NORMALISED_COLUMNS)}

    # Pass 1: validate headers and event ids; stores no rows and touches no database state.
    present_ids: set[str] = set()
    for path in csv_paths:
        for line_num, row in _data_rows(Path(path)):
            event_id = row[0]
            if event_id not in event_types:
                where = f"{Path(path).name} line {line_num}"
                if _SLUG.fullmatch(event_id):
                    raise ValueError(f"{where}: unknown event id {event_id!r}")
                raise ValueError(f"{where}: event_id is not a valid id")
            present_ids.add(event_id)

    races: dict[tuple[str, Stratum], _Group] = defaultdict(_Group)
    rows_read = non_fin = invalid = out_of_bounds = sum_mismatch = 0
    present_types = {event_types[eid] for eid in present_ids}
    for etype_name in present_types:
        event_type(etype_name)
        if etype_name not in bounds:
            raise ValueError(f"bounds has no entry for event type {etype_name!r}")
        for seg in event_type(etype_name).segments:
            if seg not in bounds[etype_name]:
                raise ValueError(f"bounds[{etype_name!r}] has no entry for segment {seg!r}")

    def note(event_id: str, stratum: tuple[str, str] | None, reason: str) -> None:
        if detail is None:
            return
        detail.per_race.setdefault(event_id, Counter())[reason] += 1
        if stratum is not None:
            detail.per_stratum.setdefault((event_id, *stratum), Counter())[reason] += 1

    # Pass 2: read the files again and process each row as it streams past. Pass 1 checked
    # only the ids it saw, so a row with any other id means the file changed in between.
    for path in csv_paths:
        for line_num, row in _data_rows(Path(path)):
            event_id = row[0]
            if event_id not in present_ids:
                raise ValueError(
                    f"{Path(path).name} line {line_num}: the file changed during ingest")
            rows_read += 1
            if len(row) != len(NORMALISED_COLUMNS):
                invalid += 1
                note(event_id, None, "read")
                note(event_id, None, "invalid")
                continue
            status = row[col["status"]]
            gender, age = row[col["gender"]], row[col["age_group"]]
            stratum_key = (gender, age) if gender in GENDERS and age in AGE_GROUPS else None
            note(event_id, stratum_key, "read")
            try:
                year = int(row[col["year"]])
            except ValueError:
                invalid += 1
                note(event_id, stratum_key, "invalid")
                continue
            if status not in _STATUSES or stratum_key is None:
                invalid += 1
                note(event_id, stratum_key, "invalid")
                continue
            group = races[(event_id, Stratum(gender, age))]
            if status != "finisher":
                non_fin += 1
                group.non_finishers += 1
                note(event_id, stratum_key, "non_finisher")
                continue
            etype = event_type(event_types[event_id])
            times: dict[str, float] = {}
            for seg in etype.segments:
                value = _number(row[col[f"{seg}_s"]])
                if value is None:
                    break
                times[seg] = value
            else:
                lo_hi_ok = all(
                    bounds[etype.name][seg][0] <= t <= bounds[etype.name][seg][1]
                    for seg, t in times.items())
                if not lo_hi_ok:
                    out_of_bounds += 1
                    note(event_id, stratum_key, "out_of_bounds")
                    continue
                if (sum_tolerance_s is not None and len(etype.sports) > 1
                        and abs(sum(t for seg, t in times.items() if seg != "total")
                                - times["total"]) > sum_tolerance_s):
                    sum_mismatch += 1
                    note(event_id, stratum_key, "sum_mismatch")
                    continue
                group.n += 1
                group.years.add(year)
                for seg, t in times.items():
                    group.times[seg].append(t)
                note(event_id, stratum_key, "kept")
                continue
            invalid += 1
            note(event_id, stratum_key, "missing_segment")

    if detail is not None:
        for event_id in sorted(present_ids & detail.per_race.keys()):
            counts = detail.per_race[event_id]
            _LOG.info("%s: %s", event_id,
                      " ".join(f"{r}={counts[r]}" for r in INGEST_REASONS))

    # Rebuild every event type present.
    for etype_name in sorted(present_types):
        delete_event_type_distributions(session, etype_name)

    pooled: dict[tuple[str, Stratum], _Group] = defaultdict(_Group)
    for (event_id, stratum), g in races.items():
        p = pooled[(event_types[event_id], stratum)]
        p.n += g.n
        p.non_finishers += g.non_finishers
        p.years |= g.years
        for seg, ts in g.times.items():
            p.times[seg].extend(ts)

    skipped = written = 0

    def emit(event_id: str | None, etype_name: str, stratum: Stratum, g: _Group) -> None:
        nonlocal skipped, written
        if g.n == 0:
            return
        if g.n < 2:
            skipped += 1
            return
        for seg in event_type(etype_name).segments:
            q = np.quantile(g.times[seg], LEVELS).tolist()
            write_distribution(
                session, event_id=event_id, event_type=etype_name, segment=seg,
                stratum=stratum, quantiles=q, n=g.n, n_non_finishers=g.non_finishers,
                source=source, years=",".join(str(y) for y in sorted(g.years)))
            written += 1

    def skey(k: tuple[str, Stratum]) -> tuple[str, str, str]:
        return (k[0], k[1].gender, k[1].age_group)

    for key in sorted(races, key=skey):
        emit(key[0], event_types[key[0]], key[1], races[key])
    for key in sorted(pooled, key=skey):
        emit(None, key[0], key[1], pooled[key])

    return IngestReport(rows_read, non_fin, invalid, out_of_bounds, skipped, written,
                        sum_mismatch)


def _is_synthetic_race(session: Session, event_id: str) -> bool:
    """True for a race with stored curves that all come from the synthetic fixture."""
    sources = set(session.scalars(select(EventDistribution.source).where(
        EventDistribution.event_id == event_id).distinct()))
    return sources == {SYNTHETIC_SOURCE}


def ingest_scraped(
    session: Session, *, scraped_dir: Path, sources: Sequence[str],
    event_types: Sequence[str], settings: "RealDataSettings",
    bounds: Mapping[str, Mapping[str, Sequence[float]]],
    detail: IngestDetail | None = None,
) -> dict[str, IngestReport]:
    """Turn the selected cached races into events and curves; the caller commits.

    Everything is checked before anything is written. The synthetic fixture races of a type
    are removed with its curves; any other race the ingest would leave without curves is
    refused, and so is a race id reserved for a generic race. A type left with no pooled
    curve loses its generic race. Returns one report per event type.
    """
    from optimiser.events.scrapers import SOURCES
    from optimiser.events.scrapers.cache import RowCache

    selected = [r for r in settings.races if r.source in sources and r.event_type in event_types]
    if not selected:
        raise ValueError(
            f"no race in the settings has source in {list(sources)} and event type in "
            f"{list(event_types)}")
    for r in selected:
        if r.id in EVENT_TYPES:
            raise ValueError(
                f"race {r.id!r}: the id is reserved for the generic race of that distance")
    check_generic_ids(session)

    caches: dict[str, RowCache] = {}
    attributions: dict[str, str] = {}
    available: dict[str, dict[str, list[int]]] = {}
    cached_types: dict[str, dict[str, set[str]]] = {}
    for source_id in sorted({r.source for r in selected}):
        cache = RowCache(scraped_dir, source_id)
        manifest = cache.manifest()
        if manifest is None:
            raise ValueError(
                f"no cache for source {source_id!r}; run "
                f"'python -m optimiser.events.scrapers fetch --source {source_id}' first")
        if (not isinstance(manifest, dict)
                or not {"attribution", "races", "counts"} <= manifest.keys()):
            raise ValueError(f"{source_id}: cache manifest is incomplete; fetch the source again")
        if manifest.get("parser_version", 1) != SOURCES[source_id].parser_version:
            raise ValueError(
                f"{source_id}: the cache was built by an older parser; fetch the source again")
        caches[source_id] = cache
        attributions[source_id] = manifest["attribution"]
        years: dict[str, list[int]] = defaultdict(list)
        types: dict[str, set[str]] = defaultdict(set)
        for race in cache.races():
            years[race.race_id].append(race.year)
            types[race.race_id].add(race.event_type)
        available[source_id] = years
        cached_types[source_id] = types
    for sel in selected:
        for key in sel.race_keys:
            if key not in available[sel.source]:
                raise ValueError(
                    f"race {sel.id!r}: race_key {key!r} is not in the {sel.source} cache")
            for cached_type in sorted(cached_types[sel.source][key] - {sel.event_type}):
                raise ValueError(
                    f"race {sel.id!r}: race_key {key!r} is cached as {cached_type}, "
                    f"not {sel.event_type}")

    selected_ids = {r.id for r in selected}
    synthetic: dict[str, list[str]] = {}
    for etype_name in sorted({r.event_type for r in selected}):
        # A generic race has no curve of its own; a synthetic fixture race is replaced.
        others = sorted(e.id for e in session.scalars(select(Event))
                        if e.event_type == etype_name and e.id not in selected_ids
                        and not is_generic(e))
        synthetic[etype_name] = [e for e in others if _is_synthetic_race(session, e)]
        blocking = [e for e in others if e not in synthetic[etype_name]]
        if blocking:
            raise ValueError(
                f"the database holds other {etype_name} events ({', '.join(blocking)}) that "
                f"this ingest would leave without curves; use a separate --db")

    for event_id in sorted(e for ids in synthetic.values() for e in ids):
        session.execute(delete(EventDistribution).where(EventDistribution.event_id == event_id))
        session.delete(session.get(Event, event_id))
    session.flush()

    for r in selected:
        upsert_event(session, id=r.id, name=r.name, event_type=r.event_type,
                     location=r.location, course_notes=r.course_notes)

    reports: dict[str, IngestReport] = {}
    with tempfile.TemporaryDirectory() as tmp:
        for etype_name in sorted({r.event_type for r in selected}):
            races = [r for r in selected if r.event_type == etype_name]
            path = Path(tmp) / f"{etype_name}.csv"
            with open(path, "w", newline="", encoding="utf-8") as fh:
                writer = csv.writer(fh)
                writer.writerow(NORMALISED_COLUMNS)
                for r in races:
                    cache = caches[r.source]
                    for key in r.race_keys:
                        for year in sorted(available[r.source][key]):
                            for row in cache.rows(key, year):
                                cells = row.cells()
                                cells[0] = r.id
                                writer.writerow(cells)
            source_text = "; ".join(sorted({attributions[r.source] for r in races}))
            reports[etype_name] = ingest_results(
                session, [path], source=source_text, bounds=bounds,
                sum_tolerance_s=settings.sum_tolerance_s, detail=detail)
    generic_before = {e.id for e in list_events(session, generic_only=True)}
    generic_removed = generic_before - set(sync_generic_events(session))
    return {
        name: replace(report, synthetic_races_removed=tuple(synthetic[name]),
                      generic_races_removed=(name,) if name in generic_removed else ())
        for name, report in reports.items()
    }


def _check_arguments(sources: Sequence[str], event_types: Sequence[str],
                     settings: "RealDataSettings") -> None:
    """Refuse an unknown source, an unknown event type, or a type with no selected race."""
    from optimiser.events.scrapers import SOURCES
    from optimiser.events.types import EVENT_TYPES

    for source_id in sources:
        if source_id not in SOURCES:
            raise ValueError(
                f"unknown source {source_id!r}; known: {', '.join(sorted(SOURCES))}")
    for name in event_types:
        if name not in EVENT_TYPES:
            raise ValueError(
                f"unknown event type {name!r}; known: {', '.join(sorted(EVENT_TYPES))}")
        if not any(r.event_type == name and r.source in sources for r in settings.races):
            raise ValueError(
                f"no race in the settings has event type {name!r} and a source in "
                f"{list(sources)}")


def main(argv: Sequence[str] | None = None) -> int:
    import argparse
    import dataclasses
    import json
    import sys

    from sqlalchemy.exc import DatabaseError

    from optimiser.config.loader import ConfigError, load_config
    from optimiser.events.db import open_db
    from optimiser.events.scrapers.settings import load_real_data_settings

    p = argparse.ArgumentParser(prog="python -m optimiser.events.ingest")
    p.add_argument("--sources", nargs="+", required=True, metavar="ID")
    p.add_argument("--event-types", nargs="+", required=True, metavar="TYPE")
    p.add_argument("--db", required=True, metavar="PATH")
    p.add_argument("--scraped-dir", type=Path, default=Path("data/scraped"))
    p.add_argument("--settings", type=Path, default=None)
    p.add_argument("--report", type=Path, default=None, metavar="PATH")
    args = p.parse_args(argv)

    session: Session | None = None
    engine = None
    try:
        settings = load_real_data_settings(args.settings)
        _check_arguments(args.sources, args.event_types, settings)
        bounds = load_config().value("ingest_segment_bounds_s")
        engine = open_db(args.db)
        session = Session(engine)
        detail = IngestDetail()
        reports = ingest_scraped(
            session, scraped_dir=args.scraped_dir, sources=args.sources,
            event_types=args.event_types, settings=settings, bounds=bounds, detail=detail)
        session.commit()
        if args.report is not None:
            from datetime import date

            from optimiser.events.scrapers.cache import RowCache
            from optimiser.events.scrapers.quality import render_quality_report

            manifests = {s_id: m for s_id in args.sources
                         if (m := RowCache(args.scraped_dir, s_id).manifest()) is not None}
            text = render_quality_report(
                session, event_types=args.event_types, detail=detail, manifests=manifests,
                min_n=load_config().value("events_min_n"),
                min_n_quantiles=settings.report_min_n_quantiles, generated_on=date.today())
            try:
                args.report.write_text(text, encoding="utf-8")
            except OSError as exc:
                print(f"error: cannot write report: {exc.strerror or 'OSError'}",
                      file=sys.stderr)
                return 2
    except (ValueError, ConfigError, OSError, DatabaseError) as exc:
        if session is not None:
            session.rollback()
        print(f"error: {exc}", file=sys.stderr)
        return 2
    finally:
        if session is not None:
            session.close()
        if engine is not None:
            engine.dispose()
    print(json.dumps({t: dataclasses.asdict(r) for t, r in reports.items()}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
