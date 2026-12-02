"""No personal identifier from the synthetic source files reaches any output."""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path

import httpx
import pytest

from optimiser.events.scrapers import get_source
from optimiser.events.scrapers.__main__ import main

FIXTURES = Path(__file__).parent / "fixtures"
IDENTIFIERS = ["Test Athlete", "Athlete 1", "Fakeburg", "FB, USA", "Testland", "7770001",
               "7770016", "8880001"]
FILES = {"zenodo_ironman": "zenodo_ironman_sample.csv",
         "zenodo_marathons": "zenodo_marathons_sample.csv"}


@pytest.mark.parametrize("source_id", ["zenodo_ironman", "zenodo_marathons"])
def test_no_identifier_reaches_rows_cache_logs_or_output(source_id, tmp_path, caplog, capsys):
    body = (FIXTURES / FILES[source_id]).read_bytes()
    md5 = hashlib.md5(body).hexdigest()
    url = get_source(source_id, tmp_path).url

    def handle(request: httpx.Request) -> httpx.Response:
        if str(request.url) == url:
            return httpx.Response(200, content=body, headers={"content-type": "text/csv"})
        return httpx.Response(404)

    common = ["--source", source_id, "--scraped-dir", str(tmp_path)]
    with caplog.at_level(logging.DEBUG):
        code = main(["fetch", *common, "--contact", "ops@example.org"],
                    transport=httpx.MockTransport(handle), sleep=lambda s: None, md5=md5)
        assert code == 0
        assert main(["inventory", *common]) == 0
        source = get_source(source_id, tmp_path, md5=md5)
        rows = [repr(row) for race in source.list_races() for row in source.fetch_results(race)]
    assert rows
    captured = capsys.readouterr()
    haystacks = [*rows, caplog.text, captured.out, captured.err]
    haystacks += [p.read_bytes().decode("utf-8", "replace")
                  for p in tmp_path.rglob("*") if p.is_file()]
    for ident in IDENTIFIERS:
        assert not any(ident in h for h in haystacks), ident


def test_the_fixtures_do_contain_the_identifiers():
    for name in FILES.values():
        text = (FIXTURES / name).read_text(encoding="utf-8")
        assert any(ident in text for ident in IDENTIFIERS), name
