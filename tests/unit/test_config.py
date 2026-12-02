import pytest
from optimiser.config.loader import ConfigError, load_config

def test_default_config_loads_values():
    cfg = load_config()
    assert cfg.value("bike_ftp_from_20min_factor") == 0.95
    assert cfg.value("events_min_n") == 200
    assert cfg.value("events_min_n_pooled") == 30
    assert cfg.value("run_race_fraction_of_threshold_speed")["marathon"] == 0.90
    assert cfg.value("ingest_segment_bounds_s")["10k"]["total"] == [1500, 10800]

def test_every_default_param_has_status_and_source():
    for p in load_config().provenance():
        assert p.status in ("decision", "assumption", "evidence"), p.name
        assert p.source.strip(), p.name

def test_param_metadata_and_sorted_provenance():
    cfg = load_config()
    assert cfg.param("missing_benchmark_z_penalty").status == "assumption"
    names = [p.name for p in cfg.provenance()]
    assert names == sorted(names) and len(names) == 12

def test_unknown_name_raises_config_error_naming_it():
    with pytest.raises(ConfigError, match="no_such_param"):
        load_config().value("no_such_param")

@pytest.mark.parametrize("text", [
    "x:\n  value: 1\n  source: s\n",                             # status missing
    "x:\n  value: 1\n  status: guess\n  source: s\n",            # status not allowed
    "x:\n  value: 1\n  status: assumption\n  source: ''\n",      # empty source
    "x:\n  value: 1\n  status: assumption\n  source: s\n  note: n\n",   # extra key
    "x: 3\n",                                                     # entry is not a mapping
])
def test_invalid_entry_is_rejected_naming_the_parameter(tmp_path, text):
    path = tmp_path / "bad.yaml"
    path.write_text(text)
    with pytest.raises(ConfigError, match="x"):
        load_config(path)

def test_top_level_must_be_a_mapping(tmp_path):
    path = tmp_path / "bad.yaml"
    path.write_text("- 1\n- 2\n")
    with pytest.raises(ConfigError):
        load_config(path)
