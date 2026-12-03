"""Which cached races become events: the labelled real_data.yaml and its validation."""

from __future__ import annotations

import math
import re
import tempfile
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

from optimiser.config.loader import ConfigError, load_config
from optimiser.events.scrapers import SOURCES
from optimiser.events.scrapers.http import MIN_INTERVAL_FLOOR_S
from optimiser.events.types import EVENT_TYPES

_SLUG = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_FIELDS = {"id", "name", "event_type", "location", "source", "race_keys", "course_notes"}
_REQUIRED = {"id", "name", "event_type", "source", "race_keys"}
MIN_REPORT_QUANTILE_N = 10  # report_min_n_quantiles may not be set below this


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
    report_min_n_quantiles: int
    races: tuple[RaceSelection, ...]


def _parse_race(index: int, entry: object) -> RaceSelection:
    where = f"races entry {index}"
    if not isinstance(entry, dict):
        raise ConfigError(f"{where}: must be a mapping")
    keys = set(entry)
    if not _REQUIRED <= keys or not keys <= _FIELDS:
        raise ConfigError(
            f"{where}: fields must include {sorted(_REQUIRED)} and only {sorted(_FIELDS)}")
    race_id = entry["id"]
    if not isinstance(race_id, str) or not _SLUG.fullmatch(race_id):
        raise ConfigError(f"{where}: id is not a slug")
    where = f"race {race_id!r}"
    if race_id in EVENT_TYPES:
        raise ConfigError(f"{where}: the id is reserved for the generic race of that distance")
    if entry["event_type"] not in EVENT_TYPES:
        raise ConfigError(f"{where}: unknown event_type {entry['event_type']!r}")
    if entry["source"] not in SOURCES:
        raise ConfigError(f"{where}: unknown source {entry['source']!r}")
    race_keys = entry["race_keys"]
    if (not isinstance(race_keys, list) or not race_keys
            or not all(isinstance(k, str) and k for k in race_keys)):
        raise ConfigError(f"{where}: race_keys must be a non-empty list of race ids")
    for field in ("name", "location", "course_notes"):
        if field in entry and not isinstance(entry[field], str):
            raise ConfigError(f"{where}: {field} must be a string")
    return RaceSelection(
        id=race_id, name=entry["name"], event_type=entry["event_type"],
        location=entry.get("location", ""), source=entry["source"],
        race_keys=tuple(race_keys), course_notes=entry.get("course_notes", ""))


def load_real_data_settings(path: Path | None = None) -> RealDataSettings:
    if path is None:
        text = (resources.files("optimiser.events.scrapers") / "real_data.yaml").read_text(
            encoding="utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "real_data.yaml"
            copy.write_text(text, encoding="utf-8")
            config = load_config(copy)
    else:
        config = load_config(path)
    raw = config.value("races")
    if not isinstance(raw, list):
        raise ConfigError("races must be a list")
    races = tuple(_parse_race(i, e) for i, e in enumerate(raw))
    seen_ids: set[str] = set()
    seen_keys: dict[tuple[str, str], str] = {}
    for r in races:
        if r.id in seen_ids:
            raise ConfigError(f"duplicate race id {r.id!r}")
        seen_ids.add(r.id)
        for key in r.race_keys:
            if (r.source, key) in seen_keys:
                raise ConfigError(
                    f"race_key {key!r} of {r.source} is listed under both "
                    f"{seen_keys[(r.source, key)]!r} and {r.id!r}")
            seen_keys[(r.source, key)] = r.id
    interval = config.value("fetch_min_interval_s")
    if (not isinstance(interval, (int, float)) or isinstance(interval, bool)
            or not MIN_INTERVAL_FLOOR_S <= interval < math.inf):
        raise ConfigError(
            f"fetch_min_interval_s must be a number of at least {MIN_INTERVAL_FLOOR_S}")
    min_n_quantiles = config.value("report_min_n_quantiles")
    if (not isinstance(min_n_quantiles, int) or isinstance(min_n_quantiles, bool)
            or min_n_quantiles < MIN_REPORT_QUANTILE_N):
        raise ConfigError(
            f"report_min_n_quantiles must be an integer of at least {MIN_REPORT_QUANTILE_N}")
    return RealDataSettings(
        fetch_min_interval_s=float(interval),
        sum_tolerance_s=float(config.value("ingest_sum_tolerance_s")),
        report_min_n_quantiles=min_n_quantiles,
        races=races)
