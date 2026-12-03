"""SQLite store of race-time quantile curves and the specific-or-pooled lookup (spec §5.1)."""

from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Iterable, Mapping, Sequence
from urllib.parse import quote

from sqlalchemy import JSON, ForeignKey, Engine, create_engine, delete, func, inspect, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
from sqlalchemy.pool import StaticPool

from optimiser.events.quantiles import QuantileDistribution
from optimiser.events.types import EVENT_TYPES, EventType, Stratum, event_type as lookup_event_type

SYNTHETIC_SOURCE = "synthetic fixture — not real data"
GENERIC_COURSE_NOTES = "Generic race: compared against every result of this distance in the database."


class Base(DeclarativeBase):
    pass


class Event(Base):
    __tablename__ = "event"

    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    event_type: Mapped[str]
    location: Mapped[str] = mapped_column(default="")
    course_notes: Mapped[str] = mapped_column(default="")


class EventDistribution(Base):
    __tablename__ = "event_distribution"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[str | None] = mapped_column(ForeignKey("event.id"), index=True)
    event_type: Mapped[str]
    segment: Mapped[str]
    gender: Mapped[str]
    age_group: Mapped[str]
    quantiles: Mapped[list[float]] = mapped_column(JSON)
    n: Mapped[int]
    n_non_finishers: Mapped[int]
    source: Mapped[str]
    years: Mapped[str]


class EventNotFound(LookupError):
    pass


class DistributionNotFound(LookupError):
    pass


class NotAnEventsDatabase(LookupError):
    pass


def _open_read_only(path: str | Path) -> Engine:
    if str(path) == ":memory:" or not Path(path).is_file():
        raise NotAnEventsDatabase(f"{path} is not an events database: file not found")
    # No normpath/realpath: open exactly the file is_file() checked (".." must resolve physically).
    text = str(path)
    if not os.path.isabs(text):
        text = os.getcwd() + "/" + text
    absolute = "/" + text.lstrip("/")  # a leading "//" would read as a URI authority
    uri = f"file:{quote(absolute)}?mode=ro"
    engine = create_engine("sqlite://", creator=lambda: sqlite3.connect(uri, uri=True))
    opened = False
    try:
        tables = set(inspect(engine).get_table_names())  # reads the file, so open errors surface here
        missing = sorted({Event.__tablename__, EventDistribution.__tablename__} - tables)
        if missing:
            raise NotAnEventsDatabase(f"{path} is not an events database: no table {', '.join(missing)}")
        opened = True
        return engine
    finally:
        if not opened:  # the caller never sees this engine, so release it here
            engine.dispose()


def open_db(path: str | Path, *, create: bool = True) -> Engine:
    """Open the events database. With create=False (the read path) nothing is created or written."""
    if not create:
        return _open_read_only(path)
    if str(path) == ":memory:":
        engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
    else:
        engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)  # touches the file, so open errors surface here
    return engine


def upsert_event(
    session: Session, *, id: str, name: str, event_type: str,
    location: str = "", course_notes: str = "", generic: bool = False,
) -> None:
    """Insert or update an event. An event type's name is reserved as the id of that type's
    generic race, which only sync_generic_events writes (generic=True)."""
    lookup_event_type(event_type)  # ValueError for an unknown type
    if generic and id != event_type:
        raise ValueError(f"a generic race's id is its event type, not {id!r}")
    if id in EVENT_TYPES and not generic:
        raise ValueError(f"event id {id!r} is reserved for the generic race of that distance")
    row = session.get(Event, id)
    if row is None:
        session.add(Event(id=id, name=name, event_type=event_type,
                          location=location, course_notes=course_notes))
    else:
        row.name, row.event_type = name, event_type
        row.location, row.course_notes = location, course_notes
    session.flush()


def is_generic(event: Event) -> bool:
    """A generic race has its event type's name as id and is compared against the pooled curve."""
    return event.id == event.event_type


def _race_distance_m(event: Event) -> float:
    return sum(lookup_event_type(event.event_type).distance_m.values())


def list_events(session: Session, *, generic_only: bool = False) -> list[Event]:
    """Generic races first, by total race distance; then the specific races by name."""
    events = [e for e in session.scalars(select(Event)) if not generic_only or is_generic(e)]
    return sorted(events, key=lambda e: (0, _race_distance_m(e), e.id) if is_generic(e)
                  else (1, 0.0, e.name, e.id))


def check_generic_ids(session: Session) -> None:
    """Refuse a database in which an id reserved for a generic race holds another race:
    one of another type, or one with results of its own (a database built before the
    ids were reserved could hold either)."""
    problems = []
    for name in sorted(EVENT_TYPES):
        row = session.get(Event, name)
        if row is None:
            continue
        if row.event_type != name:
            problems.append(f"event {name!r} is of type {row.event_type}")
        elif session.scalar(select(EventDistribution.id).where(
                EventDistribution.event_id == name).limit(1)) is not None:
            problems.append(f"event {name!r} has results of its own")
        else:
            continue
        problems[-1] += f", but the id {name!r} is reserved for the generic race of that distance"
    if problems:
        raise ValueError("; ".join(problems))


