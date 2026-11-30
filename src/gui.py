#!/usr/bin/env python3
import sys
import json
from collections import defaultdict
import subprocess
import time
import platform
import shutil
import os
from pathlib import Path
import ctypes # For Windows Taskbar Icon

from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, 
    QLabel, QComboBox, QPushButton, QListWidget, QListWidgetItem, 
    QAbstractItemView, QSpinBox, QCheckBox, QSplitter, QTextEdit, 
    QFrame, QGroupBox, QScrollArea, QSizePolicy, QTabWidget,
    QTreeWidget, QTreeWidgetItem, QDoubleSpinBox, QDialog, QTableWidget, 
    QTableWidgetItem, QHeaderView, QToolButton, QLineEdit, QMenu, QRadioButton, QButtonGroup,
    QCompleter
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QSize, QRectF, QTimer
from PyQt6.QtGui import QIcon, QFont, QColor, QPixmap, QPainter, QAction
from datetime import datetime, timedelta
from PyQt6.QtSvg import QSvgRenderer  # For sharp vector rendering

import pyqtgraph as pg
pg.setConfigOptions(antialias=True)

# --- Constants & Paths ---
# --- Path Setup & Writability Check ---
try:
    from src.rule_descriptions import RULE_DESCRIPTIONS
except ImportError:
    from rule_descriptions import RULE_DESCRIPTIONS


# Inline definition to avoid import issues
class NumericSortItem(QTreeWidgetItem):
    def __lt__(self, other):
        column = self.treeWidget().sortColumn()
        key1 = self.text(column)
        key2 = other.text(column)
        
        # Attempt numeric conversion for sorting
        try:
            return float(key1) < float(key2)
        except ValueError:
            return key1 < key2

class AssignmentSortItem(QTreeWidgetItem):
    def __lt__(self, other):
        column = self.treeWidget().sortColumn()
        
        # Level 0: People (Top-level items have no parent)
        if self.parent() is None and other.parent() is None:
            if column == 2:
                # Sort by number of tasks if user clicks the "Detail" column header
                try:
                    n1 = int(self.text(2).split()[0])
                    n2 = int(other.text(2).split()[0])
                    return n1 < n2
                except (ValueError, IndexError):
                    pass
            # Default: sort people alphabetically by name (Col 0)
            return self.text(0).lower() < other.text(0).lower()
        
        # Level 1: Tasks (Items under a person)
        if self.parent() is not None and other.parent() is not None:
            # If sorting by Person/Task (Col 0) or Detail (Col 2), 
            # use the chronological sort key (week, day_num).
            if column == 0 or column == 2:
                v1 = self.data(2, Qt.ItemDataRole.UserRole)
                v2 = other.data(2, Qt.ItemDataRole.UserRole)
                if v1 is not None and v2 is not None:
                    return v1 < v2
            
            # Default to string sort for other columns (e.g., Method)
            return self.text(column).lower() < other.text(column).lower()

        return super().__lt__(other)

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

try:
    from default_families import DEFAULT_FAMILIES
except ImportError:
    try:
        from src.default_families import DEFAULT_FAMILIES
    except ImportError:
        DEFAULT_FAMILIES = []

try:
    from default_team import DEFAULT_TEAM
except ImportError:
    from src.default_team import DEFAULT_TEAM

DEFAULT_LADDER = [   'Unassigned Group',
    'Underworked Team Member (< Threshold)',
    'Intra-Week Cooldown (Same Week)',
    'Teaching/Assisting Preference',
    'Multi-Day Weekdays (e.g. Tue+Wed)',
    'Teaching/Assisting Equality',
    'Role Diversity (Assignments in each capable family)',
    'Preferred Pair',
    'Multi-Day General (Weekday+Sunday)',
    'Cooldown (Adjacent Weeks)',
    'Inefficient Day (< 2 Tasks)',
    'Effort Equalization']

DEFAULT_PREFERRED_PAIRS = [   ['Antoni Domanowski', 'Nina Andrzejczyk'],
    ['Sylwia Woźniak', 'Anna Kolomenkina'],
    ['Anna Kolomenkina', 'Sergey Reginya'],
    ['Antoni Domanowski', 'Milena Janczak']]

def is_writable(path):
    if not path.exists():
        return False # Or try to create it?
    return os.access(path, os.W_OK)

def setup_paths():
    base_dir = None
    if getattr(sys, 'frozen', False):
        if platform.system() == "Darwin":
            candidate = Path(sys.executable).parent.parent.parent.parent
        else:
            candidate = Path(sys.executable).parent
    else:
        candidate = Path(__file__).parent.parent

    # Check Writability (Fix for Mac Read-Only / Translocation)
    # We try to create a temp file to verify true write access
    try:
        test_file = candidate / ".write_test"
        with open(test_file, 'w') as f:
            f.write("test")
        os.remove(test_file)
        base_dir = candidate
        # print(f"[Startup] Base Directory is Writable: {base_dir}")
    except Exception as e:
        print(f"[Startup] Base Directory READ-ONLY ({e}). Failure fallback.")
        # Fallback to User Documents
        docs_dir = Path.home() / "Documents" / "PartykaSolverSaves"
        docs_dir.mkdir(parents=True, exist_ok=True)
        base_dir = docs_dir
        print(f"[Startup] Switched to Documents: {base_dir}")

    # Set CWD
    os.chdir(base_dir)
    
    # Ensure Data Structure Exists
    data_dir = base_dir / "data"
    data_dir.mkdir(exist_ok=True)
    (data_dir / "raw").mkdir(exist_ok=True)
    (data_dir / "processed").mkdir(exist_ok=True)
    (data_dir / "results").mkdir(exist_ok=True)

    # Initial Config Copy (If missing)
    # If we are frozen, we bundled defaults in _MEIPASS/data_defaults
    if getattr(sys, 'frozen', False):
        bundled_defaults = Path(sys._MEIPASS) / "data_defaults"
        if bundled_defaults.exists():
            for f in ["penalty_config.json", "team_members.json", "task_families.json"]:
                target = data_dir / f
                if not target.exists():
                    source = bundled_defaults / f
                    if source.exists():
                        shutil.copy2(source, target)
    
    return base_dir

BASE_DIR = setup_paths()

# Define Execution Python
if getattr(sys, 'frozen', False):
    VENV_PYTHON = sys.executable
else:
    # In source mode, we assume .venv is in the project root (parent of src)
    # NOT in the potentially redirected 'Documents' BASE_DIR
    PROJECT_ROOT = Path(__file__).parent.parent
    if platform.system() == "Windows":
        VENV_PYTHON = PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"
    else:
        VENV_PYTHON = PROJECT_ROOT / ".venv" / "bin" / "python"

# --- Dispatcher for Subprocesses in Frozen Mode ---
# If arguments are passed, we might be trying to run a script
if len(sys.argv) > 1 and sys.argv[1] == "--dispatch":
    import runpy
    script_name = sys.argv[2]
    script_args = sys.argv[3:]
    
    # Locate script inside the bundle
    # Source code IS bundled in _MEIPASS
    bundle_src = Path(sys._MEIPASS) / "src"
    target_script = bundle_src / script_name
    
    # Fake argv so the script sees its own args
    sys.argv = [str(target_script)] + script_args
    # Preserve CWD as BASE_DIR so script can find data
    
    # Run
    print(f"Dispatching {script_name}...")
    try:
        runpy.run_path(str(target_script), run_name="__main__")
    except Exception as e:
        print(f"Execution Error: {e}")
        sys.exit(1)
    sys.exit(0)

# Paths relative to the verified writable BASE_DIR
DATA_DIR = BASE_DIR / "data"
PROCESSED_DIR = DATA_DIR / "processed"
RESULTS_DIR = DATA_DIR / "results"
CONFIG_PATH = DATA_DIR / "penalty_config.json"
SRC_DIR = BASE_DIR / "src"
# If frozen, logic refers to SRC in bundle, but we don't use SRC_DIR much
# scripts use sys._MEIPASS logic usually.

