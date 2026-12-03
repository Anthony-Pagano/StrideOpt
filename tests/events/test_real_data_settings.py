"""Race-selection settings: the packaged file and the refusals."""

from __future__ import annotations

import pytest

from optimiser.config.loader import ConfigError
from optimiser.events.scrapers.settings import RaceSelection, load_real_data_settings

HEADER = """\
fetch_min_interval_s: {value: 3.5, status: decision, source: "test"}
ingest_sum_tolerance_s: {value: 7, status: assumption, source: "test"}
report_min_n_quantiles: {value: 25, status: decision, source: "test"}
"""


def race(id="tri-a", event_type="ironman_70_3", source="zenodo_ironman",
         keys='["a-key"]', name="Tri A", location="Somewhere"):
    return (f'{{id: {id}, name: "{name}", event_type: {event_type}, location: "{location}", '
            f'source: {source}, race_keys: {keys}, course_notes: "flat"}}')


def settings_file(tmp_path, *races, header=HEADER):
    body = header + f"races: {{value: [{', '.join(races)}], status: decision, source: test}}\n"
    path = tmp_path / "settings.yaml"
    path.write_text(body)
    return path


def test_packaged_settings_load():
    s = load_real_data_settings()
    assert (s.fetch_min_interval_s, s.sum_tolerance_s, s.report_min_n_quantiles) == (2.0, 5, 30)


def test_races_parse_into_selections(tmp_path):
    s = load_real_data_settings(settings_file(
        tmp_path, race(),
        race(id="mar-b", event_type="marathon", source="zenodo_marathons",
             keys='["x", "y"]')))
    assert (s.fetch_min_interval_s, s.sum_tolerance_s, s.report_min_n_quantiles) == (3.5, 7, 25)
    assert s.races[0] == RaceSelection(
        id="tri-a", name="Tri A", event_type="ironman_70_3", location="Somewhere",
        source="zenodo_ironman", race_keys=("a-key",), course_notes="flat")
    assert s.races[1].race_keys == ("x", "y")


@pytest.mark.parametrize("races, needle", [
    ([race(), race()], "duplicate"),
    ([race(id="Bad_Id!")], "slug"),
    ([race(event_type="curling")], "curling"),
    ([race(source="nowhere")], "nowhere"),
    ([race(keys="[]")], "race_keys"),
    ([race(), race(id="tri-b")], "a-key"),
    ([race(id="marathon", event_type="marathon", source="zenodo_marathons")],
     "race 'marathon': the id is reserved for the generic race of that distance"),
    ([race(id="10k")], "race '10k': the id is reserved for the generic race"),
])
def test_invalid_settings_are_refused_naming_the_problem(tmp_path, races, needle):
    with pytest.raises(ConfigError, match=needle):
        load_real_data_settings(settings_file(tmp_path, *races))


@pytest.mark.parametrize("value", ["9", "0", "-30", "30.5", "10.0", '"30"', "true", "null"])
def test_report_min_n_quantiles_must_be_an_integer_of_at_least_10(tmp_path, value):
    header = HEADER.replace("{value: 25,", f"{{value: {value},")
    with pytest.raises(ConfigError, match="report_min_n_quantiles"):
        load_real_data_settings(settings_file(tmp_path, race(), header=header))


def test_report_min_n_quantiles_of_10_is_accepted(tmp_path):
    header = HEADER.replace("{value: 25,", "{value: 10,")
    assert load_real_data_settings(
        settings_file(tmp_path, race(), header=header)).report_min_n_quantiles == 10


def test_report_min_n_quantiles_is_required(tmp_path):
    header = "".join(line + "\n" for line in HEADER.splitlines()
                     if not line.startswith("report_min_n_quantiles"))
    with pytest.raises(ConfigError, match="report_min_n_quantiles"):
        load_real_data_settings(settings_file(tmp_path, race(), header=header))


@pytest.mark.parametrize("value", ["1.5", "0", "-1", ".nan", '"fast"'])
def test_fetch_min_interval_below_the_floor_is_refused(tmp_path, value):
    header = HEADER.replace("{value: 3.5,", f"{{value: {value},")
    with pytest.raises(ConfigError, match="fetch_min_interval_s"):
        load_real_data_settings(settings_file(tmp_path, race(), header=header))
