import os
from pathlib import Path
import subprocess
import sys


def test_team_editor_persists_teaching_role(tmp_path):
    # Run real Qt in isolation from other tests and their application lifecycles.
    project = Path(__file__).resolve().parents[1]
    script = r'''
import json
from pathlib import Path
import sys
from unittest.mock import patch
from PyQt6.QtWidgets import QApplication
from src import gui

app = QApplication([])
data = Path(sys.argv[1])
(data / 'processed').mkdir()
(data / 'processed/tasks.json').write_text(json.dumps([
    {'name': 'Lesson', 'candidates': ['Alice', 'Bob', 'New Member']}
]))
path = data / 'team_members.json'
path.write_text(json.dumps([
    {'name': 'Alice', 'role': 'leader', 'both': False},
    {'name': 'Bob', 'role': 'follower', 'both': False, 'teaching_role': 'assistant'},
    {'name': 'Unavailable', 'role': 'leader', 'both': False, 'teaching_role': 'assistant'},
]))
with patch.object(gui, 'DATA_DIR', data):
    editor = gui.TeamMemberOverlay({}, data_path=path)
    assert editor.edit_name.text() == 'Alice'
    assert editor.teaching_role_combo.currentData() == 'teacher'
    editor.teaching_role_combo.setCurrentIndex(editor.teaching_role_combo.findData('assistant'))
    editor.list_members.setCurrentRow(1)
    assert editor.edit_name.text() == 'Bob'
    assert editor.teaching_role_combo.currentData() == 'assistant'
    editor.teaching_role_combo.setCurrentIndex(editor.teaching_role_combo.findData('teacher'))
    editor.accept()

    saved = {member['name']: member for member in json.loads(path.read_text())}
    assert saved['Alice']['teaching_role'] == 'assistant'
    assert saved['Bob']['teaching_role'] == 'teacher'
    assert saved['Bob']['role'] == 'follower'
    assert saved['New Member']['teaching_role'] == 'teacher'
    assert saved['Unavailable']['teaching_role'] == 'assistant'

    reopened = gui.TeamMemberOverlay({}, data_path=path)
    assert reopened.teaching_role_combo.currentData() == 'assistant'
    assert reopened.list_members.count() == 4
    reopened.restore_defaults()
    assert reopened.team_config['Antoni Domanowski']['teaching_role'] == 'assistant'
    assert reopened.team_config['Alicja Nowak']['teaching_role'] == 'teacher'
    assert reopened.team_config['Sophie Schwenke']['role'] == 'follower'
'''
    result = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path)], cwd=project,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
