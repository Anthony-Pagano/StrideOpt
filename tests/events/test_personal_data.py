"""No personal identifier from the synthetic source files reaches any output."""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path

import httpx
import pytest

from optimiser.events.scrapers import get_source
from optimiser.events.scrapers.__main__ import main
from personal_cells import CONTACT, IDENTIFIERS

FIXTURES = Path(__file__).parent / "fixtures"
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
        code = main(["fetch", *common, "--contact", CONTACT],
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
    haystacks += [str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*")]
    for ident in [*IDENTIFIERS, CONTACT]:
        assert not any(ident in h for h in haystacks), ident


def test_the_identifier_list_comes_from_the_fixtures():
    assert len(IDENTIFIERS) >= 20
    texts = [(FIXTURES / name).read_text(encoding="utf-8") for name in FILES.values()]
    for ident in IDENTIFIERS:
        assert any(ident in text for text in texts), ident
    for text in texts:
        assert any(ident in text for ident in IDENTIFIERS)
    assert "Test Athlete 22" in IDENTIFIERS and "7770016" in IDENTIFIERS
    assert "Fakeburg" in IDENTIFIERS and "Testland" in IDENTIFIERS
