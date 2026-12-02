import json
from cli.main import main

def test_build_fixture_creates_the_database(tmp_path, capsys):
    db = tmp_path / "events.sqlite"
    assert main(["events", "build-fixture", "--db", str(db)]) == 0
    assert db.exists() and json.loads(capsys.readouterr().out)["distributions_written"] == 308

def test_build_fixture_unwritable_path_exits_2(tmp_path, capsys):
    assert main(["events", "build-fixture", "--db", str(tmp_path / "missing_dir" / "events.sqlite")]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and len(captured.err.strip().splitlines()) == 1
