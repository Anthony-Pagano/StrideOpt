import pytest
from optimiser.events.types import AGE_GROUPS, Stratum, event_type

def test_triathlon_type():
    t = event_type("ironman_70_3")
    assert t.sports == ("swim", "bike", "run")
    assert t.segments == ("swim", "t1", "bike", "t2", "run", "total")
    assert (t.distance_m["swim"], t.distance_m["bike"], t.distance_m["run"]) == (1900, 90000, 21097.5)
    assert t.segment_for("bike") == "bike" and t.transition_segments == ("t1", "t2")

def test_single_sport_type_uses_total():
    t = event_type("marathon")
    assert t.sports == ("run",) and t.segments == ("total",)
    assert t.segment_for("run") == "total" and t.transition_segments == ()

def test_segment_for_a_sport_the_event_does_not_have_is_an_error():
    with pytest.raises(ValueError, match="bike.*marathon"):
        event_type("marathon").segment_for("bike")

def test_unknown_type_lists_known_names():
    with pytest.raises(ValueError, match="marathon"):
        event_type("ultra")

def test_stratum_validates_its_fields():
    assert Stratum("F", "70+").age_group == "70+" and len(AGE_GROUPS) == 11
    with pytest.raises(ValueError, match="gender"):
        Stratum("X", "30-34")
    with pytest.raises(ValueError, match="age_group"):
        Stratum("M", "12-17")

def test_display_names():
    assert [event_type(n).display_name for n in ("ironman_70_3", "marathon", "half_marathon", "10k")] == \
        ["70.3 triathlon", "Marathon", "Half marathon", "10 km"]
