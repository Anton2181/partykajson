"""Priority configuration dialog."""

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QFont
from PyQt6.QtWidgets import (
    QAbstractItemView, QCheckBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QToolButton, QVBoxLayout, QWidget,
)

from ..default_config import DEFAULT_LADDER
from ..rule_descriptions import RULE_DESCRIPTIONS
from .theme import COLORS


class PriorityOverlay(QDialog):
    def __init__(self, config, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Configure Priorities")

        # Responsive sizing
        if parent:
            w = max(1000, int(parent.width() * 0.9)) # Increased base size
            h = max(500, int(parent.height() * 0.7)) # Reduced height
            self.resize(w, h)
        else:
            self.resize(1000, 500)

        self.setMinimumWidth(900)

        self.setModal(True)
        self.setStyleSheet(parent.styleSheet() if parent else "")

        self.ladder = list(config.get("ladder", []))
        self.disabled_rules = set(config.get("disabled_rules", []))

        self.layout = QVBoxLayout(self)

        # Instruction
        self.layout.addWidget(QLabel("Higher rules have larger weights; trade-offs are allowed. Use arrows to reorder and checkboxes to enable rules."))

        # Table
        self.table = QTableWidget()
        self.table.setColumnCount(5) # [Rank, Name, Description, Active, Move]
        self.table.setHorizontalHeaderLabels(["Rank", "Rule Name", "Description", "Active", "Move"])

        # Col 0: Rank
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 50)

        # Col 1: Name
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)

        # Col 2: Desc
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)

        # Col 3: Active (Checkbox)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(3, 60)

        # Col 4: Move Buttons
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(4, 70)

        self.table.setWordWrap(True)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setDragDropMode(QAbstractItemView.DragDropMode.NoDragDrop)

        self.populate_table()
        self.layout.addWidget(self.table)

        # Buttons
        btn_box = QHBoxLayout()
        restore_btn = QPushButton("Restore Defaults")
        restore_btn.clicked.connect(self.restore_defaults)
        save_btn = QPushButton("Save")
        save_btn.clicked.connect(self.accept)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)

        btn_box.addWidget(restore_btn)
        btn_box.addStretch()
        btn_box.addWidget(cancel_btn)
        btn_box.addWidget(save_btn)
        self.layout.addLayout(btn_box)

    def restore_defaults(self):
        self.ladder = list(DEFAULT_LADDER)
        self.disabled_rules = set()
        self.populate_table()

    def populate_table(self):
        self.table.setRowCount(0)

        # Calculate ranks (only for enabled rules)
        current_rank = 1

        for i, rule in enumerate(self.ladder):
            row = self.table.rowCount()
            self.table.insertRow(row)

            is_disabled = rule in self.disabled_rules

            # Style for disabled rows
            text_color = COLORS["text_secondary"] if is_disabled else COLORS["text_primary"]
            font = QFont()
            if is_disabled:
                font.setItalic(True)

            # 0. Rank
            rank_str = "-" if is_disabled else str(current_rank)
            rank_item = QTableWidgetItem(rank_str)
            rank_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            rank_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            rank_item.setForeground(QColor(text_color))
            rank_item.setFont(font)
            self.table.setItem(row, 0, rank_item)

            if not is_disabled:
                current_rank += 1

            # 1. Name
            name_item = QTableWidgetItem(rule)
            name_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            name_item.setForeground(QColor(text_color))
            name_item.setFont(font)
            self.table.setItem(row, 1, name_item)

            # 2. Description
            desc = RULE_DESCRIPTIONS.get(rule, "No description available.")
            desc_item = QTableWidgetItem(desc)
            desc_item.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            desc_item.setForeground(QColor(text_color))
            desc_item.setFont(font)
            self.table.setItem(row, 2, desc_item)

            # 3. Active Toggle
            # Using a centered checkbox widget
            chk_widget = QWidget()
            chk_layout = QHBoxLayout(chk_widget)
            chk_layout.setContentsMargins(0,0,0,0)
            chk_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

            chk = QCheckBox()
            chk.setChecked(not is_disabled)
            chk.toggled.connect(lambda checked, r=rule: self.toggle_rule(r, checked))

            chk_layout.addWidget(chk)
            self.table.setCellWidget(row, 3, chk_widget)

            # 4. Action Buttons
            cell_widget = QWidget()
            layout = QHBoxLayout(cell_widget)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(2)

            btn_up = QToolButton()
            btn_up.setText("▲")
            btn_up.setFixedSize(20, 20)
            btn_up.setToolTip("Move Up")
            btn_up.clicked.connect(lambda checked, idx=i: self.move_up(idx))
            if is_disabled: btn_up.setEnabled(False)

            btn_down = QToolButton()
            btn_down.setText("▼")
            btn_down.setFixedSize(20, 20)
            btn_down.setToolTip("Move Down")
            btn_down.clicked.connect(lambda checked, idx=i: self.move_down(idx))
            if is_disabled: btn_down.setEnabled(False)

            layout.addStretch()
            layout.addWidget(btn_up)
            layout.addWidget(btn_down)
            layout.addStretch()

            self.table.setCellWidget(row, 4, cell_widget)

    def toggle_rule(self, rule, checked):
        if checked:
            if rule in self.disabled_rules:
                self.disabled_rules.remove(rule)
        else:
            self.disabled_rules.add(rule)

        # Refresh to update ranks and styles
        # Save scroll position?
        scroll_val = self.table.verticalScrollBar().value()
        self.populate_table()
        self.table.verticalScrollBar().setValue(scroll_val)

    def move_up(self, index):
        if index > 0:
            item = self.ladder.pop(index)
            self.ladder.insert(index - 1, item)
            self.populate_table()
            self.table.selectRow(index - 1)

    def move_down(self, index):
        if index < len(self.ladder) - 1:
            item = self.ladder.pop(index)
            self.ladder.insert(index + 1, item)
            self.populate_table()
            self.table.selectRow(index + 1)

    def get_ladder(self):
        return self.ladder

    def get_disabled_rules(self):
        return list(self.disabled_rules)

