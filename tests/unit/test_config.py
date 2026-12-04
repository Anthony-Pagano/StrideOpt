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
    assert names == sorted(names) and len(names) == 42      # 34 before the week rules, 29 before the acute:chronic limit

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

def test_model_parameters_are_present():
    cfg = load_config()
    assert cfg.value("fitness_tau_days") == {"swim": 42, "bike": 42, "run": 42}
    assert cfg.value("diminishing_returns")["family"] == "exponential"
    assert cfg.value("transfer")["bike"]["run"] == 0.25
    assert cfg.param("eps_fatigue_boxes").status == "decision"

def test_value_returns_a_copy():
    cfg = load_config()
    cfg.value("transfer")["bike"]["run"] = 99
    assert cfg.value("transfer")["bike"]["run"] == 0.25

def test_with_values_overrides_and_keeps_provenance():
    cfg = load_config()
    changed = cfg.with_values({"fatigue_fitness_relief": 0.0})
    assert (changed.value("fatigue_fitness_relief"), cfg.value("fatigue_fitness_relief")) == (0.0, 0.3)
    assert changed.param("fatigue_fitness_relief").source == cfg.param("fatigue_fitness_relief").source
    assert len(changed.provenance()) == 42
    with pytest.raises(ConfigError, match="no_such_param"):
        cfg.with_values({"no_such_param": 1})

@pytest.mark.parametrize("text, key", [
    ("x:\n  value: 1\n  status: assumption\n  source: s\nx:\n  value: 2\n  status: assumption\n  source: s\n", "x"),
    ("x:\n  value: {a: 1, a: 2}\n  status: assumption\n  source: s\n", "a"),
])
def test_duplicate_keys_are_rejected(tmp_path, text, key):
    path = tmp_path / "dup.yaml"
    path.write_text(text)
    with pytest.raises(ConfigError, match=key):
        load_config(path)
