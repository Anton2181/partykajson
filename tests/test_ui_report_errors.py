"""Damaged derived reports must not prevent the rest of the app from loading."""

import os
from pathlib import Path
import subprocess
import sys


def test_corrupt_reports_are_isolated_and_the_app_can_recover(tmp_path):
    script = r'''
import json
from pathlib import Path
import sys
from PyQt6.QtWidgets import QApplication
from src.gui import PartykaSolverApp
from src.ui.results import ResultsPanel
app = QApplication([])
data = Path(sys.argv[1]) / "data"
results = data / "results"
results.mkdir(parents=True)
people = results / "january_2026_assignments_by_person.json"
penalties = results / "january_2026_penalties.json"
people.write_text("{")
penalties.write_text(json.dumps([{"rule": "Coverage", "cost": 100, "details": "Details"}]))
panel = ResultsPanel(data, results)
panel.load_schedule("january_2026", {})
assert panel.tree_assign.topLevelItem(0).text(0) == "Report unavailable"
assert panel.tree_pen.topLevelItem(0).text(2) == "100"
assert any("Assignments" in error for error in panel.load_errors)
# Wrong JSON shapes are handled too, including a corrupt status file.
for broken in ("null", "[]", '{"Alice": {"assignments": null}}', '{"Alice": {"assignments": [{"week": 1}, {"week": "bad"}]}}'):
    people.write_text(broken)
    panel.load_schedule("january_2026", {})
    assert panel.load_errors
(results / "january_2026_run.json").write_text("{")
panel.load_schedule("january_2026", {})
assert panel.load_errors
panel.close()
window = PartykaSolverApp(data_dir=data)
window.year_combo.setCurrentText("2026")
window.month_combo.setCurrentText("January")
assert not window.btn_export.isEnabled()
assert "reports could not be loaded" in window.result_status.text()
# Repairing the files lets the same window load the schedule again.
(results / "january_2026_run.json").unlink()
people.write_text(json.dumps({"Alice": {"assignments": []}}))
window.load_results()
assert not window.results.load_errors
assert window.results.tree_assign.topLevelItem(0).text(0) == "Alice"
window.month_combo.setCurrentText("February")
assert not window.results.load_errors
window.close()
'''
    result = subprocess.run(
        [sys.executable, '-c', script, str(tmp_path)],
        cwd=Path(__file__).resolve().parents[1],
        env={**os.environ, 'QT_QPA_PLATFORM': 'offscreen'},
        text=True, capture_output=True, timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
