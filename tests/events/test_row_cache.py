import csv
from pathlib import Path

from optimiser.events.ingest import NORMALISED_COLUMNS
from optimiser.events.scrapers.base import RaceRef, ResultRow
from optimiser.events.scrapers.cache import RowCache, RowCacheWriter

U, M = "https://zenodo.org/records/1/files/a.csv", "abc123"


def _race(rid="race-a", year=2019, name="Race A"):
    return RaceRef(race_id=rid, name=name, event_type="70.3", year=year, url=U)


def _row(rid="race-a", year=2019, total=17000):
    return ResultRow(rid, year, "F", "30-34", 2100, 120, 9000, 90, 6000, total, "finisher")


def test_rows_round_trip_by_race_and_year(tmp_path):
    w = RowCacheWriter(tmp_path, "src")
    rows = [_row(total=17000 + i) for i in range(3)]
    for r in rows:
        w.add(_race(), r)
    w.add(_race(year=2020), _row(year=2020))
    w.commit({"url": U, "md5": M})
    cache = RowCache(tmp_path, "src")
    assert list(cache.rows("race-a", 2019)) == rows
    assert len(list(cache.rows("race-a", 2020))) == 1


def test_manifest_lists_races_with_row_counts(tmp_path):
    w = RowCacheWriter(tmp_path, "src")
    for _ in range(4):
        w.add(_race(), _row())
    w.add(_race("race-b", 2018, "Race B"), _row("race-b", 2018))
    written = w.commit({"url": U, "md5": M})
    assert RowCache(tmp_path, "src").manifest() == written
    assert written["races"] == [
        {"race_id": "race-a", "name": "Race A", "event_type": "70.3", "year": 2019, "url": U, "rows": 4},
        {"race_id": "race-b", "name": "Race B", "event_type": "70.3", "year": 2018, "url": U, "rows": 1},
    ]
    assert [(r.race_id, r.year) for r in RowCache(tmp_path, "src").races()] == [("race-a", 2019), ("race-b", 2018)]


def test_is_complete_needs_matching_url_and_md5(tmp_path):
    cache = RowCache(tmp_path, "src")
    assert not cache.is_complete(U, M)
    w = RowCacheWriter(tmp_path, "src")
    w.add(_race(), _row())
    w.commit({"url": U, "md5": M})
    assert cache.is_complete(U, M)
    assert not cache.is_complete(U, "other")
    assert not cache.is_complete("https://zenodo.org/other", M)


def test_is_complete_needs_a_matching_parser_version(tmp_path):
    cache = RowCache(tmp_path, "src")
    w = RowCacheWriter(tmp_path, "src")
    w.add(_race(), _row())
    w.commit({"url": U, "md5": M})  # no parser_version: written by version 1
    assert cache.is_complete(U, M) and cache.is_complete(U, M, parser_version=1)
    assert not cache.is_complete(U, M, parser_version=2)
    w = RowCacheWriter(tmp_path, "src")
    w.add(_race(), _row())
    w.commit({"url": U, "md5": M, "parser_version": 2})
    assert cache.is_complete(U, M, parser_version=2)
    assert not cache.is_complete(U, M)


def test_abort_leaves_nothing_on_disk(tmp_path):
    w = RowCacheWriter(tmp_path, "src")
    w.add(_race(), _row())
    w.abort()
    assert list(tmp_path.iterdir()) == []


def test_reader_sees_nothing_before_commit(tmp_path):
    w = RowCacheWriter(tmp_path, "src")
    w.add(_race(), _row())
    cache = RowCache(tmp_path, "src")
    assert cache.manifest() is None
    assert cache.races() == []


def test_commit_replaces_an_older_cache(tmp_path):
    w = RowCacheWriter(tmp_path, "src")
    w.add(_race("old-race"), _row("old-race"))
    w.commit({"url": U, "md5": "old"})
    w = RowCacheWriter(tmp_path, "src")
    w.add(_race("new-race"), _row("new-race"))
    w.commit({"url": U, "md5": M})
    cache = RowCache(tmp_path, "src")
    assert [r.race_id for r in cache.races()] == ["new-race"]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["src"]


def test_a_new_writer_removes_a_stale_partial_directory(tmp_path):
    stale = tmp_path / "src.partial"
    stale.mkdir()
    (stale / "junk").write_text("x")
    RowCacheWriter(tmp_path, "src")
    assert not (stale / "junk").exists()


def test_many_race_years_and_buffer_flushes(tmp_path):
    w = RowCacheWriter(tmp_path, "src")
    for i in range(20):
        for n in range(300):
            rid, year = f"race-{n:03d}", 2000 + n % 20
            w.add(_race(rid, year), _row(rid, year, total=10000 + i))
    big = [_row("big", 2022, total=10000 + i) for i in range(5000)]
    for r in big:
        w.add(_race("big", 2022), r)
    w.commit({"url": U, "md5": M})
    cache = RowCache(tmp_path, "src")
    assert len(cache.races()) == 301
    assert list(cache.rows("big", 2022)) == big
    assert [r.total_s for r in cache.rows("race-007", 2007)] == [10000 + i for i in range(20)]


def test_total_buffered_rows_stay_below_the_global_cap(tmp_path, monkeypatch):
    from optimiser.events.scrapers import cache as cache_mod
    monkeypatch.setattr(cache_mod, "MAX_BUFFERED_ROWS", 100)
    w = RowCacheWriter(tmp_path, "src")
    for n in range(1000):
        rid = f"race-{n:04d}"
        for i in range(3):
            w.add(_race(rid), _row(rid, total=10000 + i))
            assert w.buffered_rows < 100
    w.commit({"url": U, "md5": M})
    cache = RowCache(tmp_path, "src")
    assert len(cache.races()) == 1000
    for r in cache.races():
        assert [x.total_s for x in cache.rows(r.race_id, r.year)] == [10000, 10001, 10002]


def test_cache_files_have_exactly_the_normalised_header(tmp_path):
    w = RowCacheWriter(tmp_path, "src")
    w.add(_race(), _row())
    w.commit({"url": U, "md5": M})
    path = Path(tmp_path / "src" / "rows" / "race-a" / "2019.csv")
    with path.open(newline="") as f:
        assert next(csv.reader(f)) == list(NORMALISED_COLUMNS)