# --- Styles ---
COLORS = {
    "bg": "#FDFCF8",
    "surface": "#FFFFFF",
    "surface_hover": "#FAFAFA",
    "text_primary": "#2D2A26",
    "text_secondary": "#6B665E",
    "border": "#EBE8E0",
    "accent_primary": "#E2B49A",
    "accent_secondary": "#A8C6A3",
    "accent_gold": "#DBCB96",
    "danger": "#E29A9A",
    "success": "#A8C6A3",
    "selection_bg": "#EBF8FF", 
    "selection_text": "#1565c0",
    "blue": "#4A90E2",
    "console_bg": "#FAFAFA",
    "chart_bg": "#FDFCF8",
    "axis_text": "#6B665E",
    "axis_line": "#EBE8E0",
    "graph_obj": "#FF9F43", # Nice Orange
    "graph_pen": "#EE5253"  # Stronger Red
}

LIGHT_THEME = f"""
QMainWindow {{
    background-color: {COLORS["bg"]};
    color: {COLORS["text_primary"]};
}}
QWidget {{
    background-color: {COLORS["bg"]};
    color: {COLORS["text_primary"]};
    font-family: '.AppleSystemUIFont';
    font-size: 14px;
}}
QGroupBox {{
    border: 1px solid {COLORS["border"]};
    border-radius: 12px;
    margin-top: 10px;
    font-weight: bold;
    background-color: {COLORS["surface"]};
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 5px;
    color: {COLORS["text_secondary"]};
}}
QPushButton {{
    background-color: {COLORS["accent_primary"]};
    color: {COLORS["text_primary"]};
    border: none;
    border-radius: 8px;
    padding: 8px 16px;
    font-weight: bold;
}}
QPushButton:hover {{
    background-color: {COLORS["accent_gold"]};
}}
QPushButton:pressed {{
    background-color: {COLORS["accent_secondary"]};
}}
QPushButton:disabled {{
    background-color: {COLORS["border"]};
    color: {COLORS["text_secondary"]};
}}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QListWidget, QTextEdit, QTreeWidget {{
    background-color: {COLORS["surface"]};
    border: 1px solid {COLORS["border"]};
    border-radius: 8px;
    padding: 4px;
    color: {COLORS["text_primary"]};
    selection-background-color: {COLORS["selection_bg"]};
    selection-color: {COLORS["selection_text"]};
}}
QListWidget::item {{
    padding: 4px;
    border-bottom: 1px solid {COLORS["border"]};
}}
QListWidget::item:selected {{
    background-color: {COLORS["selection_bg"]};
    color: {COLORS["selection_text"]};
}}
QScrollBar:vertical {{
    background-color: {COLORS["bg"]};
    width: 12px;
    margin: 0px;
}}
QScrollBar::handle:vertical {{
    background-color: {COLORS["border"]};
    min-height: 20px;
    border-radius: 6px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
    background: none;
}}
QScrollBar:horizontal {{
    background-color: {COLORS["bg"]};
    height: 12px;
    margin: 0px;
}}
QScrollBar::handle:horizontal {{
    background-color: {COLORS["border"]};
    min-width: 20px;
    border-radius: 6px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
    background: none;
}}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    background: none;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: none;
}}
QAbstractScrollArea::corner {{
    background: {COLORS["bg"]};
    border: none;
}}
QMenu {{
    background-color: {COLORS["surface"]};
    border: 1px solid {COLORS["border"]};
    border-radius: 8px;
    padding: 5px;
}}
QMenu::item {{
    padding: 8px 16px;
    border-radius: 4px;
}}
QMenu::item:selected {{
    background-color: {COLORS["selection_bg"]};
    color: {COLORS["selection_text"]};
}}
QTabWidget::pane {{ 
    border: 1px solid {COLORS["border"]}; 
    background-color: {COLORS["surface"]};
}}
QTabBar::tab {{
    background: {COLORS["surface"]};
    border: 1px solid {COLORS["border"]};
    border-bottom: none;
    padding: 8px 16px;
    color: {COLORS["text_secondary"]};
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    margin-right: 2px;
}}
QTabBar::tab:selected {{
    background: {COLORS["bg"]};
    color: {COLORS["text_primary"]};
    font-weight: bold;
    border-bottom: 2px solid {COLORS["accent_primary"]};
}}
QHeaderView::section {{
    background-color: {COLORS["surface_hover"]};
    padding: 6px;
    border: 1px solid {COLORS["border"]};
    color: {COLORS["text_secondary"]};
    font-weight: bold;
}}
QTreeWidget {{
    background-color: {COLORS["surface"]};
    alternate-background-color: {COLORS["surface_hover"]};
}}
QRadioButton {{
    color: {COLORS["text_primary"]};
    spacing: 8px;
    padding: 2px;
}}
QRadioButton::indicator {{
    width: 14px;
    height: 14px;
    border: 1px solid {COLORS["border"]};
    border-radius: 8px;
    background-color: {COLORS["surface"]};
}}
QRadioButton::indicator:checked {{
    background-color: {COLORS["accent_primary"]};
    border: 1px solid {COLORS["accent_primary"]};
}}
QRadioButton::indicator:unchecked:hover {{
    border: 1px solid {COLORS["accent_gold"]};
}}
"""

# --- Solver Worker Thread ---
class ScriptWorker(QThread):
    progress_signal = pyqtSignal(str) # Raw output line
    data_signal = pyqtSignal(dict)    # Parsed data for graph
    finished_signal = pyqtSignal()
    
    def __init__(self, script_name, args=None, parse_output=False):
        super().__init__()
        self.script_name = script_name
        self.args = args or []
        self.parse_output = parse_output
        self.is_running = True
        self.process = None

    def run(self):
        # Force unbuffered output to get real-time updates
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        
        if getattr(sys, 'frozen', False):
            # Dispatch to internal script
            # VENV_PYTHON is the app executable
            # Add -u manually if dispatch doesn't automatically imply it (it implies python execution)
            # Actually, we can't easily pass -u to the *internal* python interpreter of a frozen app 
            # via argv unless we handle it in our dispatch logic. 
            # But PYTHONUNBUFFERED env var should work.
            cmd = [str(VENV_PYTHON), "--dispatch", self.script_name] + self.args
        else:
            # Normal python execution
            cmd = [str(VENV_PYTHON), "-u", str(SRC_DIR / self.script_name)] + self.args
        
        try:
            self.process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, # Merge stderr
                text=True,
                env=env, # Pass env with PYTHONUNBUFFERED
                cwd=BASE_DIR, # EXPLICITLY set CWD to the writable directory
                bufsize=0 # Unbuffered pipe
            )
            
            for line in self.process.stdout:
                if not self.is_running:
                    break
                    
                line = line.strip()
                self.progress_signal.emit(line)
                
                if self.parse_output:
                    self._parse_solver_line(line)
                    
            self.process.wait()
            
        except Exception as e:
            self.progress_signal.emit(f"Error: {e}")
        finally:
            self.finished_signal.emit()

    def _parse_solver_line(self, line):
        # Format: "Solution X, time = Y s, objective = Z, penalties = W"
        if "objective =" in line:
            parts = line.split(',')
            try:
                obj_part = [p for p in parts if "objective =" in p][0]
                time_part = [p for p in parts if "time =" in p][0]
                pen_part = [p for p in parts if "penalties =" in p]
                
                objective = float(obj_part.split('=')[1].strip())
                time_val = float(time_part.split('=')[1].strip().replace('s',''))
                penalties = 0
                if pen_part:
                    penalties = int(pen_part[0].split('=')[1].strip())
                    
                self.data_signal.emit({
                    "time": time_val,
                    "objective": objective,
                    "penalties": penalties
                })
            except:
                pass

    def stop(self):
        self.is_running = False
        if self.process:
            self.process.terminate()

        if self.process:
            self.process.terminate()

