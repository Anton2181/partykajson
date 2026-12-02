"""Sequence background pipeline steps independently of window widgets."""

from PyQt6.QtCore import QObject, pyqtSignal

from ..runtime import BASE_DIR, RESULTS_DIR
from ..run_status import interrupt_run, record_failed_search
from .script_worker import ScriptWorker


class PipelineController(QObject):
    message = pyqtSignal(str, str)
    progress = pyqtSignal(dict)
    state_changed = pyqtSignal(str)
    step_finished = pyqtSignal()
    solver_started = pyqtSignal(str)
    solver_finished = pyqtSignal()
    export_ready = pyqtSignal(str)

    def __init__(self, parent=None, *, base_dir=BASE_DIR, results_dir=RESULTS_DIR,
                 worker_factory=None):
        super().__init__(parent)
        self.base_dir = base_dir
        self.results_dir = results_dir
        self.worker_factory = worker_factory or ScriptWorker
        self.worker = None
        self.state = "idle"
        self.prefix = ""
        self._pending_solver = False
        self._stop_requested = False

    @property
    def busy(self):
        return self.state != "idle"

    def _log(self, text, level):
        self.message.emit(text, level)

    def _start(self, script_name, args=None, *, solver=False):
        self._stop_requested = False
        self.state = "solver" if solver else "step"
        self.worker = self.worker_factory(
            script_name, args, parse_output=solver, base_dir=self.base_dir,
        )
        self.worker.progress_signal.connect(
            lambda line: self.message.emit(line, "text_primary")
        )
        self.worker.data_signal.connect(self.progress.emit)
        self.worker.finished.connect(self._on_finished)
        self.state_changed.emit(self.state)
        if solver:
            self.solver_started.emit(self.prefix)
            self._log("--- Starting Solver ---", "success")
        else:
            self._log(f"--- Running {script_name} ---", "blue")
        self.worker.start()

    def download(self, month_label):
        if self.busy:
            return
        self.prefix = month_label.lower().replace(" ", "_")
        self._start("step_01_download_data.py", [month_label])

    def aggregate(self, prefix):
        if self.busy:
            return
        self.prefix = prefix
        self._start("step_03_aggregate_groups.py", [prefix])

    def export(self, prefix):
        if self.busy:
            return
        self.prefix = prefix
        self._start("step_05_export_csv.py", [prefix])

    def start_search(self, prefix):
        if self.busy:
            self.stop()
            return
        self.prefix = prefix
        self._pending_solver = True
        self._log("--- Auto-Chain: Running Aggregation First ---", "accent_secondary")
        self._start("step_03_aggregate_groups.py", [prefix])

    def stop(self):
        self._pending_solver = False
        self._stop_requested = True
        if self.worker:
            self._log("Stopping solver...", "danger")
            self.worker.stop()

    def _on_finished(self):
        worker = self.worker
        if worker is None:
            return
        script_name = worker.script_name
        success = worker.process is not None and worker.process.poll() == 0
        self.worker = None
        if self._stop_requested and script_name == "step_04_run_solver.py":
            interrupt_run(self.results_dir, self.prefix)
        elif not success and script_name == "step_04_run_solver.py":
            record_failed_search(self.base_dir / "data", self.results_dir, self.prefix,
                                 "Solver process failed; see the console for details")
        self._log("Search stopped." if self._stop_requested else ("Finished." if success else "Step failed."),
                  "text_primary" if self._stop_requested else ("success" if success else "danger"))
        self.step_finished.emit()

        if self._pending_solver:
            self._pending_solver = False
            if script_name == "step_03_aggregate_groups.py" and success:
                self._log("Aggregation Successful. Proceeding to Solver...", "accent_primary")
                self._start("step_04_run_solver.py", [self.prefix], solver=True)
                return
            self._log("Aggregation Failed. Aborting Solver.", "danger")

        if script_name == "step_05_export_csv.py" and success:
            self._log("Generating text summaries...", "accent_primary")
            self._start("step_06_generate_summary.py", [self.prefix])
            return

        if script_name == "step_06_generate_summary.py" and success:
            csv_path = self.results_dir / f"{self.prefix}_filled.csv"
            if csv_path.exists():
                self.export_ready.emit(str(csv_path))

        self.state = "idle"
        self.state_changed.emit(self.state)
        if script_name == "step_04_run_solver.py":
            self.solver_finished.emit()
        self._log("--- Finished ---", "blue")

    def shutdown(self):
        """Stop and join the active worker before its Qt owner is destroyed."""
        self._pending_solver = False
        self._stop_requested = True
        worker = self.worker
        if worker and worker.isRunning():
            worker.stop()
            worker.wait(1000)
            if worker.isRunning():
                if worker.process:
                    worker.process.kill()
                worker.wait()
            if worker.script_name == "step_04_run_solver.py":
                interrupt_run(self.results_dir, self.prefix)
