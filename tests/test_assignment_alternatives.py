import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from src.assignment_alternatives import AssignmentAlternatives


def make_model(*, tasks=None, groups=None, assignments=None, calendar=None, task_types=None):
    if tasks is None:
        tasks = [
            {"id": "T1", "name": "Door", "week": 1, "day": "Monday", "time_slot": "20-21"},
            {"id": "T2", "name": "Setup", "week": 1, "day": "Monday", "time_slot": "19-20"},
            {"id": "T3", "name": "Setup", "week": 2, "day": "Monday", "time_slot": "19-20"},
            {"id": "T4", "name": "Setup", "week": 1, "day": "Tuesday", "time_slot": "19-20"},
        ]
    if groups is None:
        groups = [
            {"id": "G" + task["id"], "name": task["name"], "week": task["week"],
             "day": task["day"], "tasks": [[task["id"], task["name"]]],
             "assignee": "Manual" if task["id"] == "T1" else None}
            for task in tasks
        ]
    if assignments is None:
        assignments = {
            "GT1": {"assignee": "Current"}, "GT2": {"assignee": "Busy"},
            "GT3": {"assignee": "NextWeek"}, "GT4": {"assignee": "OtherDay"},
        }
    if calendar is None:
        calendar = {"Week 1": {"Mon": {"date": "2026-01-05", "time_slots": {
            "20-21": ["Current", "Capable", "Busy", "Free", "NextWeek", "OtherDay", "Busy"],
            "19-20": ["Busy", "WrongTime"], "All": ["AllDay"],
        }}}}
    if task_types is None:
        task_types = [{"name": "Door", "candidates": ["Capable", "Current", "WrongTime"]}]
    return AssignmentAlternatives(tasks, groups, calendar, task_types, assignments)


def names(entries):
    return [entry.name for entry in entries]


def test_three_exclusive_groups_use_declared_availability_and_current_duties():
    result = make_model().alternatives_for("GT1")

    assert names(result.by_task_type) == ["Capable"]
    assert names(result.assigned_on_day) == ["Busy"]
    assert names(result.calendar_only) == ["AllDay", "Free", "NextWeek", "OtherDay"]
    assert result.assigned_on_day[0].assignments_on_day == ("Setup [any] (19-20)",)
    assert "Current" not in names(result.by_task_type)
    assert not result.message


def test_capable_person_with_an_assignment_stays_in_first_group():
    model = make_model(task_types=[{"name": "Door", "candidates": ["Busy"]}])
    result = model.alternatives_for("GT1")
    assert names(result.by_task_type) == ["Busy"]
    assert result.by_task_type[0].assignments_on_day
    assert result.assigned_on_day == []


def test_manual_candidate_override_does_not_create_declared_availability():
    model = make_model()
    model.tasks["T1"]["candidates"] = ["WrongTime", "Free"]
    model.targets["GT1"]["candidates_list"] = ["WrongTime", "Free"]
    result = model.alternatives_for("GT1")
    assert names(result.by_task_type) == ["Capable"]
    assert "WrongTime" not in names(result.calendar_only)
    assert "Free" in names(result.calendar_only)


def test_bundle_requires_availability_for_every_time_and_type():
    tasks = [
        {"id": "T1", "name": "Door", "week": 1, "day": "Monday", "time_slot": "20-21"},
        {"id": "T2", "name": "Setup", "week": 1, "day": "Monday", "time_slot": "19-20"},
    ]
    model = make_model(
        tasks=tasks,
        groups=[{"id": "Bundle", "name": "Evening", "week": 1, "day": "Monday",
                 "tasks": [["T1", "Door"], ["T2", "Setup"]]}],
        assignments={},
        task_types=[{"name": "Door", "candidates": ["Busy", "Capable", "AllDay"]},
                    {"name": "Setup", "candidates": ["AllDay"]}],
    )
    result = model.alternatives_for("Bundle")
    assert names(result.by_task_type) == ["AllDay"]
    assert names(result.calendar_only) == ["Busy"]
    assert result.assigned_on_day == []


def test_unassigned_result_takes_precedence_over_manual_input():
    model = make_model(assignments={"GT1": {"assignee": None}})
    assert model.assignee("GT1") is None
    assert "Current" in names(model.alternatives_for("GT1").by_task_type)


def test_tasks_can_be_inspected_without_groups_or_solver_results():
    model = make_model(groups=[], assignments={})
    model.tasks["T2"]["assignee"] = "Busy"
    # Rebuild because standalone target records capture manual assignments on load.
    model = make_model(tasks=list(model.tasks.values()), groups=[], assignments={})
    assert "T1" in model.targets
    assert names(model.alternatives_for("T1").assigned_on_day) == ["Busy"]


