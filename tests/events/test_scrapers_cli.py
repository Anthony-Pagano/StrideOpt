"""CLI tests: MockTransport serves the synthetic fixture; no sockets, no waiting."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import httpx
import pytest

from optimiser.events.scrapers import SOURCES, get_source
from optimiser.events.scrapers.__main__ import main
from optimiser.events.scrapers.zenodo_ironman import ZenodoIronman

FIXTURE = Path(__file__).parent / "fixtures" / "zenodo_ironman_sample.csv"
BODY = FIXTURE.read_bytes()
MD5 = hashlib.md5(BODY).hexdigest()
ROBOTS = "https://zenodo.org/robots.txt"


class Server:
    def __init__(self, file_status: int = 200) -> None:
        self.requested: list[str] = []
        self.file_status = file_status
        self.transport = httpx.MockTransport(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requested.append(url)
        if url == ROBOTS:
            return httpx.Response(404)
        if url == ZenodoIronman.url:
            if self.file_status != 200:
                return httpx.Response(self.file_status)
            return httpx.Response(200, content=BODY, headers={"content-type": "text/csv"})
        return httpx.Response(404)


def run(argv, server=None):
    return main(argv, transport=server.transport if server else None,
                sleep=lambda s: None, md5=MD5)


def fetch_args(tmp_path, *extra):
    return ["fetch", "--source", "zenodo_ironman", "--scraped-dir", str(tmp_path), *extra]


def test_fetch_prints_counts_and_fills_the_cache(tmp_path, capsys):
    server = Server()
    assert run(fetch_args(tmp_path, "--contact", "ops@example.org"), server) == 0
    out = capsys.readouterr().out
    assert json.loads(out)["kept"] == 9
    assert (tmp_path / "zenodo_ironman" / "manifest.json").exists()


def test_fetch_without_a_contact_exits_2(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("STRIDEOPT_CONTACT", raising=False)
    server = Server()
    assert run(fetch_args(tmp_path), server) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert len(captured.err.strip().splitlines()) == 1
    assert server.requested == []


def test_fetch_reads_the_contact_from_the_environment(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("STRIDEOPT_CONTACT", "env@example.org")
    assert run(fetch_args(tmp_path), Server()) == 0
    assert json.loads(capsys.readouterr().out)["kept"] == 9


def test_unknown_source_exits_2(tmp_path, capsys):
    assert run(["fetch", "--source", "nope", "--scraped-dir", str(tmp_path),
                "--contact", "ops@example.org"], Server()) == 2
    err = capsys.readouterr().err
    assert len(err.strip().splitlines()) == 1 and "nope" in err
    with pytest.raises(ValueError):
        get_source("nope", tmp_path)
    assert set(SOURCES) == {"zenodo_ironman", "zenodo_marathons"}


def test_inventory_lists_races_without_any_request(tmp_path, capsys):
    assert run(fetch_args(tmp_path, "--contact", "ops@example.org"), Server()) == 0
    capsys.readouterr()
    idle = Server()
    assert run(["inventory", "--source", "zenodo_ironman", "--scraped-dir", str(tmp_path)],
               idle) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines == sorted(lines)
    assert any(line.startswith("ironman-70-3-testville\t") and
               line.endswith("\tironman_70_3\t2011\t2019\t2\t9") for line in lines)
    assert idle.requested == []


def test_inventory_before_fetch_exits_2(tmp_path, capsys):
    assert run(["inventory", "--source", "zenodo_ironman", "--scraped-dir", str(tmp_path)]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and len(captured.err.strip().splitlines()) == 1


def test_blocked_source_exits_2_with_one_line(tmp_path, capsys):
    assert run(fetch_args(tmp_path, "--contact", "ops@example.org"), Server(403)) == 2
    captured = capsys.readouterr()
    assert len(captured.err.strip().splitlines()) == 1 and "403" in captured.err


@pytest.mark.parametrize("interval", ["0.1", "0", "-5", "nan"])
def test_a_min_interval_below_the_floor_exits_2_before_any_request(interval, tmp_path, capsys):
    server = Server()
    code = run(fetch_args(tmp_path, "--contact", "ops@example.org", "--min-interval", interval),
               server)
    assert code == 2
    captured = capsys.readouterr()
    assert captured.out == "" and len(captured.err.strip().splitlines()) == 1
    assert "at least 2" in captured.err
    assert server.requested == [] and list(tmp_path.iterdir()) == []
