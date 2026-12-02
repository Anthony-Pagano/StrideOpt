"""IRONMAN 70.3 results from the Zenodo dataset (Seffrin et al.).

- Licence: CC BY 4.0.
- Record: https://zenodo.org/records/23421027 (v4.0.0), checked 2026-12-03.
- zenodo.org/robots.txt allows /records/*/files/ with Crawl-delay: 10.
- Owner approval: 2026-12-03.
- The file is de-identified but still carries bib numbers; this adapter drops
  them. Country, the source's event id, every rank, AWA points, distances and
  the source column are never read into a row either.
- Two caveats from docs/data/source-review.md section A7: the authors compiled
  the data from IRONMAN's results API and CoachCox, so IRONMAN's own site terms
  are not thereby waived; and v4.0.0 is newer than the peer-reviewed article,
  whose counts are in places overstated, so the version and checksum are pinned.
- A race's display name becomes a cache path and a manifest entry, so it must
  look like a race name (valid_race_name) or the row is malformed.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from optimiser.events.scrapers.base import (
    RaceRef,
    ResultRow,
    RowExcluded,
    parse_division,
    parse_time_s,
    parse_year,
    slugify,
)
from optimiser.events.scrapers.zenodo import ZenodoCsvSource

_STATUS = {"FIN": "finisher", "DNF": "dnf", "DQ": "dsq", "DNS": "did_not_start"}
_LEADING_YEAR = re.compile(r"^\d{4} ")
_TRAILING_YEAR = re.compile(r" \d{4}$")
_NAME_PUNCTUATION = frozenset(" .,'’&()/-:")
_ASCII_DIGITS = frozenset("0123456789")
_FOUR_DIGITS = re.compile(r"[0-9]{4}")


def valid_race_name(name: str) -> bool:
    """True if name looks like a 70.3 race name rather than a merged or stray cell."""
    return (1 <= len(name) <= 80 and "70.3" in name
            and all(c.isalpha() or c in _ASCII_DIGITS or c in _NAME_PUNCTUATION for c in name)
            and not _FOUR_DIGITS.search(name))


def race_key(event_name: str) -> tuple[str, str]:
    """(race_id, display name) from either the official or the aggregator name form."""
    name = event_name.strip()
    name = _LEADING_YEAR.sub("", name) if _LEADING_YEAR.match(name) else _TRAILING_YEAR.sub("", name)
    if ": " in name:
        name, _, sub = name.rpartition(": ")
        if sub.strip().lower() != "triathlon":
            raise RowExcluded("other_subevent")
    name = name.strip()
    if not valid_race_name(name):
        raise RowExcluded("malformed")
    return slugify(name), name


class ZenodoIronman(ZenodoCsvSource):
    source_id = "zenodo_ironman"
    url = "https://zenodo.org/records/23421027/files/ironman_dataset_deidentified.csv?download=1"
    md5 = "e72f60e8412dc2dc85b81200ea338bd4"
    attribution = ("Seffrin et al., IRONMAN triathlon records 2002-2026, v4.0.0, Zenodo, "
                   "doi:10.5281/zenodo.23421027, CC BY 4.0")
    required_columns = ("race_type", "finish_status", "event_name", "race_year", "age_group",
                        "swim_sec", "t1_sec", "bike_sec", "t2_sec", "run_sec", "overall_sec")

    def map_record(self, record: Mapping[str, str]) -> tuple[RaceRef, ResultRow]:
        if record["race_type"].strip().lower() != "him":
            raise RowExcluded("other_race_type")
        status = _STATUS.get(record["finish_status"].strip().upper())
        if status is None:
            raise RowExcluded("unknown_status")
        if status == "did_not_start":
            raise RowExcluded("did_not_start")
        race_id, name = race_key(record["event_name"])
        year = parse_year(record["race_year"])
        gender, group = parse_division(record["age_group"])
        if status == "finisher":
            times = [parse_time_s(record[k]) for k in (
                "swim_sec", "t1_sec", "bike_sec", "t2_sec", "run_sec", "overall_sec")]
        else:
            times = [None] * 6
        race = RaceRef(race_id, name, "ironman_70_3", year, self.url)
        return race, ResultRow(race_id, year, gender, group, *times, status)
