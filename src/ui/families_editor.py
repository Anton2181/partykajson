"""TaskFamilies configuration dialog."""

import json
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QAction, QColor, QFont
from PyQt6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDoubleSpinBox, QGroupBox, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QPushButton,
    QScrollArea, QSpinBox, QSplitter, QTabWidget, QTableWidget, QTableWidgetItem, QTextEdit,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..default_families import DEFAULT_FAMILIES
from ..runtime import DATA_DIR
from .theme import COLORS


class TaskFamiliesOverlay(QDialog):
    def __init__(self, parent=None, data_path=None):
        super().__init__(parent)
        self.setWindowTitle("Configure Families & Groups")
        if parent:
            w = max(1300, int(parent.width() * 0.95)) # Make it wide
            h = max(800, int(parent.height() * 0.9))
            self.resize(w, h)
        else:
            self.resize(1300, 800)

        self.setMinimumWidth(1100)

        self.data_path = Path(data_path) if data_path else (DATA_DIR / "task_families.json")
        self.data_dir = self.data_path.parent
        self.families_data = []
        self.all_tasks = set()
        self.current_group_ref = None # Reference to the dict object being edited

        # Main Layout (Vertical)
        self.layout_root = QVBoxLayout(self)

        # --- Main Splitter (2 Panes: Work Area | Source Area) ---
        self.splitter = QSplitter(Qt.Orientation.Horizontal)

        # === Left Pane (Work Area) ===
        # Vertical Layout:
        #   [ Hierarchy Tree ]
        #   [ Config | Assigned Tasks ]

        left_pane = QWidget()
        left_layout = QVBoxLayout(left_pane)
        left_layout.setContentsMargins(0, 0, 0, 0)

        # 1. Hierarchy Tree (Top)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabel("Hierarchy")
        self.tree.setWordWrap(True)
        self.tree.setUniformRowHeights(False)
        self.tree.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.itemSelectionChanged.connect(self.on_selection_changed)
        self.tree.itemChanged.connect(self.on_item_changed)

        # Tree Toolbar (Vertical on the right of tree)
        tree_btn_box = QVBoxLayout()
        tree_btn_box.setContentsMargins(0, 0, 0, 0) # Minimize margins
        tree_btn_box.addStretch() # Top align? Or center? User said "align right edges".
        # If we want alignment, typically center is safer or top.
        # Let's match the Transfer buttons which have stretch on top and bottom (Centered).

        self.btn_add_grp = QPushButton("+")
        self.btn_add_grp.setToolTip("Add Family or Group")
        self.btn_add_grp.clicked.connect(self.show_add_menu)
        self.btn_add_grp.setFixedWidth(40)
        self.btn_add_grp.setStyleSheet("padding: 0px; font-size: 18px; font-weight: bold;")

        self.btn_del_grp = QPushButton("-")
        self.btn_del_grp.setToolTip("Delete Item")
        self.btn_del_grp.clicked.connect(self.delete_item)
        self.btn_del_grp.setFixedWidth(40)
        self.btn_del_grp.setStyleSheet("padding: 0px; font-size: 18px; font-weight: bold;")

        tree_btn_box.addWidget(self.btn_add_grp)
        tree_btn_box.addWidget(self.btn_del_grp)
        tree_btn_box.addStretch()

        # Combine Tree + Toolbar (Horizontal)
        tree_container = QWidget()
        tree_layout = QHBoxLayout(tree_container)
        tree_layout.setContentsMargins(0, 0, 0, 0)
        tree_layout.addWidget(self.tree)
        tree_layout.addLayout(tree_btn_box)

        # 2. Bottom Row (Config | Assigned)
        bottom_row = QWidget()
        bottom_layout = QHBoxLayout(bottom_row)
        bottom_layout.setContentsMargins(0, 0, 0, 0)

        # A. Config (Properties)
        self.props_widget = QScrollArea()
        self.props_widget.setWidgetResizable(True)
        props_inner = QWidget()
        self.props_layout = QVBoxLayout(props_inner)

        # Name
        name_row = QHBoxLayout()
        name_row.addWidget(QLabel("Group Name:"))
        self.edit_name = QLineEdit()
        self.edit_name.editingFinished.connect(self.save_name)
        name_row.addWidget(self.edit_name)
        self.props_layout.addLayout(name_row)

        # Unfilled Penalty Multiplier
        unf_row = QHBoxLayout()
        unf_row.addWidget(QLabel("Unfilled Penalty Multiplier:"))
        self.spin_unfilled_multiplier = QDoubleSpinBox()
        self.spin_unfilled_multiplier.setRange(0.0, 10.0)
        self.spin_unfilled_multiplier.setSingleStep(0.1)
        self.spin_unfilled_multiplier.valueChanged.connect(self.save_props)
        unf_row.addWidget(self.spin_unfilled_multiplier)
        self.props_layout.addLayout(unf_row)

        # Counts
        cnt_box = QGroupBox("Role Counts")
        cnt_row = QHBoxLayout(cnt_box)
        cnt_row.addWidget(QLabel("Leader:"))
        self.spin_leader = QSpinBox()
        self.spin_leader.setRange(0, 10)
        self.spin_leader.valueChanged.connect(self.save_props)
        cnt_row.addWidget(self.spin_leader)

        cnt_row.addWidget(QLabel("Follower:"))
        self.spin_follower = QSpinBox()
        self.spin_follower.setRange(0, 10)
        self.spin_follower.valueChanged.connect(self.save_props)
        cnt_row.addWidget(self.spin_follower)

        cnt_row.addWidget(QLabel("Any:"))
        self.spin_any = QSpinBox()
        self.spin_any.setRange(0, 10)
        self.spin_any.valueChanged.connect(self.save_props)
        cnt_row.addWidget(self.spin_any)
        self.props_layout.addWidget(cnt_box)

        # Priority
        self.props_layout.addWidget(QLabel("Priority Assignees:"))
        self.edit_priority = QTextEdit()
        self.edit_priority.setMaximumHeight(60)
        self.edit_priority.textChanged.connect(self.save_priority)
        self.props_layout.addWidget(self.edit_priority)

        # Exclusive
        self.props_layout.addWidget(QLabel("Mutually Exclusive:"))
        self.table_exclusive = QTableWidget()
        self.table_exclusive.setColumnCount(3)
        self.table_exclusive.setHorizontalHeaderLabels(["Group Name", "Hard", "Soft"])
        self.table_exclusive.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table_exclusive.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table_exclusive.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table_exclusive.verticalHeader().setVisible(False)
        self.table_exclusive.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table_exclusive.setMinimumHeight(200) # Expanded ~4x
        self.table_exclusive.itemChanged.connect(self.save_exclusive)
        self.props_layout.addWidget(self.table_exclusive)

        self.props_widget.setWidget(props_inner)
        bottom_layout.addWidget(self.props_widget, stretch=1)

        # B. Assigned Tasks
        assigned_box = QGroupBox("Group Tasks") # Renamed from "Group Tasks (Chosen)"
        assigned_layout = QVBoxLayout(assigned_box)

        self.lbl_time_req = QLabel("Time Required: N/A")
        self.lbl_time_req.setStyleSheet("color: #888; font-style: italic;")
        assigned_layout.addWidget(self.lbl_time_req)

        self.list_assigned = QListWidget()
        self.list_assigned.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list_assigned.setWordWrap(True)
        self.list_assigned.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        assigned_layout.addWidget(self.list_assigned)

        self.btn_remove_missing = QPushButton("Remove Missing Tasks")
        self.btn_remove_missing.setToolTip("Remove tasks from this group that are not in the current month's tasks list")
        self.btn_remove_missing.clicked.connect(self.remove_missing_tasks)
        self.btn_remove_missing.setStyleSheet(
            f"QPushButton {{ background-color: {COLORS['danger']}; color: white; border-radius: 4px; padding: 4px; font-weight: normal; }}"
            f"QPushButton:hover {{ background-color: #d17a7a; }}"
        )
        assigned_layout.addWidget(self.btn_remove_missing)

        bottom_layout.addWidget(assigned_box, stretch=1)

        # C. Transfer Buttons (Moved here, right of Assigned)
        btn_widget = QWidget()
        btn_layout = QVBoxLayout(btn_widget)
        btn_layout.setContentsMargins(0, 0, 0, 0) # Zero margins to remove padding
        btn_layout.addStretch()
        self.btn_add_task = QPushButton("←") # To Assigned (Left)
        self.btn_add_task.setToolTip("Add to Group")
        self.btn_add_task.clicked.connect(self.add_tasks_to_group)
        self.btn_add_task.setFixedWidth(40)
        self.btn_add_task.setStyleSheet("padding: 0px; font-size: 16px; font-weight: bold;")

        self.btn_remove_task = QPushButton("→") # To Available (Right)
        self.btn_remove_task.setToolTip("Remove from Group")
        self.btn_remove_task.clicked.connect(self.remove_tasks_from_group)
        self.btn_remove_task.setFixedWidth(40)
        self.btn_remove_task.setStyleSheet("padding: 0px; font-size: 16px; font-weight: bold;")

        btn_layout.addWidget(self.btn_add_task)
        btn_layout.addWidget(self.btn_remove_task)
        btn_layout.addStretch()
        bottom_layout.addWidget(btn_widget)

        # Assemble Left Pane
        left_layout.addWidget(tree_container, stretch=1)
        left_layout.addWidget(bottom_row, stretch=1)

        self.splitter.addWidget(left_pane)

        # === Right Pane (Source Area) ===
        # [ Available Tasks ]

        right_pane = QWidget()
        right_layout = QHBoxLayout(right_pane)
        right_layout.setContentsMargins(0, 0, 0, 0)

        # Available List
        avail_box = QGroupBox("Available Tasks (All known)")
        avail_layout = QVBoxLayout(avail_box)
        self.list_avail = QListWidget()
        self.list_avail.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list_avail.setWordWrap(True)
        self.list_avail.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        avail_layout.addWidget(self.list_avail)
        right_layout.addWidget(avail_box)

        self.splitter.addWidget(right_pane)

        # Set Ratios (Left Pane vs Right Pane)
        # Left Pane is wider (contains Tree and Config/Assigned)
        self.splitter.setStretchFactor(0, 2)
        self.splitter.setStretchFactor(1, 1)

        # Assembly
        self.tabs = QTabWidget()
        self.tabs.addTab(self.splitter, "Edit Groups")

        # Exclusivity List Tab
        matrix_widget = QWidget()
        matrix_layout = QVBoxLayout(matrix_widget)
        self.excl_list_table = QTableWidget()
        self.excl_list_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.excl_list_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.excl_list_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.excl_list_table.setColumnCount(3)
        self.excl_list_table.setHorizontalHeaderLabels(["Group 1", "Group 2", "Type"])
        self.excl_list_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.excl_list_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.excl_list_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.excl_list_table.setSortingEnabled(True)
        matrix_layout.addWidget(self.excl_list_table)

        self.btn_del_pair = QPushButton("Remove Selected Pair")
        self.btn_del_pair.clicked.connect(self.delete_pair)
        matrix_layout.addWidget(self.btn_del_pair)

        self.tabs.addTab(matrix_widget, "Exclusivity Pairs")

        self.tabs.currentChanged.connect(self.on_tab_changed)
        self.layout_root.addWidget(self.tabs)

        # Bottom Buttons
        btn_box = QHBoxLayout()

        restore_btn = QPushButton("Restore Defaults")
        restore_btn.clicked.connect(self.restore_defaults)

        btn_box.addWidget(restore_btn)
        btn_box.addStretch()

        save_btn = QPushButton("Save")
        save_btn.clicked.connect(self.accept)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)

        btn_box.addWidget(cancel_btn)
        btn_box.addWidget(save_btn)
        self.layout_root.addLayout(btn_box)

        self.load_data()

    def load_data(self):
        if self.data_path.exists():
            with open(self.data_path, 'r', encoding='utf-8') as f:
                self.families_data = json.load(f)

        # Harvest tasks
        self.all_tasks = set()
        for fam in self.families_data:
            for grp in fam.get("groups", []):
                for t in grp.get("tasks", []):
                    self.all_tasks.add(t)

        self.known_active_tasks = set()
        self.known_tasks_dict = {}

        # Determine prefix from penalty_config.json
        prefix = "january_2026"
        penalty_config_path = self.data_dir / "penalty_config.json"
        if penalty_config_path.exists():
            try:
                with open(penalty_config_path, 'r', encoding='utf-8') as f:
                    config = json.load(f)
                    scope = config.get("scope", {})
                    if "month" in scope and "year" in scope:
                        prefix = f"{scope['month'].lower()}_{scope['year']}"
                    else:
                        prefix = scope.get("prefix", "january_2026")
            except:
                pass

        # Load additional known tasks from processed/prefix_tasks.json
        tasks_path = self.data_dir / "processed" / f"{prefix}_tasks.json"
        if not tasks_path.exists():
            tasks_path = self.data_dir / "processed" / "tasks.json"

        if tasks_path.exists():
            try:
                with open(tasks_path, 'r', encoding='utf-8') as f:
                    tasks_data = json.load(f)
                    for t in tasks_data:
                        if "name" in t:
                            self.all_tasks.add(t["name"])
                            self.known_active_tasks.add(t["name"])
                            self.known_tasks_dict[t["name"]] = t
            except Exception as e:
                print(f"Error loading {tasks_path.name} in Families Overlay: {e}")

        self.populate_tree()
        self.enable_editor(False)
        self.update_matrix()

    def on_tab_changed(self, index):
        if index == 1:
            self.update_matrix()

    def update_matrix(self):
        # Build lookup for time slots
        group_times = {}
        for fam in self.families_data:
            for grp in fam.get("groups", []):
                g_name = grp.get("name")
                if not g_name:
                    continue

                time_slots = set()
                if hasattr(self, 'known_tasks_dict'):
                    for t in grp.get("tasks", []):
                        ts = self.known_tasks_dict.get(t, {}).get("time_slot")
                        if ts: time_slots.add(ts)

                if time_slots:
                    group_times[g_name] = f" ({', '.join(sorted(list(time_slots)))})"
                else:
                    group_times[g_name] = ""

        # Gather all pairs
        pairs = set()
        for fam in self.families_data:
            for grp in fam.get("groups", []):
                g1 = grp.get("name")
                if not g1:
                    continue
                for g2 in grp.get("exclusive", []):
                    # Canonical ordered pair to prevent duplicates
                    pair = tuple(sorted([g1, g2]) + ["Hard"])
                    pairs.add(pair)
                for g2 in grp.get("soft_exclusive", []):
                    pair = tuple(sorted([g1, g2]) + ["Soft"])
                    pairs.add(pair)

        sorted_pairs = sorted(list(pairs))

        self.excl_list_table.setSortingEnabled(False)
        self.excl_list_table.setRowCount(len(sorted_pairs))

        for row, (g1, g2, type_str) in enumerate(sorted_pairs):
            display_g1 = f"{g1}{group_times.get(g1, '')}"
            display_g2 = f"{g2}{group_times.get(g2, '')}"

            item1 = QTableWidgetItem(display_g1)
            item1.setData(Qt.ItemDataRole.UserRole, g1) # Store raw name for deletion

            item2 = QTableWidgetItem(display_g2)
            item2.setData(Qt.ItemDataRole.UserRole, g2) # Store raw name for deletion

            self.excl_list_table.setItem(row, 0, item1)
            self.excl_list_table.setItem(row, 1, item2)

            combo = QComboBox()
            combo.addItems(["Hard", "Soft"])
            combo.setCurrentText(type_str)
            combo.setProperty("g1", g1)
            combo.setProperty("g2", g2)
            combo.currentTextChanged.connect(self.on_excl_type_changed)
            self.excl_list_table.setCellWidget(row, 2, combo)

        self.excl_list_table.setSortingEnabled(True)

    def delete_pair(self):
        # We need to find the selected pair and remove the reciprocal exclusive links.
        selected = self.excl_list_table.selectedItems()
        if not selected:
            return

        row = selected[0].row()
        item1 = self.excl_list_table.item(row, 0)
        item2 = self.excl_list_table.item(row, 1)

        if not item1 or not item2: return

        g1 = item1.data(Qt.ItemDataRole.UserRole)
        g2 = item2.data(Qt.ItemDataRole.UserRole)

        if not g1 or not g2: return

        # Traverse JSON data and remove references
        for fam in self.families_data:
            for grp in fam.get("groups", []):
                name = grp.get("name")
                if name == g1:
                    if "exclusive" in grp and g2 in grp["exclusive"]:
                        grp["exclusive"].remove(g2)
                    if "soft_exclusive" in grp and g2 in grp["soft_exclusive"]:
                        grp["soft_exclusive"].remove(g2)
                elif name == g2:
                    if "exclusive" in grp and g1 in grp["exclusive"]:
                        grp["exclusive"].remove(g1)
                    if "soft_exclusive" in grp and g1 in grp["soft_exclusive"]:
                        grp["soft_exclusive"].remove(g1)

        self.update_matrix()

    def on_excl_type_changed(self, text):
        combo = self.sender()
        if not combo: return
        g1 = combo.property("g1")
        g2 = combo.property("g2")

        # Traverse JSON and swap logic
        for fam in self.families_data:
            for grp in fam.get("groups", []):
                name = grp.get("name")
                if name in (g1, g2):
                    other = g2 if name == g1 else g1
                    excl = set(grp.get("exclusive", []))
                    soft = set(grp.get("soft_exclusive", []))

                    if text == "Hard":
                        if other in soft: soft.remove(other)
                        excl.add(other)
                    else:
                        if other in excl: excl.remove(other)
                        soft.add(other)

                    grp["exclusive"] = list(excl)
                    grp["soft_exclusive"] = list(soft)

    def populate_tree(self):
        self.block_signals_tree(True)
        self.tree.clear()

        first_group_item = None

        for fam in self.families_data:
            fam_item = QTreeWidgetItem(self.tree)
            fam_item.setText(0, fam.get("name", "Unnamed Family"))
            fam_item.setData(0, Qt.ItemDataRole.UserRole, ("FAMILY", fam))
            fam_item.setFlags(fam_item.flags() | Qt.ItemFlag.ItemIsEditable)

            # Styling for Family
            font = QFont()
            font.setBold(True)
            fam_item.setFont(0, font)
            fam_item.setBackground(0, QColor(COLORS['surface_hover']))

            for grp in fam.get("groups", []):
                grp_item = QTreeWidgetItem(fam_item)
                grp_item.setText(0, grp.get("name", "Unnamed Group"))
                grp_item.setData(0, Qt.ItemDataRole.UserRole, ("GROUP", grp))
                grp_item.setFlags(grp_item.flags() | Qt.ItemFlag.ItemIsEditable)

                if not first_group_item:
                    first_group_item = grp_item

        self.tree.expandAll()
        self.block_signals_tree(False)

        # Auto-select first group if available
        if first_group_item:
            self.tree.setCurrentItem(first_group_item)

    def on_item_changed(self, item, column):
        role, data = item.data(0, Qt.ItemDataRole.UserRole)
        new_name = item.text(0)

        if role == "FAMILY":
            data["name"] = new_name
        elif role == "GROUP":
            data["name"] = new_name
            # If this is the currently edited group, update the form too
            if self.current_group_ref == data:
                self.edit_name.show() # Ensure visible
                self.edit_name.setText(new_name)

    def block_signals_tree(self, block):
        self.tree.blockSignals(block)

    def on_selection_changed(self):
        items = self.tree.selectedItems()
        if not items:
            self.enable_editor(False)
            return

        role, data = items[0].data(0, Qt.ItemDataRole.UserRole)
        if role == "GROUP":
            self.current_group_ref = data
            self.load_group_to_ui(data)
            self.enable_editor(True)
        else:
            self.enable_editor(False)

    def enable_editor(self, enabled):
        # Always keep available list enabled so user can browse
        self.list_avail.setEnabled(True)

        # Disable assignment actions and properties if no group selected
        self.list_assigned.setEnabled(enabled)
        self.btn_add_task.setEnabled(enabled)
        self.btn_remove_task.setEnabled(enabled)
        self.btn_remove_missing.setEnabled(enabled)
        # props_widget is now in middle layout, not right_splitter
        self.props_widget.setEnabled(enabled)

        if not enabled:
            self.list_assigned.clear()
            self.edit_name.clear()
            # Reset avail to all tasks when nothing selected
            self.list_avail.clear()
            for t in sorted(list(self.all_tasks)):
                item = QListWidgetItem(t)
                if hasattr(self, 'known_active_tasks') and t not in self.known_active_tasks:
                    item.setForeground(QColor(COLORS["danger"]))
                    item.setToolTip("Task not found in the current month's tasks list")
                self.list_avail.addItem(item)

    def load_group_to_ui(self, group_data):
        self.block_signals(True)

        # 1. Tasks
        self.list_avail.clear()
        self.list_assigned.clear()

        g_tasks = set(group_data.get("tasks", []))

        # Assigned
        time_slots = set()
        for t in group_data.get("tasks", []):
            item = QListWidgetItem(t)
            if hasattr(self, 'known_active_tasks') and t not in self.known_active_tasks:
                item.setForeground(QColor(COLORS["danger"]))
                item.setToolTip("Task not found in the current month's tasks list")
            self.list_assigned.addItem(item)

            if hasattr(self, 'known_tasks_dict') and t in self.known_tasks_dict:
                ts = self.known_tasks_dict[t].get("time_slot")
                if ts: time_slots.add(ts)

        if time_slots:
            self.lbl_time_req.setText(f"Time Required: {', '.join(sorted(list(time_slots)))}")
        else:
            self.lbl_time_req.setText("Time Required: N/A")

        # Available (All - Assigned)
        sorted_avail = sorted(list(self.all_tasks - g_tasks))
        for t in sorted_avail:
            item = QListWidgetItem(t)
            if hasattr(self, 'known_active_tasks') and t not in self.known_active_tasks:
                item.setForeground(QColor(COLORS["danger"]))
                item.setToolTip("Task not found in the current month's tasks list")
            self.list_avail.addItem(item)

        # 2. Props
        self.edit_name.setText(group_data.get("name", ""))
        self.spin_unfilled_multiplier.setValue(float(group_data.get("unfilled_multiplier", 1.0)))
        self.spin_leader.setValue(group_data.get("leader-group-count", 0))
        self.spin_follower.setValue(group_data.get("follower-group-count", 0))
        self.spin_any.setValue(group_data.get("any-group-count", 0))

        assignees = group_data.get("PriorityAssignees", [])
        self.edit_priority.setPlainText("\n".join(assignees))

        # 3. Exclusive Groups
        self.table_exclusive.setRowCount(0)
        current_excl = set(group_data.get("exclusive", []))
        current_soft_excl = set(group_data.get("soft_exclusive", []))

        row_idx = 0
        for fam in self.families_data:
            for grp in fam.get("groups", []):
                g_name = grp.get("name")
                if g_name == group_data.get("name") or not g_name:
                    continue

                self.table_exclusive.insertRow(row_idx)

                item_name = QTableWidgetItem(g_name)
                item_name.setFlags(Qt.ItemFlag.ItemIsEnabled)
                self.table_exclusive.setItem(row_idx, 0, item_name)

                item_hard = QTableWidgetItem()
                item_hard.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
                item_hard.setCheckState(Qt.CheckState.Checked if g_name in current_excl else Qt.CheckState.Unchecked)
                self.table_exclusive.setItem(row_idx, 1, item_hard)

                item_soft = QTableWidgetItem()
                item_soft.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
                item_soft.setCheckState(Qt.CheckState.Checked if g_name in current_soft_excl else Qt.CheckState.Unchecked)
                self.table_exclusive.setItem(row_idx, 2, item_soft)

                row_idx += 1

        self.block_signals(False)

    def block_signals(self, block):
        self.edit_name.blockSignals(block)
        self.spin_unfilled_multiplier.blockSignals(block)
        self.spin_leader.blockSignals(block)
        self.spin_follower.blockSignals(block)
        self.spin_any.blockSignals(block)
        self.edit_priority.blockSignals(block)
        self.table_exclusive.blockSignals(block)

    def add_tasks_to_group(self):
        if not self.current_group_ref: return
        items = self.list_avail.selectedItems()
        if not items: return

        current_tasks = self.current_group_ref.setdefault("tasks", [])
        for item in items:
            t_name = item.text()
            current_tasks.append(t_name)

        self.load_group_to_ui(self.current_group_ref) # Refresh

    def remove_tasks_from_group(self):
        if not self.current_group_ref: return
        items = self.list_assigned.selectedItems()
        if not items: return

        current_tasks = self.current_group_ref.get("tasks", [])
        for item in items:
            t_name = item.text()
            if t_name in current_tasks:
                current_tasks.remove(t_name)

        self.load_group_to_ui(self.current_group_ref)

    def remove_missing_tasks(self):
        if not self.current_group_ref: return
        current_tasks = self.current_group_ref.get("tasks", [])

        # Remove tasks that are not in known_active_tasks
        tasks_to_remove = [t for t in current_tasks if t not in self.known_active_tasks]

        if tasks_to_remove:
            for t in tasks_to_remove:
                current_tasks.remove(t)
            self.load_group_to_ui(self.current_group_ref)

    def save_name(self):
        if self.current_group_ref:
            self.current_group_ref["name"] = self.edit_name.text()
            # Need to refresh tree node text?
            self.populate_tree()
            # Re-select?
            # Complexity: Tree rebuild loses selection. Ideally find item and rename.
            # Simplified: Just keep data ref.

    def save_props(self):
        if not self.current_group_ref: return
        self.current_group_ref["unfilled_multiplier"] = self.spin_unfilled_multiplier.value()
        self.current_group_ref["leader-group-count"] = self.spin_leader.value()
        self.current_group_ref["follower-group-count"] = self.spin_follower.value()
        self.current_group_ref["any-group-count"] = self.spin_any.value()

    def save_priority(self):
        if not self.current_group_ref: return
        text = self.edit_priority.toPlainText()
        lines = [l.strip() for l in text.split('\n') if l.strip()]
        self.current_group_ref["PriorityAssignees"] = lines

    def save_exclusive(self, item):
        if not self.current_group_ref: return

        row = item.row()
        col = item.column()
        if col not in (1, 2): return

        name_item = self.table_exclusive.item(row, 0)
        if not name_item: return
        name = name_item.text()

        hard_item = self.table_exclusive.item(row, 1)
        soft_item = self.table_exclusive.item(row, 2)

        is_hard = (hard_item.checkState() == Qt.CheckState.Checked)
        is_soft = (soft_item.checkState() == Qt.CheckState.Checked)

        # Enforce mutual exclusivity between Hard and Soft checkboxes
        self.table_exclusive.blockSignals(True)
        if col == 1 and is_hard and is_soft:
            soft_item.setCheckState(Qt.CheckState.Unchecked)
            is_soft = False
        elif col == 2 and is_soft and is_hard:
            hard_item.setCheckState(Qt.CheckState.Unchecked)
            is_hard = False
        self.table_exclusive.blockSignals(False)

        excl = set(self.current_group_ref.get("exclusive", []))
        soft_excl = set(self.current_group_ref.get("soft_exclusive", []))

        if is_hard:
            excl.add(name)
        elif name in excl:
            excl.remove(name)

        if is_soft:
            soft_excl.add(name)
        elif name in soft_excl:
            soft_excl.remove(name)

        self.current_group_ref["exclusive"] = list(excl)
        self.current_group_ref["soft_exclusive"] = list(soft_excl)

        # Propagate to the target group (Bidirectional)
        target_group = None
        current_name = self.current_group_ref.get("name")

        for fam in self.families_data:
            for grp in fam.get("groups", []):
                if grp.get("name") == name:
                    target_group = grp
                    break
            if target_group: break

        if target_group and current_name:
            t_excl = set(target_group.get("exclusive", []))
            t_soft = set(target_group.get("soft_exclusive", []))

            if is_hard:
                t_excl.add(current_name)
            elif current_name in t_excl:
                t_excl.remove(current_name)

            if is_soft:
                t_soft.add(current_name)
            elif current_name in t_soft:
                t_soft.remove(current_name)

            target_group["exclusive"] = list(t_excl)
            target_group["soft_exclusive"] = list(t_soft)

    def show_add_menu(self):
        menu = QMenu(self)

        # Determine context
        items = self.tree.selectedItems()
        target_fam = None
        if items:
            role, data = items[0].data(0, Qt.ItemDataRole.UserRole)
            if role == "FAMILY":
                target_fam = data
            elif role == "GROUP":
                 for fam in self.families_data:
                    if data in fam.get("groups", []):
                        target_fam = fam
                        break

        # Actions
        action_fam = QAction("Add New Family", self)
        action_fam.triggered.connect(self.add_family)
        menu.addAction(action_fam)

        if target_fam:
            fam_name = target_fam.get('name', 'Family')
            action_grp = QAction(f"Add Group to '{fam_name}'", self)
            action_grp.triggered.connect(lambda: self.add_group_to_family(target_fam))
            menu.addAction(action_grp)

        menu.exec(self.btn_add_grp.mapToGlobal(self.btn_add_grp.rect().bottomLeft()))

    def add_family(self):
        new_fam = {
            "name": "New Family",
            "groups": []
        }
        self.families_data.append(new_fam)
        self.populate_tree()

        # Find the new item (last one) and start editing
        last_item = self.tree.topLevelItem(self.tree.topLevelItemCount() - 1)
        if last_item:
            self.tree.setCurrentItem(last_item)
            self.tree.editItem(last_item, 0)

    def add_group_to_family(self, target_fam):
        new_grp = {
            "name": "New Group",
            "tasks": [],
            "exclusive": [],
            "PriorityAssignees": [],
            "leader-group-count": 0,
            "follower-group-count": 0,
            "any-group-count": 0
        }
        target_fam.setdefault("groups", []).append(new_grp)
        self.populate_tree()

    def delete_item(self):
        items = self.tree.selectedItems()
        if not items: return

        role, data = items[0].data(0, Qt.ItemDataRole.UserRole)

        if role == "FAMILY":
            if data in self.families_data:
                self.families_data.remove(data)
        elif role == "GROUP":
            # Remove from parent
            for fam in self.families_data:
                if data in fam.get("groups", []):
                    fam["groups"].remove(data)
                    break

        self.populate_tree()
        self.enable_editor(False)

    def restore_defaults(self):
        import copy
        self.families_data = copy.deepcopy(DEFAULT_FAMILIES)
        self.populate_tree()
        self.enable_editor(False)

    def get_data(self):
        return self.families_data

    def accept(self):
        # Save to disk
        try:
            with open(self.data_path, 'w', encoding='utf-8') as f:
                json.dump(self.families_data, f, indent=4, ensure_ascii=False)
        except Exception as e:
            print(f"Error saving task families: {e}")

        super().accept()