@pytest.mark.parametrize("field,value", [("day", None), ("time_slot", None), ("week", None)])
def test_unscheduled_task_does_not_claim_date_time_availability(field, value):
    model = make_model()
    model.tasks["T1"][field] = value
    result = model.alternatives_for("GT1")
    assert result.message
    assert not (result.by_task_type or result.assigned_on_day or result.calendar_only)


def test_missing_calendar_and_missing_bundle_details_are_explained():
    model = make_model(calendar={})
    assert "Calendar availability is missing" in model.alternatives_for("GT1").message
    del model.tasks["T1"]
    assert "Task details are missing" in model.alternatives_for("GT1").message


def test_no_available_alternatives_has_a_clear_empty_state():
    model = make_model(calendar={"Week 1": {"Mon": {"time_slots": {"20-21": ["Current"]}}}})
    result = model.alternatives_for("GT1")
    assert "No alternative assignees" in result.message


def test_panel_loads_unassigned_tasks_navigates_and_clears_old_month(tmp_path):
    # Keep real Qt and its application lifecycle isolated from the test process.
    model = make_model(assignments={})
    processed = tmp_path / "processed"
    results = tmp_path / "results"
    processed.mkdir()
    results.mkdir()
    for name, value in {
        "january_2026_tasks.json": list(model.tasks.values()),
        "january_2026_groups.json": list(model.targets.values()),
        "calendar.json": model.calendar,
        "tasks.json": [{"name": "Door", "candidates": ["Capable"]}],
    }.items():
        (processed / name).write_text(json.dumps(value))
    (results / "january_2026_assignments.json").write_text(json.dumps({
        "GT1": {"assignee": None}, "GT2": {"assignee": "Busy"},
    }))
    (results / "january_2026_assignments_by_person.json").write_text(json.dumps({
        "Busy": {"assignments": [{"group_id": "GT2", "group_name": "Setup",
                                   "week": 1, "day": "Monday", "role": "any"}]},
    }))
    script = r'''
import sys
from pathlib import Path
from PyQt6.QtWidgets import QApplication
from src.alternatives_panel import AlternativesPanel
app = QApplication([])
root = Path(sys.argv[1])
panel = AlternativesPanel(root, root / "results")
panel.load_schedule("january_2026")
assert panel.task_combo.count() == 4
assert panel.select_task("GT1")
assert "Unassigned" in panel.task_combo.currentText()
assert panel.tree.topLevelItemCount() == 3
assert panel.tree.topLevelItem(0).child(0).text(0) == "Capable"
assert panel.tree.topLevelItem(1).child(0).text(0) == "Busy"
panel.load_schedule("january_2026")
assert panel.task_combo.currentData() == "GT1"
panel.load_schedule("february_2026")
assert panel.task_combo.count() == 0
assert panel.tree.topLevelItemCount() == 0
assert "february_2026" in panel.status.text()

from src import gui
gui.DATA_DIR = root
gui.RESULTS_DIR = root / "results"
gui.CONFIG_PATH = root / "config.json"
window = gui.PartykaSolverApp()
window.year_combo.setCurrentText("2026")
window.month_combo.setCurrentText("January")
assert window.tree_assign.topLevelItemCount() == 1
item = window.tree_assign.topLevelItem(0).child(0)
window.tree_assign.setCurrentItem(item)
window.btn_alternatives.click()
assert window.tabs.currentWidget() is window.tab_alternatives
assert window.tab_alternatives.task_combo.currentData() == "GT2"
window.open_assignment_alternatives(item, 0)
assert window.tab_alternatives.task_combo.currentData() == "GT2"
from unittest.mock import patch
# Search must aggregate once in a worker and then start the solver in a worker.
window.worker = None
with patch.object(gui, "ScriptWorker") as worker, \
     patch("src.step_03_aggregate_groups.aggregate_groups") as direct_aggregation:
    worker.return_value.isRunning.return_value = False
    worker.return_value.script_name = "step_03_aggregate_groups.py"
    worker.return_value.process.returncode = 0
    window.start_solver()
    window.on_step_finished()
    assert [call.args[0] for call in worker.call_args_list] == [
        "step_03_aggregate_groups.py", "step_04_run_solver.py",
    ]
    direct_aggregation.assert_not_called()
window.worker = None
window.month_combo.setCurrentText("February")
assert window.tree_assign.topLevelItemCount() == 0
assert window.tab_alternatives.task_combo.count() == 0
window.close()
'''
    result = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path)],
        cwd=Path(__file__).resolve().parents[1], env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        text=True, capture_output=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr
