"""Task selector and grouped alternative assignees for the desktop app."""

import json

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QAbstractItemView, QComboBox, QCompleter, QHBoxLayout, QLabel,
    QPushButton, QSplitter, QTabWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..assignment_alternatives import AssignmentAlternatives
from ..assignment_comparison import AssignmentComparison, PenaltyComparison
from .theme import COLORS
from ..run_status import result_state, result_file


class PenaltyComparisonWorker(QThread):
    completed = pyqtSignal(int, object)

    def __init__(self, generation, comparison, target_id, person, parent):
        super().__init__(parent)
        self.generation = generation
        self.comparison = comparison
        self.target_id = target_id
        self.person = person

    def run(self):
        try:
            result = self.comparison.compare_penalties(self.target_id, self.person)
        except Exception as error:
            result = PenaltyComparison(message=f'Could not compare penalties: {error}')
        self.completed.emit(self.generation, result)


class AlternativesPanel(QWidget):
    def __init__(self, data_dir, results_dir, parent=None):
        super().__init__(parent)
        self.data_dir = data_dir
        self.results_dir = results_dir
        self.prefix = None
        self.model = None
        self.comparison = None
        self.score_worker = None
        self._generation = 0
        self._pending_score = None
        self._closing = False
        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        controls.addWidget(QLabel("Task:"))
        self.task_combo = QComboBox()
        self.task_combo.setEditable(True)
        self.task_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.task_combo.setMinimumContentsLength(25)
        self.task_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.task_combo.completer().setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.task_combo.completer().setFilterMode(Qt.MatchFlag.MatchContains)
        self.task_combo.completer().setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.task_combo.setToolTip("Search by task name, date, role or assignee. Includes unassigned tasks.")
        self.task_combo.currentIndexChanged.connect(self.show_alternatives)
        controls.addWidget(self.task_combo, 1)
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(lambda: self.load_schedule(self.prefix) if self.prefix else None)
        controls.addWidget(refresh)
        layout.addLayout(controls)
        self.details = QLabel()
        self.details.setWordWrap(True)
        self.details.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.details)
        explanation = QLabel(
            "Each person appears in the first matching group; the current assignee is excluded. "
            "For bundled tasks, availability must cover every task and time slot. "
            "Select a person to preview compatibility, workload, and penalty changes before updating the sheet."
        )
        explanation.setWordWrap(True)
        layout.addWidget(explanation)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Alternative assignee", "Tasks already assigned that day"])
        self.tree.setColumnWidth(0, 440)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.currentItemChanged.connect(self._select_alternative)
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(self.tree)
        preview = QWidget()
        preview_layout = QVBoxLayout(preview)
        preview_layout.setContentsMargins(0, 0, 0, 0)
        self.preview_title = QLabel('Select an alternative to compare.')
        self.preview_title.setTextFormat(Qt.TextFormat.PlainText)
        self.preview_title.setWordWrap(True)
        preview_layout.addWidget(self.preview_title)
        self.preview_tabs = QTabWidget()
        self.compatibility_tree = QTreeWidget()
        self.compatibility_tree.setHeaderLabels(['Check', 'Result'])
        self.compatibility_tree.setColumnWidth(0, 180)
        self.preview_tabs.addTab(self.compatibility_tree, 'Compatibility')
        self.workload_tree = QTreeWidget()
        self.workload_tree.setHeaderLabels(['Person', 'Effort before', 'After', 'Assignments before', 'After'])
        self.workload_tree.setColumnWidth(0, 200)
        self.preview_tabs.addTab(self.workload_tree, 'Assigned workload')
        penalties = QWidget()
        penalty_layout = QVBoxLayout(penalties)
        self.penalty_summary = QLabel('Select an alternative to compare penalties.')
        self.penalty_summary.setTextFormat(Qt.TextFormat.PlainText)
        self.penalty_summary.setWordWrap(True)
        penalty_layout.addWidget(self.penalty_summary)
        self.penalty_tree = QTreeWidget()
        self.penalty_tree.setHeaderLabels(['Rule', 'Before', 'After', 'Change'])
        self.penalty_tree.setColumnWidth(0, 330)
        penalty_layout.addWidget(self.penalty_tree)
        self.preview_tabs.addTab(penalties, 'Penalty changes')
        self.preview_tabs.setMinimumHeight(140)
        preview_layout.addWidget(self.preview_tabs)
        splitter.addWidget(preview)
        splitter.setSizes([230, 230])
        layout.addWidget(splitter, 1)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)

    def load_schedule(self, prefix):
        previous_id = self.task_combo.currentData() if prefix == self.prefix else None
        self._clear_preview()
        self.prefix = prefix
        self.model = None
        self.comparison = None
        self.task_combo.blockSignals(True)
        self.task_combo.clear()
        self.tree.clear()
        self.details.clear()
        processed = self.data_dir / "processed"

        def read(path, default=None):
            if default is not None and not path.exists():
                return default
            with path.open(encoding="utf-8") as source:
                return json.load(source)

        try:
            groups = read(processed / f"{prefix}_groups.json", [])
            self.model = AssignmentAlternatives(
                read(processed / f"{prefix}_tasks.json"),
                groups,
                read(processed / "calendar.json"),
                read(processed / "tasks.json"),
                read(result_file(self.results_dir, prefix, "assignments"), {}),
            )
            self.comparison = AssignmentComparison(
                self.model, groups, read(self.data_dir / 'team_members.json', []),
                read(self.data_dir / 'penalty_config.json', {}),
            )
            for target_id, target in self.model.targets.items():
                assignee = self.model.assignee(target_id) or "Unassigned"
                task_names = list(dict.fromkeys(task["name"] for task in self.model.tasks_for(target_id)))
                names = target["name"]
                if task_names != [names]:
                    names += " / " + ", ".join(task_names)
                label = (f"{self.model.date_label(target_id)} — {names} "
                         f"[{target.get('role', 'any')}, #{target.get('repeat_index', 1)}] — {assignee}")
                self.task_combo.addItem(label, target_id)
            if previous_id:
                index = self.task_combo.findData(previous_id)
                if index >= 0:
                    self.task_combo.setCurrentIndex(index)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as error:
            self.model = None
            self.task_combo.clear()
            self.status.setText(f"Cannot load alternatives for {prefix}: {error}. Download and process this month's data.")
        finally:
            self.task_combo.blockSignals(False)
        if self.model:
            self.show_alternatives()

    def select_task(self, target_id):
        index = self.task_combo.findData(target_id)
        if index >= 0:
            self.task_combo.setCurrentIndex(index)
            return True
        return False

    def show_alternatives(self):
        self.tree.clear()
        self._clear_preview()
        target_id = self.task_combo.currentData()
        if not self.model or target_id is None:
            self.details.clear()
            self.status.setText("No tasks found for this month. Download and process the schedule first.")
            return
        tasks = self.model.tasks_for(target_id)
        task_details = "; ".join(f"{task['name']} ({task.get('time_slot') or '?'})" for task in tasks)
        self.details.setText(
            f"{self.model.date_label(target_id)} · {self.model.duties_label(target_id)}\n"
            f"Current assignee: {self.model.assignee(target_id) or 'Unassigned'}\n"
            f"Tasks: {task_details}"
        )
        result = self.model.alternatives_for(target_id)
        categories = (
            ("1. Date + time + task type", result.by_task_type),
            ("2. Date + time + assigned that day (no task availability)", result.assigned_on_day),
            ("3. Date + time only", result.calendar_only),
        )
        for title, people in categories:
            group = QTreeWidgetItem(self.tree, [f"{title} ({len(people)})"])
            for person in people:
                duties = "; ".join(person.assignments_on_day) or "None"
                row = QTreeWidgetItem(group, [person.name, duties])
                row.setToolTip(1, duties)
                row.setData(0, Qt.ItemDataRole.UserRole, person.name)
            if not people:
                QTreeWidgetItem(group, ["No matching people"])
            group.setExpanded(True)
        source = (result_state(self.data_dir, self.results_dir, self.prefix).message
                  if self.model.assignments or (self.results_dir / f"{self.prefix}_assignments.json").exists()
                  else "Manual schedule assignments (no saved solver result)")
        self.status.setText(f"{result.message}\n{source}".strip())

    def _clear_preview(self):
        self._generation += 1
        self._pending_score = None
        self.preview_title.setText('Select an alternative to compare.')
        self.compatibility_tree.clear()
        self.workload_tree.clear()
        self.penalty_tree.clear()
        self.penalty_summary.setText('Select an alternative to compare penalties.')

    def _select_alternative(self, item, previous=None):
        self._clear_preview()
        person = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        target_id = self.task_combo.currentData()
        if not person or not target_id or self.comparison is None:
            return
        try:
            preview = self.comparison.preview(target_id, person)
        except (ValueError, KeyError, TypeError, AttributeError, IndexError) as error:
            self.preview_title.setText(f'Comparison unavailable: {error}. Refresh the source data.')
            return
        self.preview_title.setText(f"{preview.current_assignee or 'Unassigned'} → {person} · preview for updating the sheet")
        for check in preview.checks:
            row = QTreeWidgetItem(self.compatibility_tree, [check.name, check.detail])
            row.setToolTip(1, check.detail)
            if check.severity != 'ok':
                color = QColor(COLORS['danger'] if check.severity == 'blocked' else '#9A6700')
                row.setForeground(0, color)
                row.setForeground(1, color)
        for workload in preview.workloads:
            QTreeWidgetItem(self.workload_tree, [workload.person, f'{workload.effort_before:g}',
                                               f'{workload.effort_after:g}', str(workload.assignments_before),
                                               str(workload.assignments_after)])
        state = result_state(self.data_dir, self.results_dir, self.prefix)
        if not state.can_export:
            self.penalty_summary.setText('Penalty comparison unavailable. ' + state.message)
            return
        self.penalty_summary.setText('Calculating the replacement with every other assignee fixed…')
        self._pending_score = (self._generation, self.comparison, target_id, person)
        self._start_score()

    def _start_score(self):
        if self._closing or self._pending_score is None or self.score_worker is not None:
            return
        generation, comparison, target_id, person = self._pending_score
        self._pending_score = None
        worker = PenaltyComparisonWorker(generation, comparison, target_id, person, self)
        self.score_worker = worker
        worker.completed.connect(self._show_score)
        worker.finished.connect(lambda: self._score_finished(worker))
        worker.start()

    def _score_finished(self, worker):
        if self.score_worker is worker:
            self.score_worker = None
        worker.deleteLater()
        self._start_score()

    def _show_score(self, generation, result):
        if self._closing or generation != self._generation:
            return
        self.penalty_tree.clear()
        state = result_state(self.data_dir, self.results_dir, self.prefix)
        if not state.can_export:
            self.penalty_summary.setText('Inputs or results changed. Refresh alternatives before comparing penalties. ' + state.message)
            return
        if result.after is None:
            before = f'Current weighted cost: {result.before:,}. ' if result.before is not None else ''
            self.penalty_summary.setText(before + result.message)
            return
        delta = result.after - result.before
        detail = f'Weighted cost: {result.before:,} → {result.after:,} ({delta:+,}). {result.message}'
        if result.target_before != result.target_after:
            detail += f' Dynamic effort target: {result.target_before:g} → {result.target_after:g}.'
        self.penalty_summary.setText(detail)
        for change in result.changes:
            row = QTreeWidgetItem(self.penalty_tree, [change.rule, f'{change.before:,}',
                                                    f'{change.after:,}', f'{change.delta:+,}'])
            row.setForeground(3, QColor('#18743A' if change.delta < 0 else COLORS['danger']))
        if not result.changes:
            QTreeWidgetItem(self.penalty_tree, ['No penalty changes'])

    def shutdown(self):
        self._closing = True
        self._pending_score = None
        if self.score_worker is not None:
            self.score_worker.wait()

    def closeEvent(self, event):
        self.shutdown()
        super().closeEvent(event)
