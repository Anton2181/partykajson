"""Result tabs, assignment navigation, workload review, and live charts."""

from collections import defaultdict
import json
import os
import time

import pyqtgraph as pg

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QAbstractItemView, QPushButton, QTabWidget, QToolButton, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .alternatives import AlternativesPanel
from ..default_config import DEFAULT_LADDER
from ..run_status import chart_is_current, result_file
from .theme import COLORS
from .widgets import AssignmentSortItem, NumericSortItem, SvgViewer

pg.setConfigOptions(antialias=True)

DAY_NUM_MAP = {
    "Monday": 1, "Tuesday": 2, "Wednesday": 3, "Thursday": 4,
    "Friday": 5, "Saturday": 6, "Sunday": 7,
    "Mon": 1, "Tue": 2, "Wed": 3, "Thu": 4, "Fri": 5, "Sat": 6, "Sun": 7
}

TIME_SLOT_TO_HOURS = {
    "19-00": (19, 24),
    "19-22": (19, 22),
    "19-21": (19, 21),
    "19-20": (19, 20),
    "20-22": (20, 22),
    "21-00": (21, 24),
    "20-21": (20, 21),
    "21-22": (21, 22),
    "22-00": (22, 24),
    "All": (9, 17)
}


class ResultsPanel(QTabWidget):
    """Own the result tabs, result loading, and live chart state."""

    message = pyqtSignal(str, str)

    def __init__(self, data_dir, results_dir, parent=None):
        super().__init__(parent)
        self.data_dir = data_dir
        self.results_dir = results_dir
        self.prefix = ""
        self.config = {}
        self.approved_workloads = self.load_approved_workloads()
        self.times = []
        self.objs = []
        self.pens = []
        self.solve_start_time = None
        self.last_effort_mtime = 0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_live_time)
        # TAB 1: Live Graph
        self.tab_graph = QWidget()
        graph_layout = QVBoxLayout(self.tab_graph)

        self.plot_widget = pg.PlotWidget()
        self.plot_widget.setBackground(COLORS['chart_bg'])
        self.plot_widget.setTitle("Search Progress", color=COLORS['text_primary'], size="12pt")
        # Style Bottom Axis
        self.plot_widget.setLabel('bottom', "Time (s)", **{'color': COLORS['axis_text']})
        self.plot_widget.getAxis('bottom').setPen(COLORS['axis_line'])
        self.plot_widget.getAxis('bottom').setTextPen(COLORS['axis_text'])

        self.plot_widget.showGrid(x=True, y=True, alpha=0.3)
        # Create legend but anchor it to top-right
        self.legend = self.plot_widget.addLegend()
        self.legend.anchor((1,0), (1,0), offset=(-30, 30))

        self.plot_widget.setMouseEnabled(x=False, y=False) # Disable zoom/pan
        self.plot_widget.setMenuEnabled(False) # Disable right-click menu

        # Axis 1: Objective (Left, Log)
        p1 = self.plot_widget.getPlotItem()
        p1.setLogMode(x=False, y=True)
        # Style Left Axis (White)
        # Style Left Axis
        p1.setLabel('left', 'Penalty Sum', **{'color': COLORS['axis_text']})
        p1.getAxis('left').setPen(COLORS['axis_line'])
        p1.getAxis('left').setTextPen(COLORS['axis_text'])
        # Disable SI prefix
        p1.getAxis('left').enableAutoSIPrefix(False)

        # Restrict View: Time > 0, Penalty Sum > 1 (Log 0)
        p1.setLimits(xMin=0, yMin=0)

        self.curve_obj = p1.plot(name="Penalty Sum", pen=pg.mkPen(COLORS['graph_obj'], width=3))

        # Axis 2: Penalties (Right, Linear)
        self.vb2 = pg.ViewBox()
        self.vb2.setMouseEnabled(x=False, y=False) # Disable interaction on secondary axis
        p1.showAxis('right')
        p1.scene().addItem(self.vb2)
        p1.getAxis('right').linkToView(self.vb2)
        self.vb2.setXLink(p1)

        # Explicitly disable Log Mode for the Right Axis
        p1.getAxis('right').setLogMode(False)
        # Style Right Axis (Magenta)
        # Style Right Axis
        p1.getAxis('right').setLabel('Penalties', color=COLORS['danger'])
        p1.getAxis('right').setPen(COLORS['danger'])
        p1.getAxis('right').setTextPen(COLORS['danger'])

        # Enable Auto-Range for the secondary ViewBox
        self.vb2.enableAutoRange(axis=pg.ViewBox.YAxis)
        # Restrict View: Time > 0, Penalties > 0
        self.vb2.setLimits(xMin=0, yMin=0)

        self.curve_pen = pg.PlotCurveItem(pen=pg.mkPen(COLORS['danger'], width=2, style=Qt.PenStyle.DashLine), name="Penalties")
        self.vb2.addItem(self.curve_pen)

        # Manually add to legend
        self.legend.addItem(self.curve_pen, "Penalties")

        def updateViews():
            # p1.getAxis('right').linkedViewChanged(p1.vb, self.vb2.XAxis) # INCORRECT: Caused TypeError
            self.vb2.setGeometry(p1.vb.sceneBoundingRect())
            self.vb2.linkedViewChanged(p1.vb, self.vb2.XAxis)

        updateViews()
        p1.vb.sigResized.connect(updateViews)

        graph_layout.addWidget(self.plot_widget)
        self.addTab(self.tab_graph, "Solver Progress")

        # TAB 2: Effort Chart (SVG)
        self.tab_effort = QWidget()
        self.effort_layout = QVBoxLayout(self.tab_effort)

        self.effort_svg_widget = SvgViewer()
        self.effort_layout.addWidget(self.effort_svg_widget)

        self.addTab(self.tab_effort, "Effort Chart")

        # TAB 3: Assignments
        self.tab_assign = QWidget()
        assign_layout = QVBoxLayout(self.tab_assign)
        self.tree_assign = QTreeWidget()
        self.tree_assign.setHeaderLabels(["Person / Task", "Method", "Detail"])
        self.tree_assign.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree_assign.setSortingEnabled(True)
        self.tree_assign.setColumnWidth(0, 300)
        self.tree_assign.setColumnWidth(1, 100)
        assign_layout.addWidget(self.tree_assign)
        self.btn_alternatives = QPushButton("Check alternatives for selected task")
        self.btn_alternatives.clicked.connect(self.open_assignment_alternatives)
        assign_layout.addWidget(self.btn_alternatives)
        self.tree_assign.itemDoubleClicked.connect(self.open_assignment_alternatives)
        self.addTab(self.tab_assign, "Assignments")

        self.tab_alternatives = AlternativesPanel(self.data_dir, self.results_dir)
        self.addTab(self.tab_alternatives, "Alternatives")

        # TAB 4: Penalties
        self.tab_penalties = QWidget()
        pen_layout = QVBoxLayout(self.tab_penalties)
        self.tree_pen = QTreeWidget()
        self.tree_pen.setHeaderLabels(["Rule", "Person", "Cost", "Details"])
        self.tree_pen.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree_pen.setSortingEnabled(True)
        pen_layout.addWidget(self.tree_pen)
        self.addTab(self.tab_penalties, "Penalties")

        # TAB 5: Daily Workloads
        self.tab_workload = QWidget()
        workload_layout = QVBoxLayout(self.tab_workload)
        self.tree_workload = QTreeWidget()
        self.tree_workload.setHeaderLabels(["Task Combination", "Occurrences", "Total Timespan", "Details", "Action"])
        self.tree_workload.setSortingEnabled(True)
        self.tree_workload.setColumnWidth(0, 400)
        self.tree_workload.setColumnWidth(1, 100)
        self.tree_workload.setColumnWidth(2, 120)
        self.tree_workload.setColumnWidth(4, 60)
        workload_layout.addWidget(self.tree_workload)
        self.addTab(self.tab_workload, "Daily Workload")

    def log(self, text, color=None):
        self.message.emit(text, color or COLORS['text_primary'])

    def load_schedule(self, prefix, config):
        self.prefix = prefix
        self.config = config
        self.load_results()

    def start_progress(self, prefix):
        self.prefix = prefix
        self.times = []
        self.objs = []
        self.pens = []
        self.curve_obj.setData([], [])
        self.curve_pen.setData([], [])
        self.solve_start_time = None
        self.last_effort_mtime = 0
        self.setCurrentWidget(self.tab_graph)

    def stop_progress(self):
        self.timer.stop()

    def shutdown(self):
        self.stop_progress()
        self.tab_alternatives.shutdown()

    def closeEvent(self, event):
        self.shutdown()
        super().closeEvent(event)

    def load_approved_workloads(self):
        path = self.data_dir / "approved_workloads.json"
        if path.exists():
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    return set(tuple(tuple(x) for x in item) for item in data)
            except Exception:
                return set()
        return set()

    def save_approved_workloads(self):
        path = self.data_dir / "approved_workloads.json"
        data = [list(list(x) for x in item) for item in self.approved_workloads]
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=4, ensure_ascii=False)

    def approve_combination(self, comb_key):
        self.approved_workloads.add(comb_key)
        self.save_approved_workloads()
        self.load_results()

    def load_alternatives(self):
        prefix = self.prefix
        self.tab_alternatives.load_schedule(prefix)

    def open_assignment_alternatives(self, item=None, column=0):
        if not isinstance(item, QTreeWidgetItem):
            item = self.tree_assign.currentItem()
        target_id = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        self.load_alternatives()
        if target_id:
            self.tab_alternatives.select_task(target_id)
        self.setCurrentWidget(self.tab_alternatives)

    def update_graph(self, data):
        # Initialize timer on first data point
        if self.solve_start_time is None:
            # Sync local time to the solver's reported time
            # So if solver says "Time = 3.0s", we set start_time to 3.0s ago.
            self.solve_start_time = time.time() - data['time']
            self.timer.start(50)

        self.times.append(data['time'])
        self.objs.append(data['objective'])
        self.pens.append(data['penalties'])
        self.curve_obj.setData(self.times, self.objs)
        self.curve_pen.setData(self.times, self.pens)

        prefix = self.prefix

        # --- Update Effort Chart ---
        try:
            chart_path = result_file(self.results_dir, prefix, "effort_chart", "svg")
            if chart_path.exists() and chart_is_current(self.results_dir, prefix):
                mtime = os.path.getmtime(chart_path)
                if mtime > self.last_effort_mtime:
                    self.last_effort_mtime = mtime
                    self.effort_svg_widget.load(str(chart_path))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass

    def update_live_time(self):
        if not self.solve_start_time:
            return

        elapsed = time.time() - self.solve_start_time

        # Extend the X-axis view to accommodate current time
        p1 = self.plot_widget.getPlotItem()

        # If we have data, we want to see it, but also seeing the empty space where search is happening
        current_max = max(elapsed, 1.0)
        min_x = 0
        if self.times:
            current_max = max(current_max, max(self.times))
            # Start the graph at the first solution time to avoid "mid-air" gap
            min_x = self.times[0]

        p1.setXRange(min_x, current_max, padding=0)

    def load_results(self):
        self.load_errors = []
        components = (
            ('Alternatives', self.load_alternatives, None),
            ('Effort chart', self._load_chart, None),
            ('Assignments', self._load_assignments, self.tree_assign),
            ('Penalties', self._load_penalties, self.tree_pen),
            ('Daily workloads', self._load_workloads, self.tree_workload),
        )
        for name, load, tree in components:
            try:
                load()
            except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as error:
                self.load_errors.append(f'{name}: {error}')
                self.log(f'Could not load {name}: {error}. Run Search to rebuild the report.', COLORS['danger'])
                if tree is not None:
                    tree.clear()
                    item = QTreeWidgetItem(tree, ['Report unavailable', str(error)])
                    item.setForeground(0, QColor(COLORS['danger']))
                    item.setToolTip(0, 'Run Search to rebuild the report.')
                elif name == 'Effort chart':
                    self.effort_svg_widget.hide()

    def _load_chart(self):
        prefix = self.prefix
        # Look for SVG
        chart_path = result_file(self.results_dir, prefix, "effort_chart", "svg")
        if chart_path.exists() and chart_is_current(self.results_dir, prefix):
            self.effort_svg_widget.load(str(chart_path))
            self.effort_svg_widget.show()
        else:
            # Fallback text since QSvgWidget doesn't setText
            self.effort_svg_widget.hide()
            self.log("Current effort chart is not available.", "orange")

    def _load_assignments(self):
        prefix = self.prefix
        # 2. Load Assignments (by Person)
        assign_path = result_file(self.results_dir, prefix, "assignments_by_person")

        self.tree_assign.clear()
        if assign_path.exists():
            with open(assign_path, 'r', encoding='utf-8') as f:
                data = json.load(f)

            for person, info in data.items():
                p_item = AssignmentSortItem(self.tree_assign)
                p_item.setText(0, person)
                # Calculate total tasks helper
                tasks = info.get("assignments", [])
                p_item.setText(2, f"{len(tasks)} Tasks")

                for task in tasks:
                    t_item = AssignmentSortItem(p_item)
                    t_item.setData(0, Qt.ItemDataRole.UserRole, task.get('group_id'))
                    txt = f"[{task.get('role', '?')}] {task.get('group_name','')}"
                    method = task.get('method', 'automatic') # default to automatic if missing
                    week = int(task.get('week') or 0)
                    day = task.get('day')
                    detail = f"W{week}" + (f" {day}" if day else "")
                    t_item.setText(0, txt)
                    t_item.setText(1, method)
                    t_item.setText(2, detail)

                    # Store sort key: (week, day_num)
                    day_num = DAY_NUM_MAP.get(day, 0)
                    t_item.setData(2, Qt.ItemDataRole.UserRole, (week, day_num))

            self.tree_assign.expandAll()

            # Default Sort: Person (Col 0) Ascending
            # The custom class ensures tasks are sorted chronologically within each person.
            self.tree_assign.sortItems(0, Qt.SortOrder.AscendingOrder)

    def _load_penalties(self):
        prefix = self.prefix
        # 3. Load Penalties
        pen_path = result_file(self.results_dir, prefix, "penalties")
        self.tree_pen.clear()
        if pen_path.exists():
            with open(pen_path, 'r', encoding='utf-8') as f:
                data = json.load(f)

            # Determine top 3 tiers threshold
            # Solver uses ratio=10. Costs are 10^(N-1), 10^(N-2), ...
            # We want to highlight the top 3 absolute tiers defined by the ladder structure.
            ladder = self.config.get("ladder", getattr(self, "DEFAULT_LADDER", []))
            # Fallback if DEFAULT_LADDER isn't on self but global
            if not ladder:
                ladder = DEFAULT_LADDER

            n = len(ladder)
            # Threshold is the 3rd highest cost.
            # 1st: 10^(n-1)
            # 2nd: 10^(n-2)
            # 3rd: 10^(n-3)
            # So if cost >= 10^(n-3), it's in the top 3.
            # Handle short ladders (n < 3)
            exponent = max(0, n - 3)
            threshold = 10 ** exponent

            for p in data:
                item = NumericSortItem(self.tree_pen)
                item.setText(0, p.get('rule', ''))
                item.setText(1, p.get('person_name') or 'Group')
                cost = p.get('cost', 0)
                item.setText(2, str(cost))
                item.setText(3, str(p.get('details', '')))

                # Color code top 3 tiers
                if cost >= threshold:
                    item.setForeground(2, QColor(COLORS['danger']))
                    # Also color the rule name for visibility?
                    item.setForeground(0, QColor(COLORS['danger']))

            # Default Sort: Cost (Col 2) Descending
            self.tree_pen.sortItems(2, Qt.SortOrder.DescendingOrder)

    def _load_workloads(self):
        prefix = self.prefix
        assign_path = result_file(self.results_dir, prefix, "assignments_by_person")
        # 4. Aggregate Daily Workloads
        self.tree_workload.clear()

        # Load tasks/groups for slot lookup
        tasks_path = self.data_dir / "processed" / f"{prefix}_tasks.json"
        groups_path = self.data_dir / "processed" / f"{prefix}_groups.json"
        group_id_to_slot = {}
        if tasks_path.exists() and groups_path.exists():
            try:
                with open(tasks_path, 'r', encoding='utf-8') as f:
                    tasks_data = json.load(f)
                task_id_to_slot = {t['id']: t.get('time_slot') for t in tasks_data}

                with open(groups_path, 'r', encoding='utf-8') as f:
                    groups_data = json.load(f)
                for g in groups_data:
                    if g.get('tasks'):
                        first_task_id = g['tasks'][0][0]
                        group_id_to_slot[g['id']] = task_id_to_slot.get(first_task_id)
            except Exception as e:
                raise ValueError(f"Could not load workload task details: {e}") from e

        if assign_path.exists():
            with open(assign_path, 'r', encoding='utf-8') as f:
                data = json.load(f)

            combinations = {}
            for person, info in data.items():
                person_tasks = info.get("assignments", [])
                by_day = defaultdict(list)
                for t in person_tasks:
                    day_val = t.get('day')
                    by_day[(t.get('week', 0), day_val)].append(t)

                for (week, day), tasks_on_day in by_day.items():
                    if day is None: continue # Ignore null days
                    if len(tasks_on_day) > 1:
                        # Collection of (name, slot)
                        items = []
                        for t in tasks_on_day:
                            gid = t.get('group_id')
                            slot = group_id_to_slot.get(gid)
                            items.append((t.get('group_name', 'Unknown'), slot))

                        items.sort() # Sort by name
                        comb_key = tuple(items)

                        if comb_key in self.approved_workloads:
                            continue

                        if comb_key not in combinations:
                            combinations[comb_key] = {"count": 0, "examples": []}

                        combinations[comb_key]["count"] += 1
                        if person not in combinations[comb_key]["examples"] and len(combinations[comb_key]["examples"]) < 5:
                            combinations[comb_key]["examples"].append(person)

            def calculate_union_hours(items):
                if any(s == "All" for _, s in items):
                    return "All"
                ranges = []
                for name, s in items:
                    if s in TIME_SLOT_TO_HOURS:
                        ranges.append(list(TIME_SLOT_TO_HOURS[s]))
                if not ranges: return "0.0h"
                ranges.sort()
                merged = []
                if ranges:
                    merged.append(ranges[0])
                    for curr in ranges[1:]:
                        prev = merged[-1]
                        if curr[0] <= prev[1]:
                            prev[1] = max(prev[1], curr[1])
                        else:
                            merged.append(curr)
                total = sum(r[1]-r[0] for r in merged)
                return f"{float(total)}h"

            # Populate Tree
            for comb, info in combinations.items():
                # comb is tuple of (name, slot)
                names = [x[0] for x in comb]
                parent = NumericSortItem(self.tree_workload)
                parent.setText(0, " + ".join(names))
                parent.setText(1, str(info["count"]))

                duration_str = calculate_union_hours(comb)
                parent.setText(2, duration_str)

                examples_str = ", ".join(info["examples"])
                if info["count"] > len(info["examples"]):
                    examples_str += "..."
                parent.setText(3, f"Instances: {examples_str}")

                # Add approval button
                btn_approve = QToolButton()
                btn_approve.setText("✓")
                btn_approve.setToolTip("Mark as approved and hide")
                btn_approve.setFixedSize(40, 24)
                # Use a closure for the signal
                btn_approve.clicked.connect(lambda checked, c=comb: self.approve_combination(c))
                self.tree_workload.setItemWidget(parent, 4, btn_approve)

                # Add child rows for constituent tasks
                for name, slot in comb:
                    child = QTreeWidgetItem(parent)
                    child.setText(0, f"  • {name}")
                    child.setText(2, f"{slot if slot else '?'}")

            # Default Sort: Occurrences (Col 1) Descending
            self.tree_workload.sortItems(1, Qt.SortOrder.DescendingOrder)
