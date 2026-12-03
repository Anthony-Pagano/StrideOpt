import json
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from cli.main import main
from optimiser.events.db import Event, open_db, upsert_event

def test_build_fixture_creates_the_database(tmp_path, capsys):
    db = tmp_path / "events.sqlite"
    assert main(["events", "build-fixture", "--db", str(db)]) == 0
    assert db.exists() and json.loads(capsys.readouterr().out)["distributions_written"] == 396

def test_build_fixture_unwritable_path_exits_2(tmp_path, capsys):
    assert main(["events", "build-fixture", "--db", str(tmp_path / "missing_dir" / "events.sqlite")]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and len(captured.err.strip().splitlines()) == 1

def test_build_fixture_refusal_is_a_one_line_error(tmp_path, capsys):
    db = tmp_path / "events.sqlite"
    with Session(open_db(db)) as s:          # as a database from before the ids were reserved may hold
        s.add(Event(id="10k", name="Old Race", event_type="marathon"))
        s.commit()
    assert main(["events", "build-fixture", "--db", str(db)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("optimiser: error: cannot build the fixture in ")
    assert "the id '10k' is reserved for the generic race" in captured.err
    assert len(captured.err.strip().splitlines()) == 1
    with Session(open_db(db, create=False)) as s:   # nothing was written
        assert [e.id for e in s.query(Event)] == ["10k"]

EXAMPLE = Path(__file__).parents[2] / "cli" / "examples" / "profile_703.json"

@pytest.fixture(scope="module")
def db(tmp_path_factory):
    path = tmp_path_factory.mktemp("cli") / "events.sqlite"
    assert main(["events", "build-fixture", "--db", str(path)]) == 0
    return str(path)

def check(capsys, *argv):
    capsys.readouterr()
    code = main(["profile", "check", *argv])
    return code, capsys.readouterr()

def edited(tmp_path, **changes):
    path = tmp_path / "profile.json"
    path.write_text(json.dumps(json.loads(EXAMPLE.read_text()) | changes))
    return str(path)

def test_profile_check_prints_the_prepared_inputs(db, capsys):
    code, io = check(capsys, "--profile", str(EXAMPLE), "--db", db)
    out = json.loads(io.out)
    assert code == 0
    assert out["event"] == {"id": "synthetic-703", "event_type": "ironman_70_3"}
    assert out["distributions"]["source"] == "synthetic fixture — not real data"
    assert out["block"] == {"start_date": "2027-01-04", "race_date": "2027-04-25", "num_days": 111, "ceiling_minutes": 600}
    assert [b["sport"] for b in out["baseline"]] == ["swim", "bike", "run"]
    assert out["anchors"]["ftp_watts"] == 250 and out["workouts_in_scope"] == 41 and out["goal_seconds"] == 18000
    assert list(out["baseline"][0]) == ["sport", "z", "split_seconds", "extrapolated", "clamped", "benchmark_split_seconds",
                                        "potential_z", "potential_split_seconds", "deficit_z", "carryover_z"]
    for b in out["baseline"]:          # the example athlete trains below the 70.3 reference volume
        assert b["z"] == pytest.approx(b["potential_z"] - b["deficit_z"] - b["carryover_z"])
        assert b["deficit_z"] > 0 and b["split_seconds"] > b["potential_split_seconds"]

def test_profile_check_flags_extrapolated_sports(db, capsys, tmp_path):
    path = edited(tmp_path, benchmarks={"run": {"five_k_seconds": 1320}})
    code, io = check(capsys, "--profile", path, "--db", db)
    assert code == 0
    assert [b["extrapolated"] for b in json.loads(io.out)["baseline"]] == [True, True, False]

@pytest.mark.parametrize("changes, word", [
    ({"goal_event_id": "nope"}, "nope"),
    ({"race_date": "2026-01-01"}, "race_date"),
    ({"benchmarks": {}}, "benchmark"),
])
def test_profile_check_errors_exit_2(db, capsys, tmp_path, changes, word):
    code, io = check(capsys, "--profile", edited(tmp_path, **changes), "--db", db)
    assert code == 2 and io.out == "" and word in io.err and len(io.err.strip().splitlines()) == 1

def test_profile_check_missing_files_exit_2(db, capsys, tmp_path):
    for argv in (["--profile", str(tmp_path / "none.json"), "--db", db],
                 ["--profile", str(EXAMPLE), "--db", str(tmp_path / "none.sqlite")]):
        code, io = check(capsys, *argv)
        assert code == 2 and io.out == "" and len(io.err.strip().splitlines()) == 1

def test_db_file_that_is_not_sqlite_exits_2(capsys, tmp_path):
    bogus = tmp_path / "events.sqlite"
    bogus.write_text("this is not a database, just a text file that is long enough to fail the header check\n" * 20)
    for argv in (["profile", "check", "--profile", str(EXAMPLE), "--db", str(bogus)],
                 ["events", "build-fixture", "--db", str(bogus)]):
        capsys.readouterr()
        assert main(argv) == 2
        io = capsys.readouterr()
        assert io.out == "" and len(io.err.strip().splitlines()) == 1
    assert bogus.read_text().startswith("this is not a database")

def test_profile_check_on_an_empty_file_exits_2_and_leaves_it_untouched(capsys, tmp_path):
    empty = tmp_path / "events.sqlite"
    empty.write_bytes(b"")
    code, io = check(capsys, "--profile", str(EXAMPLE), "--db", str(empty))
    assert code == 2 and io.out == "" and len(io.err.strip().splitlines()) == 1
    assert empty.stat().st_size == 0

def test_profile_check_on_an_event_without_distributions_exits_2(capsys, tmp_path):
    path = tmp_path / "events.sqlite"
    engine = open_db(path)
    with Session(engine) as s:
        upsert_event(s, id="synthetic-703", name="x", event_type="ironman_70_3")
        s.commit()
    engine.dispose()
    code, io = check(capsys, "--profile", str(EXAMPLE), "--db", str(path))
    assert code == 2 and io.out == "" and len(io.err.strip().splitlines()) == 1
    assert "synthetic-703" in io.err and "30-34" in io.err
