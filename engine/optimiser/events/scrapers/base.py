"""Shared row types and parsing helpers for the results scrapers.

Privacy guard: ResultRow carries only the normalised columns; names, bibs,
ranks and countries have no place to live. RowExcluded carries a reason code
and never any row content.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Protocol

from optimiser.events.ingest import NORMALISED_COLUMNS
from optimiser.events.types import AGE_GROUPS, GENDERS

EXCLUSION_REASONS: tuple[str, ...] = (
    "professional", "relay_or_team", "other_subevent", "no_stratum", "under_18",
    "did_not_start", "unknown_status", "other_race_type", "malformed", "age_band_straddles")

_STATUSES = ("finisher", "dnf", "dsq")
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_DIVISION_RE = re.compile(r"^([MF])(\d{2})(?:-(\d{2})|(\+))$")
_YEAR_RE = re.compile(r"[0-9]{4}")


class RowExcluded(Exception):
    """A source row that is deliberately left out of the normalised output."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class RaceRef:
    race_id: str
    name: str
    event_type: str
    year: int
    url: str


@dataclass(frozen=True)
class ResultRow:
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
    status: str

    def __post_init__(self) -> None:
        if self.gender not in GENDERS:
            raise ValueError("gender outside the contract")
        if self.age_group not in AGE_GROUPS:
            raise ValueError("age_group outside the contract")
        if self.status not in _STATUSES:
            raise ValueError("status outside the contract")
        if not _SLUG_RE.match(self.event_id):
            raise ValueError("event_id is not a slug")

    def cells(self) -> list[str]:
        return ["" if (v := getattr(self, c)) is None else str(v) for c in NORMALISED_COLUMNS]

    @classmethod
    def from_cells(cls, cells: Sequence[str]) -> "ResultRow":
        if len(cells) != len(NORMALISED_COLUMNS):
            raise ValueError("wrong number of cells")
        d = dict(zip(NORMALISED_COLUMNS, cells))
        opt = lambda c: int(d[c]) if d[c] != "" else None  # noqa: E731
        return cls(
            event_id=d["event_id"], year=int(d["year"]), gender=d["gender"],
            age_group=d["age_group"], swim_s=opt("swim_s"), t1_s=opt("t1_s"),
            bike_s=opt("bike_s"), t2_s=opt("t2_s"), run_s=opt("run_s"),
            total_s=opt("total_s"), status=d["status"])


class ResultsScraper(Protocol):
    source_id: str

    def list_races(self) -> list[RaceRef]: ...

    def fetch_results(self, race: RaceRef) -> Iterator[ResultRow]: ...


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:64].strip("-")
    if not slug:
        raise RowExcluded("malformed")
    return slug


def parse_year(text: str) -> int:
    """A four-digit year from 1970 to 2100; anything else is a malformed row."""
    text = text.strip()
    if not _YEAR_RE.fullmatch(text) or not 1970 <= int(text) <= 2100:
        raise RowExcluded("malformed")
    return int(text)


def parse_time_s(text: str) -> int | None:
    """H:MM:SS, MM:SS or plain seconds -> whole seconds; None if absent or invalid."""
    parts = text.strip().split(":")
    if not 1 <= len(parts) <= 3:
        return None
    try:
        nums = [float(p) for p in parts]
    except ValueError:
        return None
    if any(not (n == n and n >= 0 and n != float("inf")) for n in nums):
        return None
    if any(p.strip().startswith(("+", "-")) for p in parts):
        return None
    if len(parts) > 1 and (any(n >= 60 for n in nums[1:]) or any(n != int(n) for n in nums[:-1])):
        return None
    total = 0.0
    for n in nums:
        total = total * 60 + n
    seconds = int(total)
    return seconds if seconds > 0 else None


def age_group_for(age: int) -> str:
    if age < 18:
        raise RowExcluded("under_18")
    if age >= 70:
        return "70+"
    for g in AGE_GROUPS[:-1]:
        lo, hi = (int(x) for x in g.split("-"))
        if lo <= age <= hi:
            return g
    raise RowExcluded("no_stratum")  # unreachable while AGE_GROUPS is contiguous


def parse_division(code: str) -> tuple[str, str]:
    c = code.strip().upper()
    if "PRO" in c:
        raise RowExcluded("professional")
    if "RELAY" in c or "TEAM" in c:
        raise RowExcluded("relay_or_team")
    m = _DIVISION_RE.match(c)
    if not m:
        raise RowExcluded("no_stratum")
    gender, lo, hi, plus = m.group(1), int(m.group(2)), m.group(3), m.group(4)
    if lo < 18:
        raise RowExcluded("under_18")
    if lo >= 70:
        return gender, "70+"
    group = f"{lo}-{hi}"
    if plus or group not in AGE_GROUPS:
        raise RowExcluded("no_stratum")
    return gender, group
