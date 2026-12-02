"""ZenodoIronman tests: the fixture is synthetic; no sockets, no real waiting."""

from __future__ import annotations

import csv
import hashlib
import logging
from pathlib import Path

import httpx
import pytest

from optimiser.events.scrapers.base import ResultRow, RowExcluded
from optimiser.events.scrapers.http import FetchError, PoliteClient
from optimiser.events.scrapers.zenodo import ChecksumMismatch
from optimiser.events.scrapers.zenodo_ironman import ZenodoIronman, race_key

FIXTURE = Path(__file__).parent / "fixtures" / "zenodo_ironman_sample.csv"
RACE = "ironman-70-3-testville"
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
        if url == ZenodoIronman.url:
            if self.broken:
                return httpx.Response(200, stream=_BrokenBody(self.body),
                                      headers={"content-type": "text/csv"})
            return httpx.Response(200, content=self.body, headers={"content-type": "text/csv"})
        return httpx.Response(404)

    def source(self, root: Path, md5: str | None = None) -> ZenodoIronman:
        return ZenodoIronman(root, self.client, md5=md5 or self.md5)


@pytest.fixture
def body() -> bytes:
    return FIXTURE.read_bytes()


@pytest.fixture
def rig(body) -> Rig:
    return Rig(body)


def records() -> list[dict[str, str]]:
    with FIXTURE.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_race_key_handles_both_name_forms():
    assert race_key("2019 IRONMAN 70.3 Testville: Triathlon") == (RACE, "IRONMAN 70.3 Testville")
    assert race_key("Ironman 70.3 Testville 2011") == (RACE, "Ironman 70.3 Testville")


def test_race_key_rejects_other_subevents():
    with pytest.raises(RowExcluded) as exc:
        race_key("2019 IRONMAN 70.3 Testville: Relay")
    assert exc.value.reason == "other_subevent"


def test_finisher_row_maps_to_a_result_row(tmp_path):
    race, row = ZenodoIronman(tmp_path).map_record(records()[0])
    assert race.race_id == RACE and race.year == 2019 and race.event_type == "ironman_70_3"
    assert row == ResultRow(
        RACE, 2019, "M", "30-34", 2100, 240, 9600, 180, 6300, 18420, "finisher")


def test_zero_and_blank_splits_become_missing(tmp_path):
    src = ZenodoIronman(tmp_path)
    _, five = src.map_record(records()[4])
    assert five.t1_s is None and five.t2_s is None
    _, six = src.map_record(records()[5])
    assert six.swim_s is None


def test_non_finishers_keep_status_and_lose_times(tmp_path):
    src = ZenodoIronman(tmp_path)
    for idx, status in ((6, "dnf"), (7, "dsq")):
        _, row = src.map_record(records()[idx])
        assert row.status == status
        assert (row.swim_s, row.t1_s, row.bike_s, row.t2_s, row.run_s, row.total_s) == (None,) * 6


def test_over_seventy_goes_to_the_open_group(tmp_path):
    _, row = ZenodoIronman(tmp_path).map_record(records()[13])
    assert row.age_group == "70+"


def test_manifest_counts(rig, tmp_path):
    m = rig.source(tmp_path).materialise()
    assert m["counts"] == {"read": 16, "kept": 9, "excluded": {
        "did_not_start": 1, "professional": 1, "relay_or_team": 1, "other_subevent": 1,
        "other_race_type": 1, "unknown_status": 1, "malformed": 1}}
    assert m["source_id"] == "zenodo_ironman" and m["md5"] == rig.md5
    assert m["url"] == ZenodoIronman.url and m["attribution"] == ZenodoIronman.attribution


def test_races_are_split_by_year(rig, tmp_path):
    races = rig.source(tmp_path).list_races()
    assert {r.race_id for r in races} == {RACE}
    assert [r.year for r in races] == [2011, 2019]
    assert {r.event_type for r in races} == {"ironman_70_3"}


def test_fetch_results_reads_one_race_year(rig, tmp_path):
    src = rig.source(tmp_path)
    by_year = {r.year: r for r in src.list_races()}
    assert len(list(src.fetch_results(by_year[2011]))) == 1
    assert len(list(src.fetch_results(by_year[2019]))) == 8


def test_second_run_makes_no_request(rig, tmp_path):
    src = rig.source(tmp_path)
    src.materialise()
    seen = list(rig.requested)
    assert rig.source(tmp_path).materialise()["counts"]["kept"] == 9
    assert rig.requested == seen


def test_checksum_mismatch_leaves_no_cache(rig, tmp_path):
    bad = "0" * 32
    with pytest.raises(ChecksumMismatch) as exc:
        rig.source(tmp_path, md5=bad).materialise()
    assert bad in str(exc.value) and rig.md5 in str(exc.value)
    assert list(tmp_path.iterdir()) == []


def test_dropped_connection_leaves_no_cache(body, tmp_path):
    with pytest.raises(FetchError):
        Rig(body, broken=True).source(tmp_path).materialise()
    assert list(tmp_path.iterdir()) == []
    good = Rig(body)
    assert good.source(tmp_path).materialise()["counts"]["kept"] == 9


def test_no_cache_and_no_client_is_a_clear_error(tmp_path):
    with pytest.raises(FetchError, match="zenodo_ironman"):
        ZenodoIronman(tmp_path).materialise()


def test_byte_order_mark_and_crlf_are_accepted(body, tmp_path):
    text = body.decode("utf-8").replace("\n", "\r\n")
    rig = Rig(b"\xef\xbb\xbf" + text.encode("utf-8"))
    m = rig.source(tmp_path).materialise()
    assert m["counts"]["kept"] == 9 and m["counts"]["read"] == 16


def test_one_log_line_with_counts_only(rig, tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    rig.source(tmp_path).materialise()
    ours = [r for r in caplog.records if r.name == "optimiser.events.scrapers"]
    assert len(ours) == 1
    assert "kept=9" in ours[0].getMessage()
    for secret in ("7770001", "Testland", "8880001"):
        assert secret not in caplog.text
