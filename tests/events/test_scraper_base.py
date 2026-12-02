import dataclasses

import pytest

from optimiser.events.ingest import NORMALISED_COLUMNS
from optimiser.events.scrapers.base import (
    ResultRow, RowExcluded, age_group_for, parse_division, parse_time_s, slugify,
)

_OK = dict(event_id="r1", year=2019, gender="F", age_group="30-34", swim_s=None,
           t1_s=None, bike_s=None, t2_s=None, run_s=None, total_s=None, status="finisher")


def test_result_row_fields_are_exactly_the_normalised_columns():
    assert tuple(f.name for f in dataclasses.fields(ResultRow)) == NORMALISED_COLUMNS


def test_cells_round_trip():
    row = ResultRow("r1", 2019, "F", "30-34", 2100, None, 9000, 150, 6000, 17500, "finisher")
    assert row.cells() == ["r1", "2019", "F", "30-34", "2100", "", "9000", "150", "6000", "17500", "finisher"]
    assert ResultRow.from_cells(row.cells()) == row


@pytest.mark.parametrize("kw", [{"gender": "X"}, {"age_group": "12-17"}, {"status": "dns"}, {"event_id": "Jane Doe"}])
def test_result_row_rejects_values_outside_the_contract(kw):
    with pytest.raises(ValueError):
        ResultRow(**{**_OK, **kw})


@pytest.mark.parametrize("text,expected", [
    ("1:02:03", 3723), ("62:03", 3723), ("3723", 3723), ("3723.4", 3723), (" 1:02:03 ", 3723),
    ("", None), ("0", None), ("0:00:00", None), ("--", None), ("DNF", None), ("-5", None),
    ("1:75:00", None), ("1:02:99", None)])
def test_parse_time_s(text, expected):
    assert parse_time_s(text) == expected


@pytest.mark.parametrize("age,group", [(18, "18-24"), (24, "18-24"), (25, "25-29"), (69, "65-69"), (70, "70+"), (95, "70+")])
def test_age_group_for(age, group):
    assert age_group_for(age) == group


def test_age_group_for_under_18_is_excluded():
    with pytest.raises(RowExcluded) as e:
        age_group_for(17)
    assert e.value.reason == "under_18"


@pytest.mark.parametrize("code,expected", [
    ("M45-49", ("M", "45-49")), ("F18-24", ("F", "18-24")), ("M70-74", ("M", "70+")),
    ("M75-79", ("M", "70+")), ("F80+", ("F", "70+")), (" m45-49 ", ("M", "45-49"))])
def test_parse_division(code, expected):
    assert parse_division(code) == expected


@pytest.mark.parametrize("code,reason", [
    ("MPRO", "professional"), ("FPRO", "professional"), ("PRO", "professional"),
    ("MRELAY", "relay_or_team"), ("TEAM", "relay_or_team"), ("M16-17", "under_18"),
    ("", "no_stratum"), ("PC", "no_stratum"), ("X30-34", "no_stratum"), ("M30-39", "no_stratum")])
def test_parse_division_exclusions(code, reason):
    with pytest.raises(RowExcluded) as e:
        parse_division(code)
    assert e.value.reason == reason


def test_slugify():
    assert slugify("IRONMAN 70.3 St. Croix") == "ironman-70-3-st-croix"
    assert len(slugify("x" * 200)) == 64
    with pytest.raises(RowExcluded) as e:
        slugify("!!!")
    assert e.value.reason == "malformed"