def sync_generic_events(session: Session) -> list[str]:
    """Give each event type with a pooled 'total' curve its generic race, and remove the
    generic race of a type without one. Returns the ids of the generic races kept.

    Refuses, before writing anything, a database in which a reserved id holds another race."""
    check_generic_ids(session)
    pooled_types = set(session.scalars(select(EventDistribution.event_type).where(
        EventDistribution.event_id.is_(None), EventDistribution.segment == "total").distinct()))
    kept = []
    for name in sorted(EVENT_TYPES):
        if name in pooled_types:
            upsert_event(session, id=name, name=EVENT_TYPES[name].display_name, event_type=name,
                         course_notes=GENERIC_COURSE_NOTES, generic=True)
            kept.append(name)
        else:
            row = session.get(Event, name)
            if row is not None and is_generic(row):
                session.delete(row)
    session.flush()
    return kept


def write_distribution(
    session: Session, *, event_id: str | None, event_type: str, segment: str,
    stratum: Stratum, quantiles: Sequence[float], n: int, n_non_finishers: int,
    source: str, years: str,
) -> None:
    session.add(EventDistribution(
        event_id=event_id, event_type=event_type, segment=segment,
        gender=stratum.gender, age_group=stratum.age_group,
        quantiles=[float(q) for q in quantiles], n=n, n_non_finishers=n_non_finishers,
        source=source, years=years,
    ))
    session.flush()


def delete_event_type_distributions(session: Session, event_type: str) -> None:
    session.execute(delete(EventDistribution).where(EventDistribution.event_type == event_type))
    session.flush()


@dataclass(frozen=True)
class FieldInfo:
    """What the pooled curve of an event's type is made of."""
    source: str          # the distributions' source text
    synthetic: bool      # source is the synthetic fixture's
    races: int           # distinct specific races of the type that have results
    years: str           # as stored, e.g. "2025" or "2015,2016,2017"


def field_info(session: Session, event_id: str) -> FieldInfo:
    """Describe the field of the event's type: its pooled curves, shared by every race of the type."""
    event = session.get(Event, event_id)
    if event is None:
        raise EventNotFound(f"unknown event {event_id!r}")
    rows = session.execute(select(EventDistribution.source, EventDistribution.years).where(
        EventDistribution.event_id.is_(None),
        EventDistribution.event_type == event.event_type,
        EventDistribution.segment == "total",
    )).all()
    if not rows:
        raise DistributionNotFound(
            f"no pooled curve for event {event_id!r} (event type {event.event_type})")
    sources = sorted({r.source for r in rows})
    return FieldInfo(
        source="; ".join(sources),
        synthetic=SYNTHETIC_SOURCE in sources,
        races=count_races_with_results(session, event.event_type),
        years=_merged_years(r.years for r in rows),
    )


def count_races_with_results(session: Session, event_type: str) -> int:
    """The specific races of the type that have results of their own."""
    return session.scalar(select(func.count(EventDistribution.event_id.distinct())).where(
        EventDistribution.event_type == event_type,
        EventDistribution.event_id.is_not(None),
        EventDistribution.event_id != EventDistribution.event_type,
    ))


def _merged_years(values: Iterable[str]) -> str:
    """The distinct years of the stored values, in order; a value that is not a
    comma-separated list of years is kept as stored, after the years."""
    years: set[int] = set()
    other: set[str] = set()
    for value in values:
        parts = [p.strip() for p in value.split(",") if p.strip()]
        if all(p.isascii() and p.isdigit() for p in parts):
            years.update(int(p) for p in parts)
        else:
            other.add(value)
    return ",".join([str(y) for y in sorted(years)] + sorted(other))


@dataclass(frozen=True)
class EventDistributions:
    event_id: str
    event_type: EventType
    stratum: Stratum
    segments: Mapping[str, QuantileDistribution]
    pooled: bool
    n: int
    source: str
    years: str


def _rows(session: Session, event_id: str | None, etype: str, stratum: Stratum) -> dict[str, EventDistribution]:
    cond = EventDistribution.event_id.is_(None) if event_id is None else EventDistribution.event_id == event_id
    stmt = select(EventDistribution).where(
        cond,
        EventDistribution.event_type == etype,
        EventDistribution.gender == stratum.gender,
        EventDistribution.age_group == stratum.age_group,
    ).order_by(EventDistribution.id)
    return {r.segment: r for r in session.scalars(stmt)}


def get_event_distributions(
    session: Session, event_id: str, stratum: Stratum, *, min_n: int, min_n_pooled: int
) -> EventDistributions:
    event = session.get(Event, event_id)
    if event is None:
        raise EventNotFound(f"unknown event {event_id!r}")
    etype = lookup_event_type(event.event_type)

    rows = _rows(session, event_id, event.event_type, stratum)
    pooled = not ("total" in rows and rows["total"].n >= min_n)
    if pooled:
        rows = _rows(session, None, event.event_type, stratum)

    where = f"event {event_id!r}, stratum {stratum.gender} {stratum.age_group}"
    if "total" not in rows:
        raise DistributionNotFound(f"no 'total' distribution for {where}")
    if pooled and rows["total"].n < min_n_pooled:
        raise DistributionNotFound(
            f"too few finishers in the pooled curve for {where}: n={rows['total'].n} < {min_n_pooled}")
    for seg in etype.segments:
        if seg not in rows:
            raise DistributionNotFound(f"no {seg!r} distribution for {where}")

    total = rows["total"]
    return EventDistributions(
        event_id=event_id,
        event_type=etype,
        stratum=stratum,
        segments=MappingProxyType({
            seg: QuantileDistribution(tuple(float(q) for q in rows[seg].quantiles))
            for seg in etype.segments
        }),
        pooled=pooled,
        n=total.n,
        source=total.source,
        years=total.years,
    )
