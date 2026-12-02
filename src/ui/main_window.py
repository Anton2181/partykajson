"""Main window: configure the app and connect UI components to the pipeline."""

from datetime import datetime
import json
from pathlib import Path

from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QDesktopServices, QFont, QIcon
from PyQt6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QFrame, QGroupBox, QHBoxLayout, QLabel,
    QMainWindow, QPushButton, QSpinBox, QTextEdit, QVBoxLayout, QWidget,
)

from ..default_config import DEFAULT_LADDER
from ..runtime import BASE_DIR, DATA_DIR, ensure_data_directories
from ..run_status import result_state
from .families_editor import TaskFamiliesOverlay
from .pipeline import PipelineController
from .priority_editor import PriorityOverlay
from .results import ResultsPanel
from .team_editor import TeamMemberOverlay
from .theme import COLORS, LIGHT_THEME


class PartykaSolverApp(QMainWindow):
    def __init__(self, *, data_dir=None, results_dir=None, config_path=None,
                 worker_factory=None):
        super().__init__()
        self.data_dir = Path(data_dir) if data_dir is not None else DATA_DIR
        self.results_dir = Path(results_dir) if results_dir is not None else self.data_dir / "results"
        self.config_path = Path(config_path) if config_path is not None else self.data_dir / "penalty_config.json"
        ensure_data_directories(self.data_dir)
        self.setWindowTitle("Partyka Assigner Script")
        icon_path = self.data_dir / "PartykaIcon.png"
        if not icon_path.exists():
            icon_path = BASE_DIR / "PartykaIcon.png"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))
        self.resize(1200, 500)
        self.setStyleSheet(LIGHT_THEME)
        self.config = self.load_config()
        self.pipeline = PipelineController(
            self, base_dir=self.data_dir.parent, results_dir=self.results_dir,
            worker_factory=worker_factory,
        )
        self.setup_ui()
        self.pipeline.message.connect(self._log_pipeline_message)
        self.pipeline.progress.connect(self.results.update_graph)
        self.pipeline.state_changed.connect(self._on_pipeline_state)
        self.pipeline.step_finished.connect(self._on_step_finished)
        self.pipeline.solver_started.connect(self._on_solver_started)
        self.pipeline.solver_finished.connect(self.load_results)
        self.pipeline.export_ready.connect(self._open_export)

    @property
    def scope_prefix(self):
        return f"{self.month_combo.currentText().lower()}_{self.year_combo.currentText()}"

    def load_config(self):
        if self.config_path.exists():
            with open(self.config_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        return {"ladder": [], "time_limit_seconds": 120, "effort_threshold": 8.0}

    def save_config(self):
        with open(self.config_path, 'w', encoding='utf-8') as f:
            json.dump(self.config, f, indent=4, ensure_ascii=False)
        if hasattr(self, "result_status"):
            self.update_button_states()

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

        self.result_status = QLabel()
        self.result_status.setTextFormat(Qt.TextFormat.PlainText)
        self.result_status.setWordWrap(True)
        right_layout.addWidget(self.result_status)
        self.results = ResultsPanel(self.data_dir, self.results_dir)
        self.results.message.connect(self.log)
        right_layout.addWidget(self.results)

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
        right_layout.setStretchFactor(self.results, 1)
        right_layout.setStretchFactor(self.console_container, 0)

        # Add Right Column to Root
        root_layout.addWidget(right_container)

        # Connect Signals (Now that all widgets exist)
        self.month_combo.currentIndexChanged.connect(self.update_button_states)
        self.year_combo.currentIndexChanged.connect(self.update_button_states)
        self.month_combo.currentIndexChanged.connect(self.load_results)
        self.year_combo.currentIndexChanged.connect(self.load_results)

        # Initial State Check
        self.update_button_states()
        self.load_results()

    def restore_defaults(self):
        # 1. Reset Values

        self.time_spin.blockSignals(True)
        self.thresh_spin.blockSignals(True)

        self.time_spin.setValue(120)
        self.thresh_spin.setValue(8.0)

        self.time_spin.blockSignals(False)
        self.thresh_spin.blockSignals(False)

        self.config["time_limit_seconds"] = 120
        self.config["effort_threshold"] = 8.0
        self.config["ladder"] = DEFAULT_LADDER
        self.save_config()
        self.log("Configuration restored to defaults.", "orange")

    def open_priority_overlay(self):
        # Pass full config to handle ladder and disabled_rules
        dlg = PriorityOverlay(self.config, self)
        if dlg.exec():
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
        self.update_button_states()

    def open_team_overlay(self):
        data_path = self.data_dir / "team_members.json"
        # Pass self.config to handle preferred_pairs
        dlg = TeamMemberOverlay(self.config, self, str(data_path))
        if dlg.exec():
            self.save_config()
            self.log("Team configuration updated.", COLORS['text_secondary'])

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

    def update_config_values(self):
        self.config["time_limit_seconds"] = self.time_spin.value()
        self.config["effort_threshold"] = self.thresh_spin.value()

        # Save Scope
        if "scope" not in self.config:
            self.config["scope"] = {}
        self.config["scope"]["month"] = self.month_combo.currentText()
        self.config["scope"]["year"] = int(self.year_combo.currentText())

        self.save_config()

    def load_results(self):
        self.results.load_schedule(self.scope_prefix, self.config)
        self.update_button_states()

    def update_button_states(self):
        busy = self.pipeline.busy
        can_solve = (self.data_dir / "processed" / f"{self.scope_prefix}_tasks.json").exists()
        saved = result_state(self.data_dir, self.results_dir, self.scope_prefix)
        can_export = saved.can_export
        if hasattr(self, "result_status"):
            text = saved.message
            if hasattr(self, 'results') and self.results.prefix == self.scope_prefix and self.results.load_errors:
                text += ' Some reports could not be loaded; see the affected tabs.'
            self.result_status.setText(text)
            self.result_status.setStyleSheet(f"color: {COLORS['text_secondary'] if can_export else COLORS['danger']};")
        self.btn_download.setEnabled(not busy)
        self.btn_solve.setEnabled(self.pipeline.state == "solver" or (not busy and can_solve))
        self.btn_solve.setToolTip("Requires processed data (run Step 1)" if not can_solve else "")
        self.btn_export.setEnabled(not busy and can_export)
        self.btn_export.setToolTip(saved.message)

    def run_download_flow(self):
        label = f"{self.month_combo.currentText()} {self.year_combo.currentText()}"
        self.pipeline.download(label)

    def run_aggregate_flow(self):
        self.pipeline.aggregate(self.scope_prefix)

    def run_export_flow(self):
        self.pipeline.export(self.scope_prefix)

    def start_solver(self):
        self.update_config_values()
        self.pipeline.start_search(self.scope_prefix)

    def _on_pipeline_state(self, state):
        running = state == "solver"
        self.btn_solve.setText("Stop Search" if running else "2. Start Search")
        color = COLORS['danger'] if running else COLORS['success']
        self.btn_solve.setStyleSheet(f"background-color: {color}; color: white;")
        self.update_button_states()

    def _log_pipeline_message(self, text, level):
        self.log(text, COLORS[level])

    def _on_solver_started(self, prefix):
        self.log_output.clear()
        self.results.start_progress(prefix)
        self.result_status.setText("Search running. Saved results are not ready for export.")

    def _on_step_finished(self):
        self.results.stop_progress()
        self.results.load_alternatives()

    def _open_export(self, path):
        self.log(f"Opening {Path(path).name}...", COLORS['accent_primary'])
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(path)):
            self.log(f"Failed to open file: {path}", COLORS['danger'])

    def closeEvent(self, event):
        self.results.stop_progress()
        self.pipeline.shutdown()
        self.results.shutdown()
        event.accept()
