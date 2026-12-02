"""Marathon results 2000-2019 from the Zenodo dataset (Albrecht, Ring-Jarvi, Hammerling).

- Licence: CC BY 4.0.
- Record: https://zenodo.org/record/6959864, checked 2026-12-03.
- zenodo.org/robots.txt gives the same result as for the IRONMAN file.
- Owner approval: 2026-12-03.
- The file contains runners' names, so it is only ever streamed. Name, country,
  home town, the source's index, the three place columns and the source's own
  sex and age-group columns are never read into a row.
- The Marathon cell becomes a cache path and a manifest entry, so it must be
  one of the file's ten race values (MARATHONS) or the row is malformed.
"""

from __future__ import annotations

import math
from collections.abc import Mapping

from optimiser.events.scrapers.base import (
    RaceRef,
    ResultRow,
    RowExcluded,
    age_group_for,
    parse_time_s,
    parse_year,
    slugify,
)
from optimiser.events.scrapers.zenodo import ZenodoCsvSource

MARATHONS = frozenset({
    "California_International", "Chicago", "Grandmas", "Honolulu", "Houston", "LA",
    "MarineCorps", "NYC", "Philadelphia", "Twin_Cities"})


class ZenodoMarathons(ZenodoCsvSource):
    source_id = "zenodo_marathons"
    url = "https://zenodo.org/records/6959864/files/all_marathons_final.csv?download=1"
    md5 = "fa8b968dd125a5fb298f0a3e434df82f"
    attribution = ("Albrecht, Ring-Jarvi and Hammerling, Marathon Data 2000-2019, Zenodo, "
                   "doi:10.5281/zenodo.6959864, CC BY 4.0")
    required_columns = ("Marathon", "Year", "Sex", "Age", "Time", "Gun Time")

    def map_record(self, record: Mapping[str, str]) -> tuple[RaceRef, ResultRow]:
        marathon = record["Marathon"].strip()
        if marathon not in MARATHONS:
            raise RowExcluded("malformed")
        name = f"{marathon.replace('_', ' ')} Marathon"
        race_id = slugify(name)
        year = parse_year(record["Year"])
        gender = record["Sex"].strip().upper()
        if gender not in ("M", "F"):
            raise RowExcluded("no_stratum")
        try:
            age = int(record["Age"].strip())
        except ValueError:
            raise RowExcluded("no_stratum") from None
        group = age_group_for(age)
        total = _total_s(record["Time"], record["Gun Time"])
        if total is None:
            raise RowExcluded("malformed")
        race = RaceRef(race_id, name, "marathon", year, self.url)
        return race, ResultRow(race_id, year, gender, group, None, None, None, None, None,
                               total, "finisher")


def _total_s(minutes: str, gun_time: str) -> int | None:
    """Net time (decimal minutes) when usable, else the gun time."""
    try:
        value = float(minutes)
    except ValueError:
        value = math.nan
    if math.isfinite(value) and value > 0:
        return round(value * 60)
    return parse_time_s(gun_time)
