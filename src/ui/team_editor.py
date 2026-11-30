"""TeamMember configuration dialog."""

import json
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QCompleter, QDialog, QGroupBox, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QPushButton, QRadioButton, QSplitter, QTabWidget,
    QVBoxLayout, QWidget,
)

from ..default_team import DEFAULT_TEAM
from ..default_config import DEFAULT_PREFERRED_PAIRS
from ..runtime import DATA_DIR
from .theme import COLORS


class TeamMemberOverlay(QDialog):
    def __init__(self, config, parent=None, data_path=None):
        super().__init__(parent)
        self.setWindowTitle("Team Config")
        self.resize(1100, 700) # Increased from 900, 600
        self.setMinimumWidth(950)
        self.data_path = Path(data_path) if data_path else DATA_DIR / "team_members.json"
        self.data_dir = self.data_path.parent

        self.config_ref = config # Main app config (for preferred_pairs)
        self.team_data = []
        self.current_member = None

        # Load local copy of preferred pairs to edit (list of lists)
        self.preferred_pairs = list(self.config_ref.get("preferred_pairs", []))
        self.prohibited_pairs = list(self.config_ref.get("prohibited_pairs", []))

        self.setup_ui()
        self.load_data()

    def setup_ui(self):
        self.main_layout = QVBoxLayout(self)

        self.tabs = QTabWidget()
        self.tabs.tabBar().setDocumentMode(True)
        self.tabs.tabBar().setExpanding(True)
        self.main_layout.addWidget(self.tabs)

        # --- TAB 1: Roles & Details ---
        self.tab_roles = QWidget()
        self.setup_roles_tab()
        self.tabs.addTab(self.tab_roles, "Roles & Attributes")

        # --- TAB 2: Pairs Configuration ---
        self.tab_pairs = QWidget()
        self.setup_pairs_tab()
        self.tabs.addTab(self.tab_pairs, "Pairs Configuration")

        # Buttons
        bottom_box = QHBoxLayout()
        self.btn_restore = QPushButton("Restore Defaults")
        self.btn_restore.clicked.connect(self.restore_defaults)
        bottom_box.addWidget(self.btn_restore)
        bottom_box.addStretch()

        btn_save = QPushButton("Save")
        btn_save.clicked.connect(self.accept)
        bottom_box.addWidget(btn_save)

        self.main_layout.addLayout(bottom_box)

    def setup_roles_tab(self):
        layout = QVBoxLayout(self.tab_roles)

        # Splitter: List | Form
        splitter = QSplitter(Qt.Orientation.Horizontal)

        # Left: List
        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(0,0,0,0)

        self.list_members = QListWidget()
        self.list_members.itemSelectionChanged.connect(self.on_selection_changed)
        left_layout.addWidget(self.list_members)

        splitter.addWidget(left_widget)

        # Right: Form
        self.right_widget = QWidget()
        right_layout = QVBoxLayout(self.right_widget)
        right_layout.setContentsMargins(10, 0, 0, 0)

        # Name
        form_layout = QVBoxLayout()
        form_layout.addWidget(QLabel("Name:"))
        self.edit_name = QLineEdit()
        self.edit_name.setReadOnly(True) # Name is immutable
        # self.edit_name.editingFinished.connect(self.save_current) # No editing
        form_layout.addWidget(self.edit_name)

        # Role
        group_role = QGroupBox("Primary Role")
        vbox_role = QVBoxLayout(group_role)
        self.rb_leader = QRadioButton("Leader")
        self.rb_follower = QRadioButton("Follower")
        self.rb_group = QButtonGroup(self)
        self.rb_group.addButton(self.rb_leader)
        self.rb_group.addButton(self.rb_follower)

        # Connect toggled to save
        self.rb_leader.toggled.connect(self.save_current)
        self.rb_follower.toggled.connect(self.save_current) # Redundant if exclusive, but safe

        vbox_role.addWidget(self.rb_leader)
        vbox_role.addWidget(self.rb_follower)
        form_layout.addWidget(group_role)

        form_layout.addWidget(QLabel("Teaching role:"))
        self.teaching_role_combo = QComboBox()
        self.teaching_role_combo.addItem("Teacher", "teacher")
        self.teaching_role_combo.addItem("Assistant", "assistant")
        self.teaching_role_combo.setToolTip("In Teaching groups, an assistant must be paired with a teacher.")
        self.teaching_role_combo.currentIndexChanged.connect(self.save_current)
        form_layout.addWidget(self.teaching_role_combo)

        # Flags
        self.cb_both = QCheckBox("Can do Both")
        self.cb_both.toggled.connect(self.save_current)
        form_layout.addWidget(self.cb_both)

        self.cb_locked = QCheckBox("Locked (no automatic assignments)")
        self.cb_locked.toggled.connect(self.save_current)
        form_layout.addWidget(self.cb_locked)

        form_layout.addStretch()
        right_layout.addLayout(form_layout)

        # Initially disabled
        self.right_widget.setEnabled(False)

        splitter.addWidget(self.right_widget)

        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 2)

        layout.addWidget(splitter)

    def setup_pairs_tab(self):
        layout = QHBoxLayout(self.tab_pairs)
        layout.setSpacing(20)

        # --- Left Col: Preferred Pairs ---
        pref_col = QVBoxLayout()
        pref_col.addWidget(QLabel("Existing Preferred Pairs:"))
        self.list_pairs = QListWidget()
        pref_col.addWidget(self.list_pairs)

        btn_del_pair = QPushButton("Remove Selected Preferred Pair")
        btn_del_pair.clicked.connect(self.remove_pair)
        pref_col.addWidget(btn_del_pair)

        pref_col.addWidget(QLabel("Add New Preferred Pair:"))
        add_box = QGroupBox()
        add_layout = QHBoxLayout(add_box)
        self.edit_p1 = QLineEdit()
        self.edit_p1.setPlaceholderText("Person A")
        self.edit_p2 = QLineEdit()
        self.edit_p2.setPlaceholderText("Person B")
        btn_add = QPushButton("Add")
        btn_add.clicked.connect(self.add_pair)
        add_layout.addWidget(self.edit_p1)
        add_layout.addWidget(QLabel("&"))
        add_layout.addWidget(self.edit_p2)
        add_layout.addWidget(btn_add)
        pref_col.addWidget(add_box)
        layout.addLayout(pref_col)

        # --- Right Col: Prohibited Pairs ---
        proh_col = QVBoxLayout()
        proh_col.addWidget(QLabel("Existing Prohibited Pairs:"))
        self.list_prohibited = QListWidget()
        self.list_prohibited.setStyleSheet("QListWidget { background-color: #ffe6e6; }")
        proh_col.addWidget(self.list_prohibited)

        btn_del_proh = QPushButton("Remove Selected Prohibited Pair")
        btn_del_proh.clicked.connect(self.remove_prohibited_pair)
        proh_col.addWidget(btn_del_proh)

        proh_col.addWidget(QLabel("Add New Prohibited Pair:"))
        add_box_proh = QGroupBox()
        add_layout_proh = QHBoxLayout(add_box_proh)
        self.edit_proh_p1 = QLineEdit()
        self.edit_proh_p1.setPlaceholderText("Person A")
        self.edit_proh_p2 = QLineEdit()
        self.edit_proh_p2.setPlaceholderText("Person B")
        btn_add_proh = QPushButton("Add")
        btn_add_proh.clicked.connect(self.add_prohibited_pair)
        add_layout_proh.addWidget(self.edit_proh_p1)
        add_layout_proh.addWidget(QLabel("!=="))
        add_layout_proh.addWidget(self.edit_proh_p2)
        add_layout_proh.addWidget(btn_add_proh)
        proh_col.addWidget(add_box_proh)
        layout.addLayout(proh_col)

    def update_completers(self):
        # Called after loading data
        names = sorted(list(self.available_names))
        completer = QCompleter(names)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)

        self.edit_p1.setCompleter(completer)
        self.edit_p2.setCompleter(completer)
        self.edit_proh_p1.setCompleter(completer)
        self.edit_proh_p2.setCompleter(completer)

    def populate_pairs_list(self):
        self.list_pairs.clear()
        for pair in self.preferred_pairs:
            if len(pair) >= 2:
                item = QListWidgetItem(f"{pair[0]} & {pair[1]}")
                item.setData(Qt.ItemDataRole.UserRole, pair) # Store actual list
                self.list_pairs.addItem(item)

        self.list_prohibited.clear()
        for pair in self.prohibited_pairs:
            if len(pair) >= 2:
                item = QListWidgetItem(f"{pair[0]} !== {pair[1]}")
                item.setData(Qt.ItemDataRole.UserRole, pair)
                self.list_prohibited.addItem(item)

    def add_pair(self):
        p1 = self.edit_p1.text().strip()
        p2 = self.edit_p2.text().strip()

        if not p1 or not p2:
            return

        if p1 == p2:
            return

        # Basic validation (optional: enforce known names)
        # We allow custom names but warn? Solver might fail if names don't match.
        # Ideally we only allow from available_names if populated.

        new_pair = [p1, p2]

        # Check duplicate
        # Order insensitive check?
        new_set = set(new_pair)
        for existing in self.preferred_pairs:
            if set(existing) == new_set:
                return # Already exists

        self.preferred_pairs.append(new_pair)
        self.populate_pairs_list()
        self.edit_p1.clear()
        self.edit_p2.clear()

    def remove_pair(self):
        items = self.list_pairs.selectedItems()
        if not items: return

        pair_data = items[0].data(Qt.ItemDataRole.UserRole)
        if pair_data in self.preferred_pairs:
            self.preferred_pairs.remove(pair_data)
            self.populate_pairs_list()

    def add_prohibited_pair(self):
        p1 = self.edit_proh_p1.text().strip()
        p2 = self.edit_proh_p2.text().strip()

        if not p1 or not p2 or p1 == p2:
            return

        new_pair = [p1, p2]
        new_set = set(new_pair)
        for existing in self.prohibited_pairs:
            if set(existing) == new_set:
                return # Already exists

        self.prohibited_pairs.append(new_pair)
        self.populate_pairs_list()
        self.edit_proh_p1.clear()
        self.edit_proh_p2.clear()

    def remove_prohibited_pair(self):
        items = self.list_prohibited.selectedItems()
        if not items: return

        pair_data = items[0].data(Qt.ItemDataRole.UserRole)
        if pair_data in self.prohibited_pairs:
            self.prohibited_pairs.remove(pair_data)
            self.populate_pairs_list()

    def load_data(self):
        # 1. Load Available Names from processed/tasks.json (Source of Truth)
        processed_tasks_path = self.data_dir / "processed" / "tasks.json"

        self.available_names = set()

        if processed_tasks_path.exists():
            try:
                with open(processed_tasks_path, 'r', encoding='utf-8') as f:
                    tasks_data = json.load(f)
                    # Extract all candidates
                    for t in tasks_data:
                         if "candidates" in t:
                             self.available_names.update(t["candidates"])
            except Exception as e:
                print(f"Error loading tasks.json: {e}")
        else:
             print("processed/tasks.json not found. Run download/convert step first.")
             # Fallback? Maybe empty list.

        # Update completers now that we have names
        self.update_completers()

        # 2. Load Config from team_members.json
        self.team_config = {} # Map name -> {role, both}
        if self.data_path.exists():
            try:
                with open(self.data_path, 'r', encoding='utf-8') as f:
                    raw_list = json.load(f)
                    for item in raw_list:
                        name = item.get("name")
                        if name:
                            item.setdefault("teaching_role", "teacher")
                            self.team_config[name] = item
            except Exception as e:
                print(f"Error loading team: {e}")
        else:
            self.restore_defaults() # This populates self.team_data, we need to convert to config
            # But restore_defaults logic is different now.
            # Let's just init empty if not found.
            pass

        self.populate_list()
        self.populate_pairs_list()

    def populate_list(self):
        self.list_members.clear()

        # Sort names
        sorted_names = sorted(self.available_names | set(self.team_config))

        for name in sorted_names:
            # Get config or default
            config = self.team_config.setdefault(name, {"name": name, "role": "follower", "both": False, "locked": False, "teaching_role": "teacher"})
            config.setdefault("teaching_role", "teacher")

            is_locked = config.get("locked", False)
            display_name = f"{name} 🔒" if is_locked else name
            item = QListWidgetItem(display_name)
            item.setData(Qt.ItemDataRole.UserRole, config)
            self.list_members.addItem(item)

        if self.list_members.count() > 0:
            self.list_members.setCurrentRow(0)

    def on_selection_changed(self):
        items = self.list_members.selectedItems()
        if not items:
            self.right_widget.setEnabled(False)
            self.current_member = None
            return

        self.right_widget.setEnabled(True)
        member = items[0].data(Qt.ItemDataRole.UserRole)
        self.current_member = member

        # Populate Form (block signals to prevent auto-save loop)
        self.block_signals(True)
        self.edit_name.setText(member.get("name", ""))

        # Role
        role = member.get("role", "follower").lower()
        if role == "leader":
            self.rb_leader.setChecked(True)
        else:
            self.rb_follower.setChecked(True)

        self.teaching_role_combo.setCurrentIndex(
            self.teaching_role_combo.findData(member.get("teaching_role", "teacher"))
        )

        # Both
        self.cb_both.setChecked(member.get("both", False))

        # Locked
        self.cb_locked.setChecked(member.get("locked", False))
        self.block_signals(False)

    def block_signals(self, block):
        self.edit_name.blockSignals(block)
        self.rb_leader.blockSignals(block)
        self.rb_follower.blockSignals(block)
        self.teaching_role_combo.blockSignals(block)
        self.cb_both.blockSignals(block)
        self.cb_locked.blockSignals(block)

    def save_current(self):
        if not self.current_member: return

        # Update Dictionary Object (which is shared/mutable)
        # Note: current_member is the dict stored in ItemData.
        # We need to make sure we update self.team_config too if it wasn't there.
        name = self.current_member["name"]

        if self.rb_leader.isChecked():
            self.current_member["role"] = "leader"
        else:
            self.current_member["role"] = "follower"

        self.current_member["both"] = self.cb_both.isChecked()
        self.current_member["teaching_role"] = self.teaching_role_combo.currentData()
        is_locked = self.cb_locked.isChecked()
        self.current_member["locked"] = is_locked

        # Ensure it's in the master config
        self.team_config[name] = self.current_member

        # Update list item display text
        items = self.list_members.selectedItems()
        if items:
            display_name = f"{name} 🔒" if is_locked else name
            items[0].setText(display_name)

    # Remove add_member / remove_member methods as they are no longer used
    def add_member(self): pass
    def remove_member(self): pass

    def restore_defaults(self):
        current_tab_idx = self.tabs.currentIndex()
        import copy

        if current_tab_idx == 0:
            # Tab 0: Roles & Attributes
            self.team_config = {}
            for item in DEFAULT_TEAM:
                name = item.get("name")
                if name:
                    self.team_config[name] = copy.deepcopy(item)
            self.populate_list()

        elif current_tab_idx == 1:
            # Tab 1: Preferred Pairs
            self.preferred_pairs = list(DEFAULT_PREFERRED_PAIRS)
            self.prohibited_pairs = []
            self.populate_pairs_list()

    def accept(self):
        # 1. Save Team Members to disk
        # Convert self.team_config map back to list
        export_list = list(self.team_config.values())

        try:
            with open(self.data_path, 'w', encoding='utf-8') as f:
                json.dump(export_list, f, indent=4, ensure_ascii=False)
        except Exception as e:
            print(f"Error saving team: {e}")

        # 2. Save Preferred & Prohibited Pairs to Main Config
        # self.config_ref is a reference to the main app's config dictionary
        self.config_ref["preferred_pairs"] = self.preferred_pairs
        self.config_ref["prohibited_pairs"] = self.prohibited_pairs

        super().accept()

