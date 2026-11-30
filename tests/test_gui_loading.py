"""Exercise the editor with real Qt without changing other tests' imports."""

import json
import os
from pathlib import Path
import subprocess
import sys


def test_load_data_includes_tasks_json(tmp_path):
    processed = tmp_path / "processed"
    processed.mkdir()
    (processed / "tasks.json").write_text(json.dumps([{"name": "New Unassigned Task"}]))
    (tmp_path / "task_families.json").write_text("[]")
    project = Path(__file__).resolve().parents[1]
    script = r'''
from pathlib import Path
import sys
from unittest.mock import patch
from PyQt6.QtWidgets import QApplication

previous_cwd = Path.cwd()
from src import gui
assert Path.cwd() == previous_cwd, "Importing the GUI must not change the working directory"
app = QApplication([])
data = Path(sys.argv[1])
with patch.object(gui, "DATA_DIR", data):
    overlay = gui.TaskFamiliesOverlay(data_path=data / "task_families.json")
    assert "New Unassigned Task" in overlay.all_tasks
    overlay.close()
'''
    result = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path)], cwd=tmp_path,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONPATH": str(project)},
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
