import io
import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest

from src import step_03_aggregate_groups as aggregation
from src.step_01_download_data import download_data
from src.step_02_convert_data import convert_data, process_schedule
from src.step_05_export_csv import export_csv_for_month
from src.solver.solver import SATSolver
from src.run_status import begin_run, record_result, finish_run


@pytest.mark.parametrize("efforts", [[], [1.0], [0.06, 0.06, 0.06]])
def test_board_credit_fits_effort_domain(efforts):
    groups = [
        {"id": f"G1_1_{i}_1", "name": f"Task {i}", "week": 1,
         "day": "Monday", "effort": effort, "assignee": "Alice"}
        for i, effort in enumerate(efforts)
    ]
    solver = SATSolver(
        groups, [{"name": "Alice", "board": True}],
        config={"ladder": ["Unassigned Group", "Effort Equalization"],
                "effort_threshold": 8.0, "time_limit_seconds": 2},
    )
    solutions = []

    def collect_solution(provider):
        solutions.append(provider.Value(solver.effort_vars["Alice"]))

    assignments, _ = solver.solve(solution_callback=collect_solution)

    assert solutions
    assert solutions[-1] == 80 + sum(round(e * 10) for e in efforts)
    assert all(assignments[g["id"]]["assignee"] == "Alice" for g in groups)


@pytest.mark.parametrize("day,times,week_column", [
    ("Monday", ["20-21", "21-22"], "Week"),
    ("Monday", ["20-21", "20-21"], "Week"),
    (None, [None, None], "Week"),
    (None, ["All", "All"], "Week"),
    ("Monday", [None, None], "Week"),
    ("Monday", ["20-21", "21-22"], "Fd"),
    (None, [None, None], "week"),
])
def test_conversion_export_preserves_distinct_assignments(tmp_path, monkeypatch, day, times, week_column):
    monkeypatch.chdir(tmp_path)
    for folder in ("raw", "processed", "results"):
        (tmp_path / "data" / folder).mkdir(parents=True)
    raw_path = tmp_path / "data/raw/january_2026.csv"
    pd.DataFrame([
        {week_column: 1, "Day": day, "Time": time,
         "TODO": "Task", "Assignee": None, "EFFORT": 1.0}
        for time in times
    ]).to_csv(raw_path, index=False)
    raw = pd.read_csv(raw_path)
    tasks = process_schedule(raw, [{"name": "Task", "candidates": ["Alice", "Bob"]}], {})
    assert len({task["id"] for task in tasks}) == 2
    assert [task["repeat_index"] for task in tasks] == [1, 2]

    groups = aggregation.process_groups(tasks, [], [
        {"name": name, "role": "leader", "both": False}
        for name in ("Alice", "Bob")
    ])
    assignments = {group["id"]: {"assignee": name}
                   for group, name in zip(groups, ("Alice", "Bob"))}
    (tmp_path / "data/processed/january_2026_groups.json").write_text(json.dumps(groups))
    (tmp_path / "data/results/january_2026_assignments.json").write_text(json.dumps(assignments))

    run_id = begin_run(tmp_path / "data", tmp_path / "data/results", "january_2026")
    record_result(tmp_path / "data/results", "january_2026", run_id)
    finish_run(tmp_path / "data/results", "january_2026", run_id, "optimal")
    export_csv_for_month("january_2026")

    exported = pd.read_csv(tmp_path / "data/results/january_2026_filled.csv")
    assert exported["Assignee"].tolist() == ["Alice", "Bob"]


@pytest.mark.parametrize("complete_instances", [0, 1])
def test_incomplete_bundle_preserves_remaining_tasks(complete_instances):
    tasks = []
    for name, count in (("Task A", complete_instances + 1), ("Task B", complete_instances)):
        for i in range(count):
            tasks.append({"id": f"{name}_{i}", "name": name, "week": 1,
                          "day": "Monday", "repeat_index": i + 1,
                          "assignee": None, "candidates": ["Alice"], "effort": 1.0})
    families = [{"name": "Family", "groups": [{
        "name": "Bundle", "tasks": ["Task A", "Task B"],
        "any-group-count": complete_instances + 1,
    }]}]

    groups = aggregation.process_groups(tasks, families, [
        {"name": "Alice", "role": "leader", "both": False},
    ])

    task_refs = [ref[0] for group in groups for ref in group["tasks"]]
    assert sorted(task_refs) == sorted(task["id"] for task in tasks)
    assert len([group for group in groups if group["name"] == "Bundle"]) == complete_instances
    assert len([group for group in groups if group["name"] == "Task A"]) == 1


def test_aggregation_without_config_uses_default_prefix(tmp_path, monkeypatch):
    data = tmp_path / "data"
    processed = data / "processed"
    processed.mkdir(parents=True)
    (data / "task_families.json").write_text("[]")
    (data / "team_members.json").write_text("[]")
    (processed / "january_2026_tasks.json").write_text("[]")
    monkeypatch.setattr(aggregation, "DATA_DIR", data)
    monkeypatch.setattr(aggregation, "PROCESSED_DIR", processed)
    monkeypatch.setattr(aggregation, "ensure_conversion_current", lambda *args: None)

    aggregation.aggregate_groups()

    assert json.loads((processed / "january_2026_groups.json").read_text()) == []


def test_download_failure_exits_nonzero(tmp_path):
    script = Path(__file__).resolve().parents[1] / "src/step_01_download_data.py"
    command = """
import runpy, sys
from unittest.mock import patch
script = sys.argv[1]
sys.argv = [script, 'January 2026']
with patch('urllib.request.urlopen', side_effect=OSError('simulated offline connection')):
    runpy.run_path(script, run_name='__main__')
"""
    result = subprocess.run([sys.executable, "-c", command, str(script)],
                            cwd=tmp_path, capture_output=True, text=True)

    assert result.returncode == 1
    assert "simulated offline connection" in result.stderr
    assert not (tmp_path / "data").exists()


def test_download_propagates_conversion_failure(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    frames = {name: pd.DataFrame({"Name": ["Alice"]})
              for name in ("Task Availability", "Calendar Availability", "January 2026")}
    with patch("urllib.request.urlopen", return_value=io.BytesIO(b"workbook")), \
         patch("src.step_01_download_data.pd.read_excel", return_value=frames), \
         patch("src.step_02_convert_data.convert_data", side_effect=ValueError("invalid schedule")):
        with pytest.raises(ValueError, match="invalid schedule"):
            download_data("January 2026")


def test_convert_missing_schedule_raises(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    raw = tmp_path / "data/raw"
    raw.mkdir(parents=True)
    (raw / "task_availability.csv").write_text("Name,Role,Task\nAlice,Leader,Yes\n")
    pd.DataFrame([[None] * 4] * 7).to_csv(raw / "calendar_availability.csv", header=False, index=False)

    with pytest.raises(FileNotFoundError, match="Input schedule not found"):
        convert_data("january_2026")
