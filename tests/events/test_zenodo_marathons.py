"""ZenodoMarathons tests: the fixture is synthetic; no sockets, no real waiting."""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

import httpx
import pytest

from optimiser.events.scrapers.base import ResultRow, RowExcluded
from optimiser.events.scrapers.http import PoliteClient
from optimiser.events.scrapers.zenodo_marathons import ZenodoMarathons

FIXTURE = Path(__file__).parent / "fixtures" / "zenodo_marathons_sample.csv"
ROBOTS = "https://zenodo.org/robots.txt"


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, d: float) -> None:
        self.now += d


class _BrokenBody(httpx.SyncByteStream):
    def __init__(self, body: bytes) -> None:
        self._body = body

    def __iter__(self):
        yield self._body[: len(self._body) // 2]
        raise httpx.ReadError("connection dropped")


class Rig:
    def __init__(self, body: bytes, broken: bool = False) -> None:
        self.body = body
        self.broken = broken
        self.requested: list[str] = []
        self.md5 = hashlib.md5(body).hexdigest()
        clock = _Clock()
        self.client = PoliteClient(
            contact="ops@example.org", transport=httpx.MockTransport(self._handle),
            clock=clock, sleep=clock.sleep)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requested.append(url)
        if url == ROBOTS:
            return httpx.Response(404)
        if url == ZenodoMarathons.url:
            if self.broken:
                return httpx.Response(200, stream=_BrokenBody(self.body),
                                      headers={"content-type": "text/csv"})
            return httpx.Response(200, content=self.body, headers={"content-type": "text/csv"})
        return httpx.Response(404)

    def source(self, root: Path, md5: str | None = None) -> ZenodoMarathons:
        return ZenodoMarathons(root, self.client, md5=md5 or self.md5)


@pytest.fixture
def rig() -> Rig:
    return Rig(FIXTURE.read_bytes())


def records() -> list[dict[str, str]]:
    with FIXTURE.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_finisher_row_maps_to_a_result_row(tmp_path):
    race, row = ZenodoMarathons(tmp_path).map_record(records()[0])
    assert race.race_id == "chicago-marathon" and race.event_type == "marathon"
    assert row == ResultRow(
        "chicago-marathon", 2018, "M", "30-34", None, None, None, None, None, 11130, "finisher")


def test_age_seventy_two_goes_to_the_open_group(tmp_path):
    _, row = ZenodoMarathons(tmp_path).map_record(records()[3])
    assert row.age_group == "70+"


def test_gun_time_is_used_when_time_is_blank(tmp_path):
    _, row = ZenodoMarathons(tmp_path).map_record(records()[6])
    assert row.total_s == 12615 and row.gender == "M" and row.age_group == "40-44"


@pytest.mark.parametrize("index, group", [
    (10, "35-39"),   # Age NA, Agegroup 35-39
    (11, "70+"),     # Age NA, Agegroup 75-79
    (12, "70+"),     # Age NA, Agegroup 80+
])
def test_a_missing_age_uses_a_band_inside_one_stratum(index, group, tmp_path):
    _, row = ZenodoMarathons(tmp_path).map_record(records()[index])
    assert row.age_group == group


@pytest.mark.parametrize("index, reason", [
    (13, "age_band_straddles"),  # Age NA, Agegroup 18-34
    (14, "under_18"),            # Age NA, Agegroup 0-17
    (15, "no_stratum"),          # Age NA, Agegroup NA
    (16, "malformed"),           # Age NA, Agegroup 39-35
    (17, "no_stratum"),          # Age x, Agegroup is not a band
    (18, "malformed"),           # Age 120
    (21, "malformed"),           # Time nan and Gun Time NA
])
def test_rows_without_a_usable_age_or_time_are_excluded(index, reason, tmp_path):
    with pytest.raises(RowExcluded) as exc:
        ZenodoMarathons(tmp_path).map_record(records()[index])
    assert exc.value.reason == reason


@pytest.mark.parametrize("index, total", [(19, 13530), (20, 14110)])  # Time nan, Time -5
def test_gun_time_is_used_when_time_is_not_a_positive_number(index, total, tmp_path):
    _, row = ZenodoMarathons(tmp_path).map_record(records()[index])
    assert row.total_s == total


def record(**over: str) -> dict[str, str]:
    return {**records()[0], **over}


@pytest.mark.parametrize("band, group", [
    ("35-39", "35-39"), ("18-24", "18-24"), ("65-69", "65-69"), (" 45-49 ", "45-49"),
    ("70-74", "70+"), ("75-79", "70+"), ("70-99", "70+"), ("80+", "70+"), ("70+", "70+")])
def test_band_inside_one_stratum_gives_that_stratum(band, group, tmp_path):
    _, row = ZenodoMarathons(tmp_path).map_record(record(Age="NA", Agegroup=band))
    assert row.age_group == group


@pytest.mark.parametrize("band, reason", [
    ("18-34", "age_band_straddles"), ("15-19", "age_band_straddles"),
    ("0-21", "age_band_straddles"), ("65+", "age_band_straddles"),
    ("12-18", "age_band_straddles"), ("10+", "age_band_straddles"),
    ("40-49", "age_band_straddles"),
    ("0-17", "under_18"), ("0-4", "under_18"), ("5-9", "under_18"), ("14-15", "under_18"),
    ("39-35", "malformed"), ("19-18", "malformed"),
    ("NA", "no_stratum"), ("", "no_stratum"), ("M35-39", "no_stratum"),
    ("35-39 years", "no_stratum"), ("100-104", "no_stratum"), ("35 - 39", "no_stratum"),
    ("３５-３９", "no_stratum"), ("35+39", "no_stratum"), ("-5", "no_stratum")])
def test_other_bands_are_excluded_with_a_reason(band, reason, tmp_path):
    with pytest.raises(RowExcluded) as exc:
        ZenodoMarathons(tmp_path).map_record(record(Age="NA", Agegroup=band))
    assert exc.value.reason == reason


@pytest.mark.parametrize("age, group", [(" 31 ", "30-34"), ("110", "70+"), ("18", "18-24")])
def test_an_integer_age_ignores_the_band(age, group, tmp_path):
    _, row = ZenodoMarathons(tmp_path).map_record(record(Age=age, Agegroup="18-34"))
    assert row.age_group == group


@pytest.mark.parametrize("age, reason", [
    ("111", "malformed"), ("-1", "malformed"), ("120", "malformed"),
    ("17", "under_18"), ("0", "under_18")])
def test_an_integer_age_outside_the_range_or_under_18_is_excluded(age, reason, tmp_path):
    with pytest.raises(RowExcluded) as exc:
        ZenodoMarathons(tmp_path).map_record(record(Age=age, Agegroup="35-39"))
    assert exc.value.reason == reason


def test_manifest_counts(rig, tmp_path):
    m = rig.source(tmp_path).materialise()
    assert m["counts"] == {"read": 22, "kept": 12, "excluded": {
        "under_18": 2, "no_stratum": 3, "malformed": 4, "age_band_straddles": 1}}
    assert m["source_id"] == "zenodo_marathons" and m["md5"] == rig.md5
    assert m["attribution"] == ZenodoMarathons.attribution
    assert m["parser_version"] == ZenodoMarathons.parser_version == 2


def file_requests(rig: Rig) -> int:
    return rig.requested.count(ZenodoMarathons.url)


def test_an_up_to_date_cache_is_reused(rig, tmp_path):
    rig.source(tmp_path).materialise()
    rig.source(tmp_path).materialise()
    assert file_requests(rig) == 1


@pytest.mark.parametrize("old", [1, None])
def test_a_cache_from_an_older_parser_is_fetched_again(old, rig, tmp_path):
    rig.source(tmp_path).materialise()
    path = tmp_path / "zenodo_marathons" / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if old is None:
        del manifest["parser_version"]   # written before the key existed: version 1
    else:
        manifest["parser_version"] = old
    path.write_text(json.dumps(manifest), encoding="utf-8")
    m = rig.source(tmp_path).materialise()
    assert file_requests(rig) == 2
    assert m["parser_version"] == 2 and m["counts"]["kept"] == 12


def test_races_and_years(rig, tmp_path):
    races = rig.source(tmp_path).list_races()
    assert [(r.race_id, r.year) for r in races] == [
        ("chicago-marathon", 2018), ("chicago-marathon", 2019), ("houston-marathon", 2018)]
    assert {r.name for r in races if r.race_id == "chicago-marathon"} == {"Chicago Marathon"}


def test_no_personal_cell_reaches_the_cache(rig, tmp_path):
    rig.source(tmp_path).materialise()
    for path in tmp_path.rglob("*"):
        if path.is_file():
            text = path.read_text(encoding="utf-8", errors="replace")
            assert "Test Athlete" not in text and "Fakeburg" not in text
