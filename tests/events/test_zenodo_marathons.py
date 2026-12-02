"""ZenodoMarathons tests: the fixture is synthetic; no sockets, no real waiting."""

from __future__ import annotations

import csv
import hashlib
from pathlib import Path

import httpx
import pytest

from optimiser.events.scrapers.base import ResultRow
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
    assert race.race_id == "test-city-marathon" and race.event_type == "marathon"
    assert row == ResultRow(
        "test-city-marathon", 2018, "M", "30-34", None, None, None, None, None, 11130, "finisher")


def test_age_seventy_two_goes_to_the_open_group(tmp_path):
    _, row = ZenodoMarathons(tmp_path).map_record(records()[3])
    assert row.age_group == "70+"


def test_gun_time_is_used_when_time_is_blank(tmp_path):
    _, row = ZenodoMarathons(tmp_path).map_record(records()[6])
    assert row.total_s == 12615 and row.gender == "M" and row.age_group == "40-44"


def test_manifest_counts(rig, tmp_path):
    m = rig.source(tmp_path).materialise()
    assert m["counts"] == {"read": 10, "kept": 7, "excluded": {
        "under_18": 1, "no_stratum": 1, "malformed": 1}}
    assert m["source_id"] == "zenodo_marathons" and m["md5"] == rig.md5
    assert m["attribution"] == ZenodoMarathons.attribution


def test_races_and_years(rig, tmp_path):
    races = rig.source(tmp_path).list_races()
    assert [(r.race_id, r.year) for r in races] == [
        ("otherton-marathon", 2018), ("test-city-marathon", 2018), ("test-city-marathon", 2019)]
    assert {r.name for r in races if r.race_id == "test-city-marathon"} == {"Test City Marathon"}


def test_no_personal_cell_reaches_the_cache(rig, tmp_path):
    rig.source(tmp_path).materialise()
    for path in tmp_path.rglob("*"):
        if path.is_file():
            text = path.read_text(encoding="utf-8", errors="replace")
            assert "Test Athlete" not in text and "Fakeburg" not in text
