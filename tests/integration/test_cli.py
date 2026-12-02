import csv, json
from pathlib import Path
from cli.main import main

EXAMPLE = Path(__file__).parents[2] / "cli" / "examples" / "toy_instance.json"

def edited(tmp_path, **changes):
    path = tmp_path / "instance.json"
    path.write_text(json.dumps(json.loads(EXAMPLE.read_text()) | changes))
    return str(path)

def test_prints_plan_json(capsys):
    assert main(["solve-toy", "--instance", str(EXAMPLE)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert (out["qualified"], out["predicted_seconds"], out["total_cost"], out["miss_seconds"]) == (True, 988, 6, None)
    assert [d["workout_id"] for d in out["days"]] == ["rest", "rest", "hard"]
    assert out["days"][2] == {"date": "2026-01-07", "workout_id": "hard", "duration_min": 60}
    assert out["weekly_summary"] == [{"week_start": "2026-01-05", "minutes_used": 60, "ceiling_minutes": 120}]
    assert out["search_meta"]["mode"] == "exact"

def test_reports_miss_when_nothing_qualifies(tmp_path, capsys):
    assert main(["solve-toy", "--instance", edited(tmp_path, goal_seconds=970)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert (out["qualified"], out["miss_seconds"]) == (False, 6)

def test_writes_csv(tmp_path):
    target = tmp_path / "plan.csv"
    assert main(["solve-toy", "--instance", str(EXAMPLE), "--out", str(target)]) == 0
    rows = list(csv.DictReader(target.open()))
    assert rows[2] == {"date": "2026-01-07", "workout_id": "hard", "duration_min": "60"}

def test_eps_mode_and_brute_force_agree_with_exact(tmp_path, capsys):
    for flags in (["--mode", "eps", "--eps-fitness", "0.5", "--eps-fatigue", "0.5"], ["--brute-force"]):
        assert main(["solve-toy", "--instance", str(EXAMPLE), *flags]) == 0
        assert json.loads(capsys.readouterr().out)["total_cost"] == 6

def test_no_feasible_schedule_exits_2(tmp_path, capsys):
    assert main(["solve-toy", "--instance", edited(tmp_path, num_days=7, ceiling_minutes=45)]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and "no feasible schedule" in captured.err.lower()

def test_invalid_instance_exits_2(tmp_path, capsys):
    assert main(["solve-toy", "--instance", edited(tmp_path, num_days=0)]) == 2
    assert "num_days" in capsys.readouterr().err

def test_eps_mode_without_eps_flags_exits_2(capsys):
    assert main(["solve-toy", "--instance", str(EXAMPLE), "--mode", "eps"]) == 2

def test_negative_model_parameter_exits_2(tmp_path, capsys):
    instance = json.loads(EXAMPLE.read_text())
    instance["workouts"][1]["load"] = -1
    path = tmp_path / "instance.json"
    path.write_text(json.dumps(instance))
    assert main(["solve-toy", "--instance", str(path)]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and "load" in captured.err

def test_unreadable_instance_file_exits_2(tmp_path, capsys):
    path = tmp_path / "instance.json"
    path.write_bytes(b"\xff\xfe\x00\x80 not text")
    assert main(["solve-toy", "--instance", str(path)]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and len(captured.err.strip().splitlines()) == 1

def fails_with_one_line(argv, capsys):
    assert main(argv) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and len(captured.err.strip().splitlines()) == 1
    return captured.err

def test_brute_force_with_eps_mode_exits_2(capsys):
    fails_with_one_line(["solve-toy", "--instance", str(EXAMPLE), "--brute-force",
                         "--mode", "eps", "--eps-fitness", "1", "--eps-fatigue", "1"], capsys)

def test_out_with_unknown_suffix_exits_2(capsys):
    fails_with_one_line(["solve-toy", "--instance", str(EXAMPLE), "--out", "plan.txt"], capsys)

def test_missing_instance_file_exits_2(tmp_path, capsys):
    fails_with_one_line(["solve-toy", "--instance", str(tmp_path / "missing.json")], capsys)

def test_instance_file_with_invalid_json_exits_2(tmp_path, capsys):
    path = tmp_path / "instance.json"
    path.write_text("{not json")
    fails_with_one_line(["solve-toy", "--instance", str(path)], capsys)

def test_missing_instance_flag_exits_2(capsys):
    fails_with_one_line(["solve-toy"], capsys)

def test_nan_number_exits_2(tmp_path, capsys):
    path = edited(tmp_path, goal_seconds=float("nan"))        # json.dumps writes NaN
    assert "NaN" in Path(path).read_text()
    assert main(["solve-toy", "--instance", path]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and "goal_seconds" in captured.err

def test_zero_minute_workout_with_gain_or_load_exits_2(tmp_path, capsys):
    instance = json.loads(EXAMPLE.read_text())
    instance["workouts"][1]["duration_min"] = 0
    path = tmp_path / "instance.json"
    path.write_text(json.dumps(instance))
    assert main(["solve-toy", "--instance", str(path)]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and "duration_min" in captured.err
