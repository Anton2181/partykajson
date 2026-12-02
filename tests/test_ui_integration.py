"""Exercise component boundaries with real Qt and short local subprocesses."""

import json
import os
from pathlib import Path
import subprocess
import sys


def test_editors_results_and_pipeline_work_together(tmp_path):
    data = tmp_path / "data"
    processed, results = data / "processed", data / "results"
    processed.mkdir(parents=True)
    results.mkdir()
    tasks = [
        {"id": "T1", "name": "Door", "week": 1, "day": "Monday", "time_slot": "20-22"},
        {"id": "T2", "name": "Setup", "week": 1, "day": "Monday", "time_slot": "20-21"},
    ]
    groups = [{"id": f"G{i}", "name": task["name"], "week": 1, "day": "Monday",
               "tasks": [[task["id"], task["name"]]]} for i, task in enumerate(tasks, 1)]
    files = {
        processed / "january_2026_tasks.json": tasks,
        processed / "january_2026_groups.json": groups,
        processed / "tasks.json": [{"name": task["name"], "candidates": ["Alice"]} for task in tasks],
        processed / "calendar.json": {"Week 1": {"Mon": {"date": "2026-01-05", "time_slots": {}}}},
        results / "january_2026_assignments.json": {g["id"]: {"assignee": "Alice"} for g in groups},
        results / "january_2026_assignments_by_person.json": {
            "Alice": {"assignments": [{"group_id": g["id"], "group_name": g["name"],
                                       "role": "any", "week": 1, "day": "Monday"} for g in groups]},
        },
        results / "january_2026_penalties.json": [
            {"rule": "High", "person_name": "Alice", "cost": 100, "details": "Details"},
            {"rule": "Low", "cost": 1, "details": "Another detail"},
        ],
        data / "task_families.json": [],
    }
    for path, value in files.items():
        path.write_text(json.dumps(value))
    (results / "january_2026_effort_chart.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><rect width="10" height="10"/></svg>'
    )
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    project = Path(__file__).resolve().parents[1]
    solve_stub = (
        f"import sys; sys.path.insert(0, {str(project)!r}); "
        "from pathlib import Path; from src.run_status import begin_run, record_result, finish_run; "
        "run = begin_run(Path('data'), Path('data/results'), 'january_2026'); "
        "record_result(Path('data/results'), 'january_2026', run); "
        "finish_run(Path('data/results'), 'january_2026', run, 'optimal'); "
        "print('Solution 1, time = 0.1 s, objective = 10.0, penalties = 2')"
    )
    stubs = {
        "step_03_aggregate_groups.py": "from pathlib import Path; Path('aggregation-ran').touch()",
        "step_04_run_solver.py": solve_stub,
        "step_05_export_csv.py": "from pathlib import Path; Path('data/results/january_2026_filled.csv').write_text('Assignee\\nAlice\\n')",
        "step_06_generate_summary.py": "from pathlib import Path; Path('summaries-ran').touch()",
    }
    for name, code in stubs.items():
        (scripts / name).write_text(code)
    script = r'''
from pathlib import Path
import json
import sys
from unittest.mock import patch
from PyQt6.QtCore import QEventLoop, QTimer
from PyQt6.QtWidgets import QApplication
from src import runtime
from src.gui import PartykaSolverApp
from src.ui.families_editor import TaskFamiliesOverlay
from src.ui.priority_editor import PriorityOverlay
from src.ui.results import ResultsPanel
from src.ui.main_window import QDesktopServices

app = QApplication([])
root = Path(sys.argv[1])
data = root / "data"
runtime.SRC_DIR = root / "scripts"
window = PartykaSolverApp(data_dir=data)
window.year_combo.setCurrentText("2026")
window.month_combo.setCurrentText("January")
window.show()
views = window.results
app.processEvents()
assert views.count() == 6
assert views.tree_assign.topLevelItem(0).text(2) == "2 Tasks"
assert views.tree_pen.topLevelItem(0).text(2) == "100"
assert views.tree_workload.topLevelItemCount() == 1
assert views.tree_workload.topLevelItem(0).text(2) == "2.0h"
assert views.effort_svg_widget.renderer.isValid()
assert not window.btn_export.isEnabled()
assert "unverified" in window.result_status.text()

# Approval belongs to the result component and survives reopening it.
item = views.tree_workload.topLevelItem(0)
views.tree_workload.itemWidget(item, 4).click()
assert views.tree_workload.topLevelItemCount() == 0
reopened = ResultsPanel(data, data / "results")
reopened.load_schedule("january_2026", window.config)
assert reopened.tree_workload.topLevelItemCount() == 0
assert (data / "approved_workloads.json").exists()
reopened.close()

# Editors resolve related files from their own supplied data path.
editor = TaskFamiliesOverlay(data_path=data / "task_families.json")
editor.add_family()
family = editor.families_data[-1]
family["name"] = "Edited family"
editor.add_group_to_family(family)
editor.accept()
assert json.loads((data / "task_families.json").read_text())[0]["name"] == "Edited family"
priorities = PriorityOverlay({"ladder": ["First", "Second"], "disabled_rules": ["Second"]})
priorities.move_down(0)
assert priorities.get_ladder() == ["Second", "First"]
assert priorities.get_disabled_rules() == ["Second"]
priorities.reject()

def wait_for_pipeline():
    loop = QEventLoop()
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    def finish(state):
        if state == "idle":
            loop.quit()
    window.pipeline.state_changed.connect(finish)
    timer.start(5000)
    if window.pipeline.busy:
        loop.exec()
    window.pipeline.state_changed.disconnect(finish)
    timer.stop()
    assert not window.pipeline.busy, "Pipeline timed out"

# Actual QThreads and subprocesses deliver progress into the result panel.
window.btn_solve.click()
wait_for_pipeline()
assert (root / "aggregation-ran").exists()
assert views.times == [0.1]
assert views.objs == [10.0]
assert views.pens == [2]
assert not views.timer.isActive()
assert window.btn_solve.text() == "2. Start Search"
assert window.btn_download.isEnabled()
assert window.btn_export.isEnabled()
assert "Current solution" in window.result_status.text()
original_limit = window.time_spin.value()
window.time_spin.setValue(original_limit + 1)
assert not window.btn_export.isEnabled()
assert "out of date" in window.result_status.text()
window.time_spin.setValue(original_limit)
assert window.btn_export.isEnabled()
with patch.object(QDesktopServices, "openUrl", return_value=True) as open_export:
    window.btn_export.click()
    wait_for_pipeline()
    assert (root / "summaries-ran").exists()
    open_export.assert_called_once()
    assert open_export.call_args.args[0].toLocalFile() == str(data / "results/january_2026_filled.csv")
# Closing immediately after starting a worker must join it before destroying Qt objects.
window.start_solver()
active_worker = window.pipeline.worker
window.close()
assert not active_worker.isRunning()
assert active_worker.process is None or active_worker.process.poll() is not None
'''
    result = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path)],
        cwd=Path(__file__).resolve().parents[1],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        text=True, capture_output=True, timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