class SvgViewer(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.renderer = QSvgRenderer()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # Scale aspect ratio correctly (contain)
        if not self.renderer.isValid():
            return
            
        s = self.size()
        w, h = s.width(), s.height()
        
        view_box = self.renderer.viewBox()
        vb_w = view_box.width()
        vb_h = view_box.height()
        
        if vb_w == 0 or vb_h == 0:
            return
            
        # Aspect Ratio logic
        scale = min(w / vb_w, h / vb_h)
        target_w = vb_w * scale
        target_h = vb_h * scale
        
        x = (w - target_w) // 2
        y = (h - target_h) // 2
        
        target_rect = QRectF(float(x), float(y), float(target_w), float(target_h))
        self.renderer.render(painter, target_rect)
        painter.end()

    def load(self, filename):
        self.renderer.load(filename)
        self.update()

# --- Priority Overlay ---
class PriorityOverlay(QDialog):
    def __init__(self, config, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Configure Priorities")
        
        # Responsive sizing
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
        self.layout.addWidget(QLabel("Drag and drop rows to reorder. Use checkbox to enable/disable rules."))
        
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

# --- Main Window ---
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
            
        self.data_path = Path(data_path) if data_path else (BASE_DIR / "data" / "task_families.json")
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
        penalty_config_path = DATA_DIR / "penalty_config.json"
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
        tasks_path = DATA_DIR / "processed" / f"{prefix}_tasks.json"
        if not tasks_path.exists():
            tasks_path = DATA_DIR / "processed" / "tasks.json"
            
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
        
class TeamMemberOverlay(QDialog):
    def __init__(self, config, parent=None, data_path=None):
        super().__init__(parent)
        self.setWindowTitle("Team Config")
        self.resize(1100, 700) # Increased from 900, 600
        self.setMinimumWidth(950)
        self.data_path = Path(data_path)
        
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
        # We need to access PROCESSED_DIR. Since this class is in gui.py, we might have access to globals?
        # Yes, BASE_DIR and DATA_DIR are global.
        processed_tasks_path = DATA_DIR / "processed" / "tasks.json"
        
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

class PartykaSolverApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.data_dir = DATA_DIR # Set data directory (Move to top)
        self.setWindowTitle("Partyka Assigner Script")
        
        # Windows Taskbar Icon Fix
        if platform.system() == "Windows":
            myappid = 'partyka.assigner.script.1.0' # Arbitrary ID
            try:
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(myappid)
            except Exception:
                pass

        # Set Window Icon (Check Data Dir first, then Base)
        icon_name = "PartykaIcon.png"
        icon_path = self.data_dir / icon_name
        if not icon_path.exists():
            icon_path = BASE_DIR / icon_name
            
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))
        self.resize(1200, 500) # Minimized height
        self.setStyleSheet(LIGHT_THEME)
        
        self.config = self.load_config()
        # self.data_dir = DATA_DIR # Moved to top
        self.worker = None
        self.solve_start_time = None
        self.timer = QTimer()
        self.timer.timeout.connect(self.update_live_time)
        
        self.approved_workloads = self.load_approved_workloads()
        self.setup_ui()
        
    def load_config(self):
        if CONFIG_PATH.exists():
            with open(CONFIG_PATH, 'r', encoding='utf-8') as f:
                return json.load(f)
        return {"ladder": [], "time_limit_seconds": 120, "effort_threshold": 8.0}

    def save_config(self):
        with open(CONFIG_PATH, 'w', encoding='utf-8') as f:
            json.dump(self.config, f, indent=4, ensure_ascii=False)

    def load_approved_workloads(self):
        path = DATA_DIR / "approved_workloads.json"
        if path.exists():
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    return set(tuple(tuple(x) for x in item) for item in data)
            except Exception:
                return set()
        return set()

    def save_approved_workloads(self):
        path = DATA_DIR / "approved_workloads.json"
        data = [list(list(x) for x in item) for item in self.approved_workloads]
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=4, ensure_ascii=False)

    def approve_combination(self, comb_key):
        self.approved_workloads.add(comb_key)
        self.save_approved_workloads()
        self.load_results()

    def setup_ui(self):
        main_widget = QWidget()
        self.setCentralWidget(main_widget)
        # Root Layout: Horizontal (Sidebar | Right Column)
        root_layout = QHBoxLayout(main_widget)
        root_layout.setContentsMargins(10, 10, 10, 10)
        root_layout.setSpacing(10)
        
        # --- LEFT SIDEBAR (Controls) ---
        sidebar_frame = QFrame()
        sidebar_frame.setFixedWidth(300)
        sidebar_layout = QVBoxLayout(sidebar_frame)
        sidebar_layout.setContentsMargins(0, 0, 0, 0)
        
        # 1. Config Section
        config_group = QGroupBox("Configuration")
        config_layout = QVBoxLayout()
        
        # Month/Year
        date_layout = QHBoxLayout()
        self.month_combo = QComboBox()
        self.month_combo.addItems(["January", "February", "March", "April", "May", "June", 
                                   "July", "August", "September", "October", "November", "December"])
        self.year_combo = QComboBox()
        self.year_combo.addItems([str(y) for y in range(2025, 2030)])
        
        # Calculate next month defaults
        now = datetime.now()
        # If we are in Dec (12), next month is 1. Year + 1.
        # Otherwise Month + 1, Year same.
        # QComboBox index is 0-based.
        
        # Simple math: (current_month_index + 1) % 12
        # current_month_index is now.month - 1
        current_month_index = now.month - 1
        target_month_index = (current_month_index + 1) % 12
        
        self.month_combo.setCurrentIndex(target_month_index)
        
        target_year = now.year
        if now.month == 12:
            target_year += 1
            
        # Dynamic year range: Current Year - 1 to +5
        # Ensure target_year is covered
        start_year = now.year - 1
        end_year = max(target_year + 2, now.year + 5)
        
        self.year_combo.clear()
        self.year_combo.addItems([str(y) for y in range(start_year, end_year)])
        self.year_combo.setCurrentText(str(target_year))
        
        date_layout.addWidget(self.month_combo)
        date_layout.addWidget(self.year_combo)
        
        # Connect signals
        self.month_combo.currentTextChanged.connect(self.update_config_values)
        self.year_combo.currentTextChanged.connect(self.update_config_values)
        
        config_layout.addLayout(date_layout)
        
        # Time Limit
        time_layout = QHBoxLayout()
        time_layout.addWidget(QLabel("Time Limit (s):"))
        self.time_spin = QSpinBox()
        self.time_spin.setRange(0, 86400) # 0 to 24 hours
        self.time_spin.setSpecialValueText("Infinity") # Display "Infinity" for 0
        self.time_spin.setValue(int(self.config.get("time_limit_seconds", 120)))
        self.time_spin.valueChanged.connect(self.update_config_values)
        time_layout.addWidget(self.time_spin)
        config_layout.addLayout(time_layout)

        # Effort Threshold
        thresh_layout = QHBoxLayout()
        thresh_layout.addWidget(QLabel("Effort Threshold:"))
        self.thresh_spin = QDoubleSpinBox()
        self.thresh_spin.setRange(0.0, 100.0)
        self.thresh_spin.setSpecialValueText("0 (Dynamic)")
        self.thresh_spin.setSingleStep(0.5)
        self.thresh_spin.setValue(float(self.config.get("effort_threshold", 8.0)))
        self.thresh_spin.valueChanged.connect(self.update_config_values)
        thresh_layout.addWidget(self.thresh_spin)
        config_layout.addLayout(thresh_layout)
        
        # Trigger initial save to ensure defaults (like auto-calculated date) are persisted
        self.update_config_values()
        
        config_group.setLayout(config_layout)
        sidebar_layout.addWidget(config_group)

        # Restore Defaults Button
        self.btn_defaults = QPushButton("Restore Defaults")
        self.btn_defaults.setStyleSheet(f"background-color: {COLORS['border']}; color: {COLORS['text_secondary']}; font-size: 12px; padding: 4px;")
        self.btn_defaults.clicked.connect(self.restore_defaults)
        
        config_layout.addWidget(self.btn_defaults)

        config_group.setLayout(config_layout)
        sidebar_layout.addWidget(config_group)

        # --- Advanced Setup (Ladder + Families) ---
        ladder_group = QGroupBox("Advanced Setup")
        ladder_layout = QVBoxLayout()
        
        btn_families = QPushButton("Configure Groups...")
        btn_families.clicked.connect(self.open_task_families_overlay)
        ladder_layout.addWidget(btn_families)

        btn_team = QPushButton("Configure Team...")
        btn_team.clicked.connect(self.open_team_overlay)
        ladder_layout.addWidget(btn_team)

        btn_ladder = QPushButton("Configure Priorities...")
        btn_ladder.clicked.connect(self.open_priority_overlay)
        ladder_layout.addWidget(btn_ladder)
        
        ladder_group.setLayout(ladder_layout)
        sidebar_layout.addWidget(ladder_group)

        # 3. Action Buttons
        actions_group = QGroupBox("Actions")
        actions_layout = QVBoxLayout()
        # 1. Download / Update Data
        self.btn_download = QPushButton("1. Download Data")
        self.btn_download.clicked.connect(self.run_download_flow)
        actions_layout.addWidget(self.btn_download)
        
        # 3. Solve Button
        self.btn_solve = QPushButton("2. Start Search")
        self.btn_solve.setToolTip("Auto-runs aggregation then starts solver")
        
        # State
        self.pending_solve = False
        # Use pseudo-states for proper disabled styling
        self.btn_solve.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLORS['success']};
                color: white;
                border-radius: 6px;
                padding: 8px 16px;
                font-weight: bold;
            }}
            QPushButton:disabled {{
                background-color: {COLORS['border']};
                color: {COLORS['text_secondary']};
            }}
        """)
        self.btn_solve.clicked.connect(self.start_solver)
        
        self.btn_export = QPushButton("3. Export Assignments")
        self.btn_export.clicked.connect(self.run_export_flow)

        actions_layout.addWidget(self.btn_solve)
        actions_layout.addWidget(self.btn_export)
        
        actions_group.setLayout(actions_layout)
        sidebar_layout.addWidget(actions_group)
        
        root_layout.addWidget(sidebar_frame) # Sidebar first

        # --- RIGHT SIDE (Tabs & Viz) ---
        right_container = QWidget()
        right_layout = QVBoxLayout(right_container)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(10)
        
        # Tabs for Results
        self.tabs = QTabWidget()
        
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
        self.tabs.addTab(self.tab_graph, "Solver Progress")
        
        # TAB 2: Live Penalty Graph (NetworkX-style)
        self.tab_network = QWidget()
        network_outer_layout = QVBoxLayout(self.tab_network)
        
        # Overlay control for sidebar
        ctrl_layout = QHBoxLayout()
        self.btn_toggle_filters = QPushButton("◩ Toggle Filters Sidebar")
        self.btn_toggle_filters.setCheckable(True)
        self.btn_toggle_filters.setStyleSheet(f"background-color: {COLORS['surface']}; color: {COLORS['text_secondary']}; padding: 5px; font-weight: bold; border-radius: 4px;")
        self.btn_toggle_filters.clicked.connect(self.toggle_filter_sidebar)
        ctrl_layout.addWidget(self.btn_toggle_filters)
        ctrl_layout.addStretch()
        network_outer_layout.addLayout(ctrl_layout)
        
        splitter = QSplitter(Qt.Orientation.Horizontal)
        network_outer_layout.addWidget(splitter)
        
        # We will use PlotWidget + GraphItem
        self.network_plot = pg.PlotWidget()
        self.network_plot.setBackground(COLORS['chart_bg'])
        self.network_plot.setTitle("Live Penalty Graph", color=COLORS['text_primary'], size="12pt")
        self.network_plot.hideAxis('bottom')
        self.network_plot.hideAxis('left')
        self.network_plot.setMouseEnabled(x=True, y=True) # Allow pan/zoom

        self.graph_item = pg.GraphItem()
        self.network_plot.addItem(self.graph_item)
        
        # Tooltip for Graph
        self.graph_tooltip = pg.TextItem("", anchor=(0, 1), color='w', fill=pg.mkBrush(40, 40, 40, 200))
        self.network_plot.addItem(self.graph_tooltip)
        self.graph_tooltip.hide()
        
        self.network_plot.scene().sigMouseMoved.connect(self.on_graph_mouse_moved)
        
        # Enable clicking on nodes to filter
        self.selected_person = None
        self.graph_item.scatter.sigClicked.connect(self.on_graph_clicked)
        
        self.graph_node_pos = None
        self.graph_adj = None
        self.graph_nodes_info = {}
        self.graph_edges_info = {}
        self.graph_edges_person = {}
        self.network_plot.scene().sigMouseClicked.connect(self.on_graph_scene_clicked)
        self.last_assignments = None
        self.last_penalties = None
        
        self.legend_people = set()
        
        splitter.addWidget(self.network_plot)
        
        # Legend Widget
        self.legend_widget = QWidget()
        legend_layout = QVBoxLayout(self.legend_widget)
        legend_layout.setContentsMargins(0, 0, 0, 0)
        
        lbl = QLabel("Legend & Filters")
        lbl.setStyleSheet(f"color: {COLORS['text_primary']}; font-weight: bold;")
        legend_layout.addWidget(lbl)
        
        self.legend_list = QListWidget()
        self.legend_list.setStyleSheet(f"background-color: {COLORS['bg']}; color: {COLORS['text_primary']}; border: none;")
        self.legend_list.itemClicked.connect(self.on_legend_clicked)
        legend_layout.addWidget(self.legend_list)
        
        btn_clear = QPushButton("Clear Filter")
        btn_clear.clicked.connect(self.clear_graph_filter)
        legend_layout.addWidget(btn_clear)
        
        splitter.addWidget(self.legend_widget)
        splitter.setSizes([800, 200])
        
        self.tabs.addTab(self.tab_network, "Penalty Graph")
        
        # Store node index lookup by group ID for the stable grid
        self.node_positions = {} # id -> (x, y)
        self.next_node_index = 0
        self.node_indices = {} # id -> int
        
        # Helper to hash person into a distinct color:
        def get_color_for_person(name):
            if not name: return pg.mkBrush(100, 100, 100, 200)
            # Simple hash
            h = hash(name)
            # Pseudo-random but deterministic RGB
            r = (h & 0xFF0000) >> 16
            g = (h & 0x00FF00) >> 8
            b = h & 0x0000FF
            
            # Ensure not too dark
            r = min(255, r + 50)
            g = min(255, g + 50)
            b = min(255, b + 50)
            return pg.mkBrush(r, g, b, 200)
            
        self.get_color_for_person = get_color_for_person

        # TAB 3: Effort Chart (SVG)
        self.tab_effort = QWidget()
        self.effort_layout = QVBoxLayout(self.tab_effort)
        
        self.effort_svg_widget = SvgViewer()
        self.effort_layout.addWidget(self.effort_svg_widget)
        
        self.tabs.addTab(self.tab_effort, "Effort Chart")
        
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
        self.tabs.addTab(self.tab_assign, "Assignments")
        
        # TAB 4: Penalties
        self.tab_penalties = QWidget()
        pen_layout = QVBoxLayout(self.tab_penalties)
        self.tree_pen = QTreeWidget()
        self.tree_pen.setHeaderLabels(["Rule", "Person", "Cost", "Details"])
        self.tree_pen.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree_pen.setSortingEnabled(True)
        pen_layout.addWidget(self.tree_pen)
        self.tabs.addTab(self.tab_penalties, "Penalties")
        
        # TAB 6: Daily Workloads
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
        self.tabs.addTab(self.tab_workload, "Daily Workload")

        right_layout.addWidget(self.tabs)
        
        # --- Bottom Area: Collapsible Console ---
        self.console_container = QWidget()
        console_layout = QVBoxLayout(self.console_container)
        console_layout.setContentsMargins(0, 0, 0, 0)
        
        self.btn_toggle_console = QPushButton("Show Console ▲") # Points UP to indicate expansion
        self.btn_toggle_console.setCheckable(True)
        self.btn_toggle_console.setStyleSheet(f"""
            QPushButton {{
                text-align: left;
                padding: 5px;
                background-color: {COLORS['surface']};
                color: {COLORS['text_secondary']};
                border: 1px solid {COLORS['border']};
            }}
            QPushButton:hover {{
                background-color: {COLORS['surface_hover']};
            }}
        """)
        self.btn_toggle_console.clicked.connect(self.toggle_console)
        console_layout.addWidget(self.btn_toggle_console)
        
        self.log_output = QTextEdit()
        self.log_output.setReadOnly(True)
        self.log_output.setFont(QFont("Courier New", 12))
        self.log_output.setVisible(False) # Hidden by default
        console_layout.addWidget(self.log_output)
        
        # Add Console to Right Column (below tabs)
        right_layout.addWidget(self.console_container)
        
        # Set stretch: Tabs get 1 (expand), Console gets 0 (fixed/content)
        right_layout.setStretchFactor(self.tabs, 1)
        right_layout.setStretchFactor(self.console_container, 0)
        
        # Add Right Column to Root
        root_layout.addWidget(right_container)
        
        # Connect Signals (Now that all widgets exist)
        self.month_combo.currentIndexChanged.connect(self.update_button_states)
        self.year_combo.currentIndexChanged.connect(self.update_button_states)
        
        # Initial State Check
        self.update_button_states()

    def restore_defaults(self):
        # 1. Reset Values
        
        self.time_spin.blockSignals(True)
        self.thresh_spin.blockSignals(True)
        
        self.time_spin.setValue(120)
        self.thresh_spin.setValue(8.0)
        
        self.time_spin.blockSignals(False)
        self.thresh_spin.blockSignals(False)
        
        # 2. Reset Ladder UI
        # self.ladder_list.clear() 
        # for rule in default_ladder:
        #     item = QListWidgetItem(rule)
        #     item.setCheckState(Qt.CheckState.Checked)
        #     self.ladder_list.addItem(item)
            
        # 3. Update Config & Save
        self.config["time_limit_seconds"] = 120
        self.config["effort_threshold"] = 8.0
        self.config["ladder"] = DEFAULT_LADDER
        self.save_config()
        self.log("Configuration restored to defaults.", "orange")

    def open_priority_overlay(self):
        # Pass full config to handle ladder and disabled_rules
        dlg = PriorityOverlay(self.config, self)
        if dlg.exec():
            # Dialog updates config in place or returns updated values
            # But PriorityOverlay.accept() doesn't update self.config automatically unless we returned it
            # The original code did: new_ladder = dlg.get_ladder(); self.config["ladder"] = new_ladder
            
            # Since PriorityOverlay works on a copy, we need to retrieve results.
            new_ladder = dlg.get_ladder()
            new_disabled = dlg.get_disabled_rules()
            
            updated = False
            if new_ladder != self.config.get("ladder", []):
                self.config["ladder"] = new_ladder
                updated = True
                
            current_disabled = set(self.config.get("disabled_rules", []))
            if set(new_disabled) != current_disabled:
                self.config["disabled_rules"] = list(new_disabled)
                updated = True

            if updated:
                self.save_config()
                self.log("Priority configuration updated.", COLORS['text_secondary'])
            else:
                self.log("No changes to priorities.", COLORS['text_secondary'])

    def open_task_families_overlay(self):
        # Path to data
        data_path = self.data_dir / "task_families.json"
        
        dlg = TaskFamiliesOverlay(self, str(data_path))
        dlg.exec()

    def open_team_overlay(self):
        data_path = self.data_dir / "team_members.json"
        # Pass self.config to handle preferred_pairs
        dlg = TeamMemberOverlay(self.config, self, str(data_path))
        if dlg.exec():
            # Config is updated in place if we pass mutable dict, 
            # OR we retrieve it. 
            # TeamMemberOverlay currently saves team_members.json internally.
            # We need to ensure preferred_pairs are saved to self.config and persist.
            
            # The dialog updates self.config["preferred_pairs"] directly if passed.
            self.save_config()
            self.log("Team configuration updated.", COLORS['text_secondary'])



    # --- Logic ---
    def log(self, text, color=None):
        if color is None:
            color = COLORS['text_primary']
        self.log_output.append(f'<span style="color:{color}">{text}</span>')
        # Auto-scroll
        cursor = self.log_output.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        self.log_output.setTextCursor(cursor)
        
    def toggle_console(self):
        visible = self.log_output.isVisible()
        if visible:
            self.log_output.setVisible(False)
            self.btn_toggle_console.setText("Show Console ▲")
        else:
            self.log_output.setVisible(True)
            self.btn_toggle_console.setText("Hide Console ▼")

    def toggle_filter_sidebar(self):
        if self.legend_widget.isVisible():
            self.legend_widget.hide()
            self.btn_toggle_filters.setText("◩ Show Filters Sidebar")
        else:
            self.legend_widget.show()
            self.btn_toggle_filters.setText("◩ Hide Filters Sidebar")

    def update_ladder_config(self, *args):
        # Deprecated: Ladder is now managed via Overlay
        pass

    def update_config_values(self):
        self.config["time_limit_seconds"] = self.time_spin.value()
        self.config["effort_threshold"] = self.thresh_spin.value()
        
        # Save Scope
        if "scope" not in self.config:
            self.config["scope"] = {}
        self.config["scope"]["month"] = self.month_combo.currentText()
        self.config["scope"]["year"] = int(self.year_combo.currentText())
        
        self.save_config()

    def update_button_states(self):
        """Enable/Disable buttons based on file availability."""
        month = self.month_combo.currentText().lower()
        year = self.year_combo.currentText()
        
        
        # 1. Download: Always Enabled
        self.btn_download.setEnabled(True)
        
        # Note: Step 1 (Download) automatically chains Step 2 (Convert).
        # So we don't have a separate Convert button.
        # But we DO check Step 2 outputs to enable Step 3 (Search/Aggregate).
        
        # 3. Solve (Search): Requires Processed Tasks (because it chains Aggregate)
        processed_tasks = PROCESSED_DIR / f"{month}_{year}_tasks.json"
        can_solve = processed_tasks.exists()
        self.btn_solve.setEnabled(can_solve)
        self.btn_solve.setToolTip("Requires processed data (run Step 1)" if not can_solve else "")

        # 5. Export: Requires Results
        assignments_file = RESULTS_DIR / f"{month}_{year}_assignments_by_person.json"
        # Or checking general results existence? "step_05" uses `assignments.json` usually?
        # step_05 reads: assignments_path = results_dir / f"{month}_{year}_assignments.json"
        # Let's check that one.
        assignments_file = RESULTS_DIR / f"{month}_{year}_assignments.json"
        can_export = assignments_file.exists()
        self.btn_export.setEnabled(can_export)
        self.btn_export.setToolTip("Requires solution results" if not can_export else "")

    def run_step(self, script_name, args=None):
        if self.worker and self.worker.isRunning():
            return
            
        self.btn_download.setEnabled(False)
        self.btn_solve.setEnabled(False)
        self.btn_export.setEnabled(False)
        
        self.log(f"--- Running {script_name} ---", COLORS['blue'])
        
        self.worker = ScriptWorker(script_name, args)
        self.worker.progress_signal.connect(self.log)
        # Use built-in 'finished' signal which is emitted AFTER run() returns
        self.worker.finished.connect(self.on_step_finished) 
        self.worker.start()

    def run_download_flow(self):
        # Pass "January 2026"
        arg = f"{self.month_combo.currentText()} {self.year_combo.currentText()}" 
        self.run_step("step_01_download_data.py", args=[arg])

    def run_aggregate_flow(self):
        # Pass "january_2026"
        month = self.month_combo.currentText().lower()
        year = self.year_combo.currentText()
        prefix = f"{month}_{year}"
        self.run_step("step_03_aggregate_groups.py", args=[prefix]) 

    def run_export_flow(self):
        # Pass "january_2026"
        month = self.month_combo.currentText().lower()
        year = self.year_combo.currentText()
        prefix = f"{month}_{year}"
        self.run_step("step_05_export_csv.py", args=[prefix])

    def start_solver(self):
        # 0. Check if running
        if self.worker and self.worker.isRunning():
            self.log("Stopping solver...", COLORS['danger'])
            self.worker.stop()
            self.pending_solve = False # Cancel chain
            return

        # Chained Flow: Aggregate -> Solve
        self.pending_solve = True
        self.log("--- Auto-Chain: Running Aggregation First ---", COLORS['accent_secondary'])
        self.run_aggregate_flow()

    def _start_solver_internal(self):
        if self.worker and self.worker.isRunning():
            self.log("Stopping solver...")
            self.worker.stop()
            return

        # Explicitly save any pending config changes from spinboxes
        self.update_config_values()
        
        # Clear Graph
        self.times = []
        self.objs = []
        self.pens = []
        self.curve_obj.setData([], [])
        self.curve_pen.setData([], [])
        self.log_output.clear()
        
        self.solve_start_time = None
        self.last_effort_mtime = 0
        # Timer will be started in update_graph upon first data
        # self.timer.start(50) 
        
        # Switch to Progress Tab
        self.tabs.setCurrentIndex(0)
        
        self.btn_solve.setText("Stop Search")
        # Preserve styling (padding, bold, rounded) but change color to Red
        self.btn_solve.setStyleSheet(f"""
            QPushButton {{
                background-color: {COLORS['danger']};
                color: white;
                border-radius: 6px;
                padding: 8px 16px;
                font-weight: bold;
            }}
        """)
        self.btn_download.setEnabled(False)
        self.btn_export.setEnabled(False)
        
        # Pass "january_2026"
        month = self.month_combo.currentText().lower()
        year = self.year_combo.currentText()
        prefix = f"{month}_{year}"
        script_args = [prefix] 
        
        self.log("--- Starting Solver ---", COLORS['success'])
        
        try:
            try:
                from src.step_03_aggregate_groups import aggregate_groups
            except ImportError:
                from step_03_aggregate_groups import aggregate_groups
            self.log(f"Compiling groups mapping for {prefix}...", COLORS['blue'])
            aggregate_groups(prefix)
            self.log("Compiled groups mapping.", COLORS['success'])
        except Exception as e:
            self.log(f"Aggregation failed before solve: {e}", COLORS['danger'])

        self.worker = ScriptWorker("step_04_run_solver.py", script_args, parse_output=True)
        self.worker.progress_signal.connect(self.log)
        self.worker.data_signal.connect(self.update_graph)
        self.worker.finished.connect(self.on_solver_finished)
        self.worker.start()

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
        
        # --- Update Penalty Graph ---
        # Polling the JSON file since we know it's saved with every solution.
        month = self.month_combo.currentText().lower()
        year = self.year_combo.currentText()
        prefix = f"{month}_{year}"
        
        assign_path = RESULTS_DIR / f"{prefix}_assignments.json"
        penalties_path = RESULTS_DIR / f"{prefix}_penalties.json"
        
        try:
            if assign_path.exists() and penalties_path.exists():
                with open(assign_path, 'r', encoding='utf-8') as f:
                    assignments_data = json.load(f)
                with open(penalties_path, 'r', encoding='utf-8') as f:
                    penalties_data = json.load(f)
                    
                self.last_assignments = assignments_data
                self.last_penalties = penalties_data
                self._update_live_penalty_graph(assignments_data, penalties_data)
        except Exception:
            # File might be half-written or locked; just skip this tick
            pass
            
        # --- Update Effort Chart ---
        chart_path = RESULTS_DIR / f"{prefix}_effort_chart.svg"
        if chart_path.exists():
            try:
                mtime = os.path.getmtime(chart_path)
                if mtime > getattr(self, 'last_effort_mtime', 0):
                    self.last_effort_mtime = mtime
                    self.effort_svg_widget.load(str(chart_path))
            except Exception:
                pass

    def _update_live_penalty_graph(self, assignments, penalties):
        import numpy as np
        
        # Collect all assignees for legend
        current_people = set()
        for gid, data in assignments.items():
            if data['assignee']:
                current_people.add(data['assignee'])
        for p in penalties:
            if p.get('person_name'):
                current_people.add(p.get('person_name'))
                
        # Rebuild legend if changed
        if current_people != self.legend_people:
            self.legend_people = current_people
            self.legend_list.clear()
            for person in sorted(list(current_people)):
                item = QListWidgetItem(person)
                item.setData(Qt.ItemDataRole.UserRole, person)
                
                # Create a small color icon
                color = self.get_color_for_person(person).color()
                pixmap = QPixmap(16, 16)
                pixmap.fill(Qt.GlobalColor.transparent)
                painter = QPainter(pixmap)
                painter.setBrush(color)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(2, 2, 12, 12)
                painter.end()
                
                item.setIcon(QIcon(pixmap))
                self.legend_list.addItem(item)
                
        # Re-apply selection state to visually match
        for i in range(self.legend_list.count()):
            item = self.legend_list.item(i)
            if item.data(Qt.ItemDataRole.UserRole) == self.selected_person:
                item.setSelected(True)
            else:
                item.setSelected(False)
        
        # 1. Gather all nodes (assigned groups + penalized unassigned groups)
        active_nodes = set()
        for gid, data in assignments.items():
            if data['assignee'] is not None:
                active_nodes.add(gid)
                
        # 2. Collect edges from penalties
        edges = []
        edge_colors = []
        edge_widths = []
        edge_penalties = []
        
        for p in penalties:
            groups = p.get('groups', [])
            if not groups or len(groups) < 2:
                continue
                
            cost = p.get('cost', 1)
            # Logarithmic mapping: 1->1, 10->2, 100->3, 1000->4
            import math
            # Cap width so huge geometric costs don't create giant circle line caps
            width = min(6.0, max(1.0, math.log10(cost + 1) / 1.5))
            
            # Edges between sequential groups in the list
            for i in range(len(groups) - 1):
                g1, g2 = groups[i], groups[i+1]
                if g1 == g2:
                    continue  # Ignore self-loops to prevent giant circle/square rendering artifact
                    
                active_nodes.add(g1)
                active_nodes.add(g2)
                
                edges.append((g1, g2))
                edge_widths.append(width)
                edge_penalties.append(p)
                
                # Color by assignee of the rule (if person-based)
                person = p.get('person_name', None)
                color = self.get_color_for_person(person)
                # Make lines slightly more transparent than nodes
                color.setColor(QColor(color.color().red(), color.color().green(), color.color().blue(), 150))
                edge_colors.append(color.color())

        # If no nodes, clear and return
        if not active_nodes:
            self.graph_item.setData()
            return
        # 3. Finalize Nodes & Generate Static Positions
        nodes_list = list(active_nodes)
        node_indices = {gid: i for i, gid in enumerate(nodes_list)}
        
        # Pre-calculate weeks and ordinal map to handle gaps
        weeks = []
        for gid in nodes_list:
            parts = gid.split('_')
            w = 0
            if len(parts) >= 1:
                try: w = int(parts[0].replace('G','').replace('T',''))
                except: pass
            weeks.append(w)
        
        unique_weeks = sorted(list(set(weeks)))
        week_ordinal = {w: i for i, w in enumerate(unique_weeks)}
        
        pos = np.zeros((len(nodes_list), 2))
        node_brushes = []
        
        # Initial target positions
        target_pos = np.zeros((len(nodes_list), 2))
        for i, gid in enumerate(nodes_list):
            parts = gid.split('_')
            w_idx = week_ordinal.get(weeks[i], 0)
            day = 0
            try: day = int(parts[1])
            except: pass
            
            # Target is primarily based on week ordinal to group horizontally
            # day adds a slight shift
            tx = w_idx * 10 + day 
            # y is pseudorandom based on task ID for initial spread
            ty = (sum(ord(c) for c in gid) * 13) % 40 - 20 
            target_pos[i] = [tx, ty]

            # Warm start from cache if available
            if gid in self.node_positions:
                pos[i] = self.node_positions[gid]
            else:
                pos[i] = target_pos[i] + (np.random.rand(2) - 0.5)

        # 4. Simple Force-Directed Settle (Iterative)
        # Repel all, attract edges, pull to chronological target_x
        # Perform ~50 steps for a quick snap-to-stable-ish
        adj_list_indices = []
        for g1, g2 in edges:
            if g1 in node_indices and g2 in node_indices:
                adj_list_indices.append([node_indices[g1], node_indices[g2]])
        
        if len(nodes_list) > 1:
            vel = np.zeros_like(pos)
            dt = 0.5
            damping = 0.8
            for _ in range(50):
                force = np.zeros_like(pos)
                
                # repulsion (all pairs)
                for i in range(len(pos)):
                    diff = pos[i] - pos
                    dist_sq = np.sum(diff**2, axis=1)
                    dist = np.sqrt(dist_sq) + 1e-6
                    f_mag = 5.0 / (dist_sq + 1.0)
                    force[i] += np.sum((diff / dist[:, None]) * f_mag[:, None], axis=0)
                
                # attraction (edges)
                if adj_list_indices:
                    e_arr = np.array(adj_list_indices)
                    p1, p2 = pos[e_arr[:,0]], pos[e_arr[:,1]]
                    diff = p1 - p2
                    dist = np.sqrt(np.sum(diff**2, axis=1)) + 1e-6
                    f_mag = 0.1 * dist 
                    f_vec = (diff / dist[:, None]) * f_mag[:, None]
                    np.add.at(force, e_arr[:,0], -f_vec)
                    np.add.at(force, e_arr[:,1], f_vec)
                
                # gravity/target pull (towards chronological home)
                force += (target_pos - pos) * 0.05
                
                vel = (vel + force) * damping
                pos += vel * dt

        # Update cache for persistent stability
        for i, gid in enumerate(nodes_list):
            self.node_positions[gid] = pos[i]
            
            # Node color
            assignee = assignments.get(gid, {}).get('assignee')
            group_name = assignments.get(gid, {}).get('group_name', gid)
            desc = f"Group: {group_name}\nAssignee: {assignee if assignee else 'Unassigned'}"
            self.graph_nodes_info[i] = desc
            
            brush = self.get_color_for_person(assignee)
            if self.selected_person is not None and assignee != self.selected_person:
                # Fade out unselected
                orig = brush.color()
                brush.setColor(QColor(orig.red(), orig.green(), orig.blue(), 40))
            node_brushes.append(brush)
            
        # 4. Map edges to indices
        adj_list = []
        final_edge_pens = []
        self.graph_edges_info = {}
        for j, (g1, g2) in enumerate(edges):
            if g1 in node_indices and g2 in node_indices:
                idx1 = node_indices[g1]
                idx2 = node_indices[g2]
                adj_list.append([idx1, idx2])
                c = edge_colors[j]
                
                # Check fading
                edge_a = 150
                p = edge_penalties[j]
                if self.selected_person is not None and p.get('person_name') != self.selected_person:
                    edge_a = 20
                    
                final_edge_pens.append((c.red(), c.green(), c.blue(), edge_a, edge_widths[j]))
                
                edge_idx = len(adj_list) - 1
                details = str(p.get('details', '')).replace(', ', ',\n')
                self.graph_edges_info[edge_idx] = f"Rule: {p.get('rule')}\nCost: {p.get('cost')}\nPerson: {p.get('person_name')}\n{details}"
                self.graph_edges_person[edge_idx] = p.get('person_name')

        adj_array = np.array(adj_list, dtype=int) if adj_list else np.empty((0, 2), dtype=int)
        
        if final_edge_pens:
            pen_array = np.array(final_edge_pens, dtype=[('red', np.ubyte), ('green', np.ubyte), ('blue', np.ubyte), ('alpha', np.ubyte), ('width', float)])
        else:
            pen_array = None
        
        self.graph_node_pos = pos
        self.graph_adj = adj_array
        
        # Pass node indices info into data so click events can read it
        data_list = [{'assignee': assignments.get(gid, {}).get('assignee')} for gid in nodes_list]
        
        self.graph_item.setData(pos=pos, adj=adj_array, size=15, 
                                symbolBrush=node_brushes, symbolPen='w', pen=pen_array, data=data_list)

    def on_graph_clicked(self, plot, points):
        if len(points) == 0: return
        
        pt = points[0]
        data = pt.data()
        if not data: return
        
        assignee = data.get('assignee')
        
        # Toggle selection
        if self.selected_person == assignee and assignee is not None:
            self.selected_person = None  # Clear
        else:
            self.selected_person = assignee
            
        # Redraw
        if self.last_assignments and self.last_penalties:
            self._update_live_penalty_graph(self.last_assignments, self.last_penalties)

    def on_legend_clicked(self, item):
        person = item.data(Qt.ItemDataRole.UserRole)
        # Toggle selection
        if self.selected_person == person:
            self.selected_person = None
            self.legend_list.clearSelection()
        else:
            self.selected_person = person
            
        if self.last_assignments and self.last_penalties:
            self._update_live_penalty_graph(self.last_assignments, self.last_penalties)
            
    def clear_graph_filter(self):
        self.selected_person = None
        self.legend_list.clearSelection()
        if self.last_assignments and self.last_penalties:
            self._update_live_penalty_graph(self.last_assignments, self.last_penalties)

    def on_graph_scene_clicked(self, ev):
        if self.graph_node_pos is None or len(self.graph_node_pos) == 0:
            return
            
        import numpy as np
        try:
            mousePoint = self.network_plot.plotItem.vb.mapSceneToView(ev.scenePos())
        except Exception:
            return
            
        mx, my = mousePoint.x(), mousePoint.y()
        
        # Check nodes distance first. If node clicked, let ScatterPlotItem (on_graph_clicked) handle it
        dists = np.sqrt((self.graph_node_pos[:,0] - mx)**2 + (self.graph_node_pos[:,1] - my)**2)
        min_idx = np.argmin(dists)
        if dists[min_idx] < 0.3:
            return
            
        # Check edges distance
        if self.graph_adj is not None and len(self.graph_adj) > 0:
            for i, (idx1, idx2) in enumerate(self.graph_adj):
                p1 = self.graph_node_pos[idx1]
                p2 = self.graph_node_pos[idx2]
                
                l2 = (p1[0] - p2[0])**2 + (p1[1] - p2[1])**2
                if l2 == 0: continue
                
                t = max(0, min(1, ((mx - p1[0]) * (p2[0] - p1[0]) + (my - p1[1]) * (p2[1] - p1[1])) / l2))
                proj_x = p1[0] + t * (p2[0] - p1[0])
                proj_y = p1[1] + t * (p2[1] - p1[1])
                
                dist = np.sqrt((mx - proj_x)**2 + (my - proj_y)**2)
                if dist < 0.2:
                    person = self.graph_edges_person.get(i)
                    if self.selected_person == person and person is not None:
                        self.selected_person = None
                        self.legend_list.clearSelection()
                    else:
                        self.selected_person = person
                        
                    if self.last_assignments and self.last_penalties:
                        self._update_live_penalty_graph(self.last_assignments, self.last_penalties)
                    return

    def on_graph_mouse_moved(self, pos):
        if self.graph_node_pos is None or len(self.graph_node_pos) == 0:
            self.graph_tooltip.hide()
            return
            
        # Map scene pos to view pos
        import numpy as np
        try:
            mousePoint = self.network_plot.plotItem.vb.mapSceneToView(pos)
        except Exception:
            return
            
        mx, my = mousePoint.x(), mousePoint.y()
        
        # Boundary awareness
        view_box = self.network_plot.plotItem.vb
        view_rect = view_box.viewRect()
        
        ax = 1 if mx > view_rect.center().x() else 0
        ay = 0 if my > view_rect.center().y() else 1 # 0=top, 1=bottom
        self.graph_tooltip.setAnchor((ax, ay))
        
        # Check nodes distance
        dists = np.sqrt((self.graph_node_pos[:,0] - mx)**2 + (self.graph_node_pos[:,1] - my)**2)
        min_idx = np.argmin(dists)
        if dists[min_idx] < 0.3:
            self.graph_tooltip.setText(self.graph_nodes_info.get(min_idx, ""))
            self.graph_tooltip.setPos(self.graph_node_pos[min_idx][0], self.graph_node_pos[min_idx][1])
            self.graph_tooltip.show()
            return
            
        # Check edges distance
        if self.graph_adj is not None and len(self.graph_adj) > 0:
            for i, (idx1, idx2) in enumerate(self.graph_adj):
                p1 = self.graph_node_pos[idx1]
                p2 = self.graph_node_pos[idx2]
                
                l2 = (p1[0] - p2[0])**2 + (p1[1] - p2[1])**2
                if l2 == 0: continue
                
                t = max(0, min(1, ((mx - p1[0]) * (p2[0] - p1[0]) + (my - p1[1]) * (p2[1] - p1[1])) / l2))
                proj_x = p1[0] + t * (p2[0] - p1[0])
                proj_y = p1[1] + t * (p2[1] - p1[1])
                
                dist = np.sqrt((mx - proj_x)**2 + (my - proj_y)**2)
                if dist < 0.2:
                    self.graph_tooltip.setText(self.graph_edges_info.get(i, ""))
                    self.graph_tooltip.setPos(mx, my)
                    self.graph_tooltip.show()
                    return
                    
        self.graph_tooltip.hide()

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

    def on_step_finished(self):
        script_name = self.worker.script_name if self.worker else None
        
        # Check success via return code (if accessible)
        success = False
        if self.worker and self.worker.process:
             # Just in case process hasn't been polled recently
             if self.worker.process.returncode is None:
                 self.worker.process.poll()
             if self.worker.process.returncode == 0:
                 success = True
        
        self.log("Finished.", COLORS['success'] if success else COLORS['danger'])
        
        # Clean up worker
        self.worker = None
        self.timer.stop()
        self.update_button_states()
        
        # --- Chained Execution Logic ---
        if self.pending_solve:
            if script_name == "step_03_aggregate_groups.py" and success:
                self.log("Aggregation Successful. Proceeding to Solver...", COLORS['accent_primary'])
                # Small delay or immediate? Immediate is fine.
                # Must reset pending_solve BEFORE calling internal start to avoid loop if it fails immediately? 
                # Actually _start_solver_internal launches a thread, so it returns immediately.
                # But _start_solver_internal sets worker to step_04. 
                # pending_solve should be reset once the solver STARTS (or if aggregation fails).
                
                # We need to call _start_solver_internal.
                # But wait, self.pending_solve should only be consumed if we were waiting for aggregation.
                self.pending_solve = False 
                self._start_solver_internal()
                return # Don't process other finished logic for aggregation
            else:
                # If aggregation failed or was wrong script
                if script_name == "step_03_aggregate_groups.py" and not success:
                    self.log("Aggregation Failed. Aborting Solver.", COLORS['danger'])
                
                self.pending_solve = False

        # Check if we just finished Export
        if script_name == "step_05_export_csv.py" and success:
            month = self.month_combo.currentText().lower()
            year = self.year_combo.currentText()
            prefix = f"{month}_{year}"
            self.log("Generating text summaries...", COLORS['accent_primary'])
            self.run_step("step_06_generate_summary.py", args=[prefix])
            return
            
        # After summarizing, open the CSV like before
        if script_name == "step_06_generate_summary.py" or (script_name == "step_05_export_csv.py" and not success):
            month = self.month_combo.currentText().lower()
            year = self.year_combo.currentText()
            prefix = f"{month}_{year}"
            
            csv_path = RESULTS_DIR / f"{prefix}_filled.csv"
            
            if csv_path.exists():
                self.log(f"Opening {csv_path.name}...", COLORS['accent_primary'])
                try:
                    if platform.system() == "Windows":
                        os.startfile(str(csv_path))
                    elif platform.system() == "Darwin":
                        subprocess.call(["open", str(csv_path)])
                    else:
                        subprocess.call(["xdg-open", str(csv_path)])
                except Exception as e:
                    self.log(f"Failed to open file: {e}", "red")

        self.log("--- Finished ---", COLORS['blue'])

    def on_solver_finished(self):
        self.btn_solve.setText("2. Start Search")
        self.btn_solve.setStyleSheet(f"background-color: {COLORS['success']}; color: white;")
        self.on_step_finished()
        
        # Load Result Files
        self.load_results()

    def load_results(self):
        # 1. Load Effort Chart (SVG)
        prefix = f"{self.month_combo.currentText().lower()}_{self.year_combo.currentText()}" 
        
        # Look for SVG
        chart_path = RESULTS_DIR / f"{prefix}_effort_chart.svg"
        if not chart_path.exists():
             chart_path = RESULTS_DIR / "january_2026_effort_chart.svg" # Fallback
             prefix = "january_2026"
        
        if chart_path.exists():
            self.effort_svg_widget.load(str(chart_path))
            self.effort_svg_widget.show()
        else:
            # Fallback text since QSvgWidget doesn't setText
            self.log("Chart not found.", "orange")

        # 2. Load Assignments (by Person)
        assign_path = RESULTS_DIR / f"{prefix}_assignments_by_person.json"
        
        self.tree_assign.clear()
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
                    txt = f"[{task.get('role', '?')}] {task.get('group_name','')}"
                    method = task.get('method', 'automatic') # default to automatic if missing
                    week = task.get('week', 0)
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
        
        # 3. Load Penalties
        pen_path = RESULTS_DIR / f"{prefix}_penalties.json"
        self.tree_pen.clear()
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

        # 4. Aggregate Daily Workloads
        self.tree_workload.clear()
        
        # Load tasks/groups for slot lookup
        tasks_path = DATA_DIR / "processed" / f"{prefix}_tasks.json"
        groups_path = DATA_DIR / "processed" / f"{prefix}_groups.json"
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
                self.log(f"Error loading metadata for workload analysis: {e}", "orange")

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

    def closeEvent(self, event):
        """Ensure all background processes are killed on exit."""
        if self.worker and self.worker.isRunning():
            self.log("Force quitting active process...", COLORS['danger'])
            self.worker.stop()
            self.worker.wait(1000) # Give it a second to die nicely
            if self.worker.isRunning():
                # Force kill if needed (though terminate usually works)
                if self.worker.process:
                    self.worker.process.kill()
        
        event.accept()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = PartykaSolverApp()
    window.show()
    sys.exit(app.exec())
