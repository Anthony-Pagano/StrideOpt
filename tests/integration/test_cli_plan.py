import csv, json, pytest
from pathlib import Path
from cli.main import main
from physio_fixtures import fixture_db_path

EXAMPLE = Path(__file__).parents[2] / "cli" / "examples" / "profile_703_3weeks.json"
DB = str(fixture_db_path())

def short(tmp_path, **changes):
    """A 5-day block (Mon–Fri) so the search takes a moment, not minutes."""
    data = json.loads(EXAMPLE.read_text()) | {"block_start_date": "2027-04-19", "race_date": "2027-04-24"} | changes
    path = tmp_path / "profile.json"
    path.write_text(json.dumps(data))
    return str(path)

def run(capsys, *argv):
    capsys.readouterr()
    code = main(["plan", *argv])
    return code, capsys.readouterr()

def test_example_profile_is_a_twenty_day_block():
    data = json.loads(EXAMPLE.read_text())
    assert (data["block_start_date"], data["race_date"]) == ("2027-04-05", "2027-04-25")

def test_plan_prints_a_plan(capsys, tmp_path):
    code, io = run(capsys, "--profile", short(tmp_path), "--db", DB, "--eps-scale", "2")
    out = json.loads(io.out)
    assert code == 0 and io.err == ""
    assert [d["date"] for d in out["days"]] == ["2027-04-19", "2027-04-20", "2027-04-21", "2027-04-22", "2027-04-23"]
    assert set(out) == {"qualified", "predicted_finish_seconds", "goal_seconds", "miss_seconds", "baseline_finish_seconds",
                        "predicted_splits", "total_fatigue_cost", "days", "weekly_summary", "model_provenance", "search_meta",
                        "field"}
    assert out["field"] == {"source": "synthetic fixture — not real data", "synthetic": True, "pooled": False,
                            "races": 1, "years": "2025"}
    assert out["search_meta"]["mode"] == "eps" and out["search_meta"]["eps_scale"] == 2.0
    assert out["model_provenance"][-1]["parameter"] == "catalogue"
    assert sum(out["predicted_splits"].values()) == pytest.approx(out["predicted_finish_seconds"])

def test_plan_writes_json_and_csv(capsys, tmp_path):
    profile = short(tmp_path)
    as_json, as_csv = tmp_path / "plan.json", tmp_path / "plan.csv"
    assert run(capsys, "--profile", profile, "--db", DB, "--eps-scale", "2", "--out", str(as_json))[0] == 0
    code, io = run(capsys, "--profile", profile, "--db", DB, "--eps-scale", "2", "--out", str(as_csv))
    assert code == 0 and io.out == ""
    days = json.loads(as_json.read_text())["days"]
    with as_csv.open() as handle:
        rows = list(csv.DictReader(handle))
    assert list(rows[0]) == ["date", "workout_id", "name", "sport", "duration_min"]
    assert [(r["date"], r["workout_id"]) for r in rows] == [(d["date"], d["workout_id"]) for d in days]

def test_progress_goes_to_stderr(capsys, tmp_path):
    code, io = run(capsys, "--profile", short(tmp_path), "--db", DB, "--eps-scale", "2", "--progress")
    assert code == 0 and io.err.strip().splitlines()[-1] == "planning 100%"
    json.loads(io.out)

def test_no_schedule_found_exits_2(capsys, tmp_path):
    # a full week (Mon–Sun) with a 6-minute weekly ceiling: no session fits, but the week needs one
    path = short(tmp_path, block_start_date="2027-04-12", race_date="2027-04-19", weekly_hours_ceiling=0.1)
    code, io = run(capsys, "--profile", path, "--db", DB, "--eps-scale", "2")
    assert code == 2 and io.out == "" and io.err.startswith("optimiser: error: no schedule found")
    assert len(io.err.strip().splitlines()) == 1

@pytest.mark.parametrize("extra", [["--out", "plan.txt"], ["--eps-scale", "0"], ["--mode", "exact", "--eps-scale", "2"]])
def test_bad_flags_exit_2(capsys, tmp_path, extra):
    code, io = run(capsys, "--profile", short(tmp_path), "--db", DB, *extra)
    assert code == 2 and io.out == "" and len(io.err.strip().splitlines()) == 1

def test_profile_errors_exit_2(capsys, tmp_path):
    bad_event = tmp_path / "bad_event"   # short() always writes profile.json, so keep each variant apart
    bad_event.mkdir()
    for argv in (["--profile", short(bad_event, goal_event_id="nope"), "--db", DB],
                 ["--profile", str(tmp_path / "none.json"), "--db", DB],
                 ["--profile", short(tmp_path), "--db", str(tmp_path / "none.sqlite")]):
        code, io = run(capsys, *argv)
        assert code == 2 and io.out == "" and len(io.err.strip().splitlines()) == 1

def test_out_in_a_missing_directory_is_refused_before_the_search(capsys, tmp_path, monkeypatch):
    monkeypatch.setattr("cli.plan_command.load_profile",
                        lambda *a, **k: pytest.fail("--out was not checked before loading the profile"))
    code, io = run(capsys, "--profile", str(EXAMPLE), "--db", DB, "--out", str(tmp_path / "missing" / "plan.json"))
    assert code == 2 and io.out == "" and len(io.err.strip().splitlines()) == 1     # the 20-day example is never searched
