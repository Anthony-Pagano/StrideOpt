"""Race names and years are shape-checked, so no merged or stray cell can become a race.

Every body here is the synthetic fixture plus hand-written synthetic lines; no sockets.
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path

import httpx
import pytest

from optimiser.events.scrapers.__main__ import main
from optimiser.events.scrapers.base import RowExcluded, parse_year, slugify
from optimiser.events.scrapers.http import FetchError, PoliteClient
from optimiser.events.scrapers.zenodo_ironman import ZenodoIronman, valid_race_name
from optimiser.events.scrapers.zenodo_marathons import ZenodoMarathons

FIXTURES = Path(__file__).parent / "fixtures"
SOURCES = {"zenodo_ironman": ZenodoIronman, "zenodo_marathons": ZenodoMarathons}
FILES = {"zenodo_ironman": "zenodo_ironman_sample.csv",
         "zenodo_marathons": "zenodo_marathons_sample.csv"}
TRI_TAIL = ("99001,2100,240,9600,180,6300,18420,FIN,8880001,8880001,8880001,8880001,8880001,"
            "8880001,0,1.9,90,21.1,113,him")


def body_with(source_id: str, *lines: str, header: tuple[str, str] | None = None) -> bytes:
    text = (FIXTURES / FILES[source_id]).read_text(encoding="utf-8").rstrip("\n") + "\n"
    if header is not None:
        first, rest = text.split("\n", 1)
        text = first.replace(*header) + "\n" + rest
    return (text + "".join(line + "\n" for line in lines)).encode("utf-8")


def serve(source_id: str, body: bytes) -> httpx.MockTransport:
    url = SOURCES[source_id].url

    def handle(request: httpx.Request) -> httpx.Response:
        if str(request.url) == url:
            return httpx.Response(200, content=body, headers={"content-type": "text/csv"})
        return httpx.Response(404)

    return httpx.MockTransport(handle)


def fetch(source_id: str, body: bytes, root: Path) -> int:
    return main(["fetch", "--source", source_id, "--scraped-dir", str(root),
                 "--contact", "ops@example.org"],
                transport=serve(source_id, body), sleep=lambda s: None,
                md5=hashlib.md5(body).hexdigest())


def counts(source_id: str, body: bytes, root: Path) -> dict:
    client = PoliteClient(contact="ops@example.org", transport=serve(source_id, body),
                          sleep=lambda s: None)
    try:
        src = SOURCES[source_id](root, client, md5=hashlib.md5(body).hexdigest())
        return src.materialise()["counts"]
    finally:
        client.close()


def leaks(root: Path, texts: list[str], needles: tuple[str, ...]) -> list[str]:
    """Needles found, case-insensitively and in slug form, in any path, file or text."""
    haystacks = [t.lower() for t in texts]
    for p in root.rglob("*"):
        haystacks.append(str(p.relative_to(root)).lower())
        if p.is_file():
            haystacks.append(p.read_bytes().decode("utf-8", "replace").lower())
    return [n for n in needles for form in {n.lower(), slugify(n)}
            if any(form in h for h in haystacks)]


def fetch_and_inventory(source_id, body, root, caplog, capsys) -> list[str]:
    """Fetch, then list; return every text the two commands printed or logged."""
    with caplog.at_level(logging.DEBUG):
        assert fetch(source_id, body, root) == 0
        assert main(["inventory", "--source", source_id, "--scraped-dir", str(root)]) == 0
    out = capsys.readouterr()
    return [out.out, out.err, caplog.text]


def plain_counts(source_id, tmp_path) -> dict:
    return counts(source_id, body_with(source_id), tmp_path / "plain")


def test_merged_marathon_lines_are_malformed_and_leave_no_trace(tmp_path, caplog, capsys):
    # The unbalanced quote opens the Marathon cell; the next line closes it.
    body = body_with(
        "zenodo_marathons",
        '91,Test Athlete 91,M,30,3:00:00,91,91,91,M,M30,180.0,"Fakeburg,","FB, USA",2018,"Chicago',
        '92,Test Athlete 2,M,34,4:00:00,92,92,92,M,M34,240.0,Fakeburg,FB USA,2018,Chicago"')
    base = plain_counts("zenodo_marathons", tmp_path)
    root = tmp_path / "scraped"
    texts = fetch_and_inventory("zenodo_marathons", body, root, caplog, capsys)
    got = counts("zenodo_marathons", body, root)
    assert got["read"] == base["read"] + 1 and got["kept"] == base["kept"]
    assert got["excluded"]["malformed"] == base["excluded"]["malformed"] + 1
    assert leaks(root, texts, ("Test Athlete 2", "Fakeburg")) == []


def test_merged_ironman_lines_are_malformed_and_leave_no_trace(tmp_path, caplog, capsys):
    # Aggregator name form: the unbalanced quote pulls a bib and a country into event_name.
    body = body_with(
        "zenodo_ironman",
        '7770101,Testland,TL,M30-34,"Ironman 70.3 Testville',
        f'7770102 Testland 2011",{TRI_TAIL},2011,synthetic')
    base = plain_counts("zenodo_ironman", tmp_path)
    root = tmp_path / "scraped"
    texts = fetch_and_inventory("zenodo_ironman", body, root, caplog, capsys)
    got = counts("zenodo_ironman", body, root)
    assert got["read"] == base["read"] + 1 and got["kept"] == base["kept"]
    assert got["excluded"]["malformed"] == base["excluded"]["malformed"] + 1
    assert leaks(root, texts, ("7770102", "Testland")) == []


@pytest.mark.parametrize("source_id, line", [
    ("zenodo_marathons",
     "93,Test Athlete 93,M,31,3:05:30,93,93,93,M,M31,185.5,Fakeburg,FB USA,7770001,Chicago"),
    ("zenodo_ironman", f"7770103,Testland,TL,M30-34,IRONMAN 70.3 Testville,{TRI_TAIL},"
                       "7770001,synthetic"),
])
def test_a_year_that_is_not_a_year_is_malformed(source_id, line, tmp_path, caplog, capsys):
    body = body_with(source_id, line)
    base = plain_counts(source_id, tmp_path)
    root = tmp_path / "scraped"
    texts = fetch_and_inventory(source_id, body, root, caplog, capsys)
    got = counts(source_id, body, root)
    assert got["excluded"]["malformed"] == base["excluded"]["malformed"] + 1
    assert leaks(root, texts, ("7770001",)) == []


@pytest.mark.parametrize("text", ["7770001", "201", "20190", "1969", "2101", "", "NA",
                                  "2019.0", "+2019", "２０１９"])
def test_parse_year_refuses_anything_but_a_plausible_year(text):
    with pytest.raises(RowExcluded) as exc:
        parse_year(text)
    assert exc.value.reason == "malformed"


@pytest.mark.parametrize("text, year", [("2019", 2019), (" 1970 ", 1970), ("2100", 2100)])
def test_parse_year_accepts_four_digit_years(text, year):
    assert parse_year(text) == year


def marathon_record(**over: str) -> dict[str, str]:
    record = {"index": "1", "Name": "Test Athlete 1", "Sex": "M", "Age": "31",
              "Gun Time": "3:05:30", "Place": "1", "Sex Place": "1", "Div Place": "1",
              "Sex1": "M", "Agegroup": "M31", "Time": "185.5", "Country": "Fakeburg,",
              "data": "FB, USA", "Year": "2018", "Marathon": "Chicago"}
    return {**record, **over}


@pytest.mark.parametrize("marathon", ["Test_City", "chicago", "Chicago Marathon", "N YC", "", "Test Athlete 2"])
def test_a_marathon_outside_the_ten_is_malformed(marathon, tmp_path):
    with pytest.raises(RowExcluded) as exc:
        ZenodoMarathons(tmp_path).map_record(marathon_record(Marathon=marathon))
    assert exc.value.reason == "malformed"


def test_each_of_the_ten_marathons_is_accepted(tmp_path):
    ids = set()
    for marathon in ("California_International", "Chicago", "Grandmas", "Honolulu", "Houston",
                     "LA", "MarineCorps", "NYC", "Philadelphia", "Twin_Cities"):
        race, _ = ZenodoMarathons(tmp_path).map_record(marathon_record(Marathon=marathon))
        ids.add(race.race_id)
    assert ids == {"california-international-marathon", "chicago-marathon", "grandmas-marathon",
                   "honolulu-marathon", "houston-marathon", "la-marathon",
                   "marinecorps-marathon", "nyc-marathon", "philadelphia-marathon",
                   "twin-cities-marathon"}


@pytest.mark.parametrize("name", [
    "IRONMAN 70.3 Les Sables d'Olonne - Vendée", "Ironman 70.3 Jönköping",
    "IRONMAN 70.3 Costa Navarino, Peloponnese, Greece", "IRONMAN 70.3 Virginia's Blue Ridge",
    "IRONMAN 70.3 Hradec Králové", "IRONMAN 70.3 Türkiye", "June Ironman 70.3 Eagleman",
    "Aquabike 70.3 Cairns", "IRONMAN 70.3 Cozumel (Day 1)", "IRONMAN 70.3 Testville",
    "IRONMAN 70.3 St. George & Co / Asia-Pacific: Test’s",
])
def test_valid_race_name_accepts_real_name_shapes(name):
    assert valid_race_name(name)


@pytest.mark.parametrize("name", [
    "IRONMAN 70.3 Testville\nTest Athlete 2", "IRONMAN 70.3 " + "Testville " * 8,
    "IRONMAN Testville", "IRONMAN 70.3 Testville Test Athlete 7770001",
    "IRONMAN 70.3 Testville; Fakeburg", 'IRONMAN 70.3 "Testville"', "", "IRONMAN 70.3 Test_ville",
    "IRONMAN 70.3 Testville\tTestland", "IRONMAN 70.3 Testville 2019",
])
def test_valid_race_name_refuses_other_shapes(name):
    assert not valid_race_name(name)


def ironman_record(event_name: str) -> dict[str, str]:
    header = (FIXTURES / FILES["zenodo_ironman"]).read_text(encoding="utf-8").split("\n", 1)[0]
    cells = ["7770104", "Testland", "TL", "M30-34", event_name, *TRI_TAIL.split(","),
             "2011", "synthetic"]
    return dict(zip(header.split(","), cells, strict=True))


def test_an_ironman_name_holding_a_bib_is_malformed(tmp_path):
    with pytest.raises(RowExcluded) as exc:
        ZenodoIronman(tmp_path).map_record(
            ironman_record("Ironman 70.3 Testville 7770104 Testland 2011"))
    assert exc.value.reason == "malformed"
    race, _ = ZenodoIronman(tmp_path).map_record(ironman_record("Ironman 70.3 Testville 2011"))
    assert race.name == "Ironman 70.3 Testville"


def test_an_oversized_field_exits_2_with_one_line_and_no_cache(tmp_path, capsys):
    huge = "Test Athlete " + "x" * 200_000
    body = body_with("zenodo_marathons",
                     f"94,{huge},M,31,3:05:30,94,94,94,M,M31,185.5,Fakeburg,FB USA,2018,Chicago")
    assert fetch("zenodo_marathons", body, tmp_path) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.strip() == "error: zenodo_marathons: the file is not readable as CSV"
    assert list(tmp_path.iterdir()) == []


def test_an_oversized_field_raises_a_fetch_error_without_its_cause(tmp_path):
    body = body_with("zenodo_marathons", "95," + "x" * 200_000 + ",M,31")
    client = PoliteClient(contact="ops@example.org", transport=serve("zenodo_marathons", body),
                          sleep=lambda s: None)
    src = ZenodoMarathons(tmp_path, client, md5=hashlib.md5(body).hexdigest())
    with pytest.raises(FetchError) as exc:
        src.materialise()
    assert exc.value.__cause__ is None and exc.value.__suppress_context__
    assert list(tmp_path.iterdir()) == []
    client.close()


@pytest.mark.parametrize("source_id, header", [
    ("zenodo_marathons", ("Marathon", "Race")),
    ("zenodo_marathons", ("Agegroup", "AgeBand")),
    ("zenodo_ironman", ("event_name", "race_name")),
    ("zenodo_ironman", ("overall_sec", "total_sec")),
])
def test_a_header_missing_a_required_column_is_refused(source_id, header, tmp_path):
    body = body_with(source_id, header=header)
    client = PoliteClient(contact="ops@example.org", transport=serve(source_id, body),
                          sleep=lambda s: None)
    src = SOURCES[source_id](tmp_path, client, md5=hashlib.md5(body).hexdigest())
    with pytest.raises(FetchError) as exc:
        src.materialise()
    client.close()
    assert str(exc.value) == f"{source_id}: the file's header is missing expected columns"
    assert list(tmp_path.iterdir()) == []


def test_required_columns_name_what_map_record_reads():
    assert set(ZenodoMarathons.required_columns) == {
        "Marathon", "Year", "Sex", "Age", "Agegroup", "Time", "Gun Time"}
    assert set(ZenodoIronman.required_columns) == {
        "race_type", "finish_status", "event_name", "race_year", "age_group", "swim_sec",
        "t1_sec", "bike_sec", "t2_sec", "run_sec", "overall_sec"}


def test_the_url_cannot_be_overridden(tmp_path):
    with pytest.raises(TypeError):
        ZenodoMarathons(tmp_path, url="https://zenodo.org/elsewhere")  # type: ignore[call-arg]
