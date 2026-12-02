"""Marathon results 2000-2019 from the Zenodo dataset (Albrecht, Ring-Jarvi, Hammerling).

- Licence: CC BY 4.0.
- Record: https://zenodo.org/record/6959864, checked 2026-12-03.
- zenodo.org/robots.txt gives the same result as for the IRONMAN file.
- Owner approval: 2026-12-03.
- The file contains runners' names, so it is only ever streamed. Name, country,
  home town, the source's index, the three place columns and the source's own
  sex column are never read into a row.
- The age group comes from Age. Agegroup is read only when Age is not an
  integer (whole race-years have Age NA), and only through one strict band
  pattern, NN-NN or NN+; a band that lies inside one stratum gives that
  stratum, and any other band excludes the row. No midpoint is ever used.
- The Marathon cell becomes a cache path and a manifest entry, so it must be
  one of the file's ten race values (MARATHONS) or the row is malformed.
"""

from __future__ import annotations

import math
import re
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
MAX_AGE = 110
_INTEGER = re.compile(r"-?[0-9]+")
_BAND = re.compile(r"([0-9]{1,2})-([0-9]{1,2})|([0-9]{1,2})\+")


class ZenodoMarathons(ZenodoCsvSource):
    source_id = "zenodo_marathons"
    url = "https://zenodo.org/records/6959864/files/all_marathons_final.csv?download=1"
    md5 = "fa8b968dd125a5fb298f0a3e434df82f"
    attribution = ("Albrecht, Ring-Jarvi and Hammerling, Marathon Data 2000-2019, Zenodo, "
                   "doi:10.5281/zenodo.6959864, CC BY 4.0")
    required_columns = ("Marathon", "Year", "Sex", "Age", "Agegroup", "Time", "Gun Time")
    parser_version = 2  # 2: Agegroup bands are read when Age is missing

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
        group = _age_group(record["Age"], record["Agegroup"])
        total = _total_s(record["Time"], record["Gun Time"])
        if total is None:
            raise RowExcluded("malformed")
        race = RaceRef(race_id, name, "marathon", year, self.url)
        return race, ResultRow(race_id, year, gender, group, None, None, None, None, None,
                               total, "finisher")


def _age_group(age_text: str, band_text: str) -> str:
    """The stratum from the age if it is an integer, else from a band inside one stratum."""
    age_text = age_text.strip()
    if _INTEGER.fullmatch(age_text):
        age = int(age_text)
        if not 0 <= age <= MAX_AGE:
            raise RowExcluded("malformed")
        return age_group_for(age)
    m = _BAND.fullmatch(band_text.strip())
    if m is None:
        raise RowExcluded("no_stratum")
    if m.group(3) is not None:  # NN+
        if int(m.group(3)) >= 70:
            return "70+"
        raise RowExcluded("age_band_straddles")
    lo, hi = int(m.group(1)), int(m.group(2))
    if lo > hi:
        raise RowExcluded("malformed")
    if hi < 18:
        raise RowExcluded("under_18")
    if lo >= 18 and age_group_for(lo) == age_group_for(hi):
        return age_group_for(lo)
    raise RowExcluded("age_band_straddles")


def _total_s(minutes: str, gun_time: str) -> int | None:
    """Net time (decimal minutes) when usable, else the gun time."""
    try:
        value = float(minutes)
    except ValueError:
        value = math.nan
    if math.isfinite(value) and value > 0:
        return round(value * 60)
    return parse_time_s(gun_time)
