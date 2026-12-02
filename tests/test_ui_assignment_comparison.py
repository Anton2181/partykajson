"""Read-only comparisons, background scoring, and stale-selection handling in Qt."""

import json
import os
from pathlib import Path
import subprocess
import sys


def test_selecting_an_alternative_compares_without_changing_saved_data(tmp_path):
    data = tmp_path / 'data'
    processed, results = data / 'processed', data / 'results'
    processed.mkdir(parents=True)
    results.mkdir()
    groups = [
        {'id': 'G1_1_1_1', 'name': 'Work', 'family': 'General', 'role': 'any',
         'week': 1, 'day': 'Monday', 'effort': 2, 'filtered_candidates_list': ['Alice', 'Bob'],
         'tasks': [['T1', 'Work']]},
        {'id': 'G1_1_2_1', 'name': 'Other', 'family': 'General', 'role': 'any',
         'week': 1, 'day': 'Monday', 'effort': 2, 'filtered_candidates_list': ['Alice', 'Bob'],
         'tasks': [['T2', 'Other']]},
    ]
    files = {
        data / 'team_members.json': [{'name': name, 'role': 'leader'} for name in ('Alice', 'Bob')],
        data / 'penalty_config.json': {'ladder': ['Unassigned Group', 'Effort Equalization'], 'effort_threshold': 2},
        processed / 'january_2026_tasks.json': [
            {'id': 'T1', 'name': 'Work', 'week': 1, 'day': 'Monday', 'time_slot': '20-21', 'effort': 2},
            {'id': 'T2', 'name': 'Other', 'week': 1, 'day': 'Monday', 'time_slot': '21-22', 'effort': 2},
        ],
        processed / 'january_2026_groups.json': groups,
        processed / 'calendar.json': {'Week 1': {'Mon': {'date': '2026-01-05', 'time_slots': {
            '20-21': ['Alice', 'Bob'], '21-22': ['Alice', 'Bob'],
        }}}},
        processed / 'tasks.json': [{'name': name, 'candidates': ['Alice', 'Bob']} for name in ('Work', 'Other')],
        results / 'january_2026_assignments.json': {'G1_1_1_1': {'assignee': 'Alice'}, 'G1_1_2_1': {'assignee': 'Bob'}},
        results / 'january_2026_assignments_by_person.json': {},
        results / 'january_2026_penalties.json': [],
    }
    for path, value in files.items():
        path.write_text(json.dumps(value))
    script = r'''
import hashlib
from pathlib import Path
import sys
import time
from unittest.mock import patch
from PyQt6.QtCore import QEventLoop, QTimer
from PyQt6.QtWidgets import QApplication
from src.run_status import begin_run, record_result, finish_run
from src.ui.alternatives import AlternativesPanel
from src.assignment_comparison import AssignmentComparison

app = QApplication([])
data = Path(sys.argv[1]) / 'data'
results = data / 'results'
run = begin_run(data, results, 'january_2026')
record_result(results, 'january_2026', run)
finish_run(results, 'january_2026', run, 'optimal')
def files():
    return {str(path.relative_to(data)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in data.rglob('*') if path.is_file()}
before = files()
panel = AlternativesPanel(data, results)
panel.load_schedule('january_2026')
panel.select_task('G1_1_1_1')
row = panel.tree.topLevelItem(0).child(0)
assert row.text(0) == 'Bob'
panel.tree.setCurrentItem(row)
assert panel.compatibility_tree.topLevelItemCount() > 0
assert panel.workload_tree.topLevelItem(0).text(1) == '2'
assert panel.workload_tree.topLevelItem(0).text(2) == '0'
assert panel.workload_tree.topLevelItem(1).text(2) == '4'

def wait_for_scores():
    loop = QEventLoop()
    poll = QTimer()
    poll.timeout.connect(lambda: loop.quit() if panel.score_worker is None else None)
    poll.start(10)
    deadline = QTimer()
    deadline.setSingleShot(True)
    deadline.timeout.connect(loop.quit)
    deadline.start(5000)
    if panel.score_worker is not None:
        loop.exec()
    poll.stop()
    deadline.stop()
    assert panel.score_worker is None, 'Penalty evaluation timed out'

wait_for_scores()
assert '0 → 8 (+8)' in panel.penalty_summary.text()
assert panel.penalty_tree.topLevelItem(0).text(0) == 'Effort Equalization'
assert panel.penalty_tree.topLevelItem(0).text(3) == '+8'
assert files() == before

# A result for the previous task must never appear after switching schedules.
original = AssignmentComparison.compare_penalties
def delayed(self, *args):
    time.sleep(0.05)
    return original(self, *args)
with patch.object(AssignmentComparison, 'compare_penalties', delayed):
    panel.select_task('G1_1_2_1')
    panel.tree.setCurrentItem(panel.tree.topLevelItem(0).child(0))
    panel.load_schedule('february_2026')
    wait_for_scores()
assert panel.penalty_tree.topLevelItemCount() == 0
assert panel.preview_title.text() == 'Select an alternative to compare.'
assert files() == before

# Stale settings keep static checks available but disable penalty scoring.
(data / 'penalty_config.json').write_text('{}')
panel.load_schedule('january_2026')
panel.select_task('G1_1_1_1')
panel.tree.setCurrentItem(panel.tree.topLevelItem(0).child(0))
assert panel.compatibility_tree.topLevelItemCount() > 0
assert panel.score_worker is None
assert 'out of date' in panel.penalty_summary.text()
panel.close()
'''
    result = subprocess.run(
        [sys.executable, '-c', script, str(tmp_path)],
        cwd=Path(__file__).resolve().parents[1], env={**os.environ, 'QT_QPA_PLATFORM': 'offscreen'},
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
