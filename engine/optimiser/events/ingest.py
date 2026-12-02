"""Ingest normalised race-result CSVs into quantile distributions (spec §5.1).

Privacy guard: only the NORMALISED_COLUMNS are accepted; nothing from a row is
echoed in errors beyond the event id and the line number.
"""

from __future__ import annotations

import csv
import math
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from optimiser.events.db import (
    Event, delete_event_type_distributions, write_distribution,
)
from optimiser.events.quantiles import LEVELS
from optimiser.events.types import AGE_GROUPS, GENDERS, Stratum, event_type

NORMALISED_COLUMNS: tuple[str, ...] = (
    "event_id", "year", "gender", "age_group", "swim_s", "t1_s",
    "bike_s", "t2_s", "run_s", "total_s", "status",
)
_SLUG = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_STATUSES = ("finisher", "dnf", "dsq")


@dataclass(frozen=True)
class IngestReport:
    rows_read: int
    rows_non_finisher: int
    rows_invalid: int
    rows_out_of_bounds: int
    strata_skipped_small: int
    distributions_written: int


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


def ingest_results(
    session: Session, csv_paths: Sequence[Path], *, source: str,
    bounds: Mapping[str, Mapping[str, Sequence[float]]],
) -> IngestReport:
    event_types = {e.id: e.event_type for e in session.scalars(select(Event))}
    col = {name: i for i, name in enumerate(NORMALISED_COLUMNS)}

    # Pass 1: read and validate everything; nothing touches the database.
    parsed: list[tuple[str, int, list[str]]] = []
    for path in csv_paths:
        with open(path, newline="", encoding="utf-8") as fh:
            reader = csv.reader(fh)
            header = next(reader, [])
            _check_header(Path(path), header)
            for row in reader:
                if not row:
                    continue
                event_id = row[0] if row else ""
                if event_id not in event_types:
                    where = f"{Path(path).name} line {reader.line_num}"
                    if _SLUG.fullmatch(event_id):
                        raise ValueError(f"{where}: unknown event id {event_id!r}")
                    raise ValueError(f"{where}: event_id is not a valid id")
                parsed.append((event_id, reader.line_num, row))

    races: dict[tuple[str, Stratum], _Group] = defaultdict(_Group)
    rows_read = non_fin = invalid = out_of_bounds = 0
    present_types = {event_types[eid] for eid, _, _ in parsed}
    for etype_name in present_types:
        event_type(etype_name)
        if etype_name not in bounds:
            raise ValueError(f"bounds has no entry for event type {etype_name!r}")
        for seg in event_type(etype_name).segments:
            if seg not in bounds[etype_name]:
                raise ValueError(f"bounds[{etype_name!r}] has no entry for segment {seg!r}")

    for event_id, _line, row in parsed:
        rows_read += 1
        if len(row) != len(NORMALISED_COLUMNS):
            invalid += 1
            continue
        status = row[col["status"]]
        gender, age = row[col["gender"]], row[col["age_group"]]
        try:
            year = int(row[col["year"]])
        except ValueError:
            invalid += 1
            continue
        if status not in _STATUSES or gender not in GENDERS or age not in AGE_GROUPS:
            invalid += 1
            continue
        group = races[(event_id, Stratum(gender, age))]
        if status != "finisher":
            non_fin += 1
            group.non_finishers += 1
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
                continue
            group.n += 1
            group.years.add(year)
            for seg, t in times.items():
                group.times[seg].append(t)
            continue
        invalid += 1

    # Pass 2: rebuild every event type present.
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

    return IngestReport(rows_read, non_fin, invalid, out_of_bounds, skipped, written)
