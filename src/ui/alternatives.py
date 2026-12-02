"""Task selector and grouped alternative assignees for the desktop app."""

import json

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QAbstractItemView, QComboBox, QCompleter, QHBoxLayout, QLabel,
    QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..assignment_alternatives import AssignmentAlternatives
from ..run_status import result_state, result_file


class AlternativesPanel(QWidget):
    def __init__(self, data_dir, results_dir, parent=None):
        super().__init__(parent)
        self.data_dir = data_dir
        self.results_dir = results_dir
        self.prefix = None
        self.model = None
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
            "These groups check availability only; existing duties are shown for review."
        )
        explanation.setWordWrap(True)
        layout.addWidget(explanation)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Alternative assignee", "Tasks already assigned that day"])
        self.tree.setColumnWidth(0, 440)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        layout.addWidget(self.tree, 1)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)

    def load_schedule(self, prefix):
        previous_id = self.task_combo.currentData() if prefix == self.prefix else None
        self.prefix = prefix
        self.model = None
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
            self.model = AssignmentAlternatives(
                read(processed / f"{prefix}_tasks.json"),
                read(processed / f"{prefix}_groups.json", []),
                read(processed / "calendar.json"),
                read(processed / "tasks.json"),
                read(result_file(self.results_dir, prefix, "assignments"), {}),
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
            if not people:
                QTreeWidgetItem(group, ["No matching people"])
            group.setExpanded(True)
        source = (result_state(self.data_dir, self.results_dir, self.prefix).message
                  if self.model.assignments or (self.results_dir / f"{self.prefix}_assignments.json").exists()
                  else "Manual schedule assignments (no saved solver result)")
        self.status.setText(f"{result.message}\n{source}".strip())
