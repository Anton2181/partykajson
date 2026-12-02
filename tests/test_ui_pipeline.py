"""Pipeline sequencing without a main window or real schedule subprocesses."""

from types import SimpleNamespace

from PyQt6.QtCore import QObject, pyqtSignal
import pytest

from src.ui.pipeline import PipelineController


class ManualWorker(QObject):
    progress_signal = pyqtSignal(str)
    data_signal = pyqtSignal(dict)
    finished = pyqtSignal()

    def __init__(self, script_name, args, *, parse_output, base_dir):
        super().__init__()
        self.script_name = script_name
        self.args = args
        self.parse_output = parse_output
        self.base_dir = base_dir
        self.running = False
        self.stopped = False
        self.process = None

    def start(self):
        self.running = True

    def finish(self, returncode=0):
        self.running = False
        self.process = SimpleNamespace(poll=lambda: returncode)
        self.finished.emit()

    def stop(self):
        self.stopped = True

    def isRunning(self):
        return self.running

    def wait(self, timeout=None):
        self.running = False
        return True


@pytest.fixture
def pipeline(tmp_path):
    workers = []

    def factory(*args, **kwargs):
        worker = ManualWorker(*args, **kwargs)
        workers.append(worker)
        return worker

    controller = PipelineController(base_dir=tmp_path, results_dir=tmp_path, worker_factory=factory)
    return controller, workers


def test_search_aggregates_once_then_forwards_progress_and_finishes(pipeline):
    controller, workers = pipeline
    states, starts, progress, finishes = [], [], [], []
    controller.state_changed.connect(states.append)
    controller.solver_started.connect(starts.append)
    controller.progress.connect(progress.append)
    controller.solver_finished.connect(lambda: finishes.append(True))

    controller.start_search("january_2026")
    assert workers[0].script_name == "step_03_aggregate_groups.py"
    workers[0].finish()
    assert [worker.script_name for worker in workers] == [
        "step_03_aggregate_groups.py", "step_04_run_solver.py",
    ]
    assert workers[1].args == ["january_2026"]
    assert workers[1].parse_output
    workers[1].data_signal.emit({"time": 1, "objective": 2, "penalties": 3})
    workers[1].finish()

    assert states == ["step", "solver", "idle"]
    assert starts == ["january_2026"]
    assert progress == [{"time": 1, "objective": 2, "penalties": 3}]
    assert finishes == [True]
    assert not controller.busy


def test_aggregation_failure_does_not_start_solver(pipeline):
    controller, workers = pipeline
    messages = []
    controller.message.connect(lambda text, color: messages.append(text))
    controller.start_search("january_2026")
    workers[0].finish(1)
    assert len(workers) == 1
    assert not controller.busy
    assert any("Aborting Solver" in message for message in messages)


def test_stopping_aggregation_cancels_the_search_chain(pipeline):
    controller, workers = pipeline
    controller.start_search("january_2026")
    controller.stop()
    assert workers[0].stopped
    workers[0].finish()
    assert len(workers) == 1
    assert not controller.busy


def test_stopping_solver_finishes_without_starting_another_job(pipeline):
    controller, workers = pipeline
    controller.start_search("january_2026")
    workers[0].finish()
    controller.start_search("february_2026")  # Search acts as Stop while busy.
    assert workers[1].stopped
    workers[1].finish(-15)
    assert len(workers) == 2
    assert controller.prefix == "january_2026"
    assert not controller.busy


def test_export_chains_summary_before_opening_the_csv(pipeline, tmp_path):
    controller, workers = pipeline
    opened = []
    controller.export_ready.connect(opened.append)
    csv_path = tmp_path / "january_2026_filled.csv"
    csv_path.write_text("Assignee\nAlice\n")
    controller.export("january_2026")
    workers[0].finish()
    assert workers[1].script_name == "step_06_generate_summary.py"
    assert workers[1].args == ["january_2026"]
    assert opened == []
    workers[1].finish()
    assert opened == [str(csv_path)]
    assert not controller.busy


def test_busy_controller_does_not_replace_the_active_job(pipeline):
    controller, workers = pipeline
    controller.download("January 2026")
    controller.aggregate("february_2026")
    controller.export("february_2026")
    assert len(workers) == 1
    assert workers[0].args == ["January 2026"]
    workers[0].finish()
    assert not controller.busy


def test_worker_start_failure_returns_to_idle(pipeline):
    controller, workers = pipeline
    controller.start_search("january_2026")
    workers[0].running = False
    workers[0].finished.emit()  # No process was created.
    assert len(workers) == 1
    assert not controller.busy


def test_shutdown_stops_and_joins_the_worker(pipeline):
    controller, workers = pipeline
    controller.start_search("january_2026")
    controller.shutdown()
    assert workers[0].stopped
    assert not workers[0].running
    workers[0].finish()
    assert len(workers) == 1


def test_failed_export_does_not_open_an_old_csv_or_generate_summary(pipeline, tmp_path):
    controller, workers = pipeline
    opened = []
    controller.export_ready.connect(opened.append)
    (tmp_path / 'january_2026_filled.csv').write_text('old export')
    controller.export('january_2026')
    workers[0].finish(1)
    assert len(workers) == 1
    assert opened == []
    assert not controller.busy


def test_failed_summary_does_not_open_an_old_csv(pipeline, tmp_path):
    controller, workers = pipeline
    opened = []
    controller.export_ready.connect(opened.append)
    (tmp_path / 'january_2026_filled.csv').write_text('old export')
    controller.export('january_2026')
    workers[0].finish()
    workers[1].finish(1)
    assert opened == []
    assert not controller.busy


def test_solver_launch_failure_invalidates_previous_current_result(pipeline, tmp_path):
    from src.run_status import begin_run, finish_run, record_result, result_state
    controller, workers = pipeline
    run = begin_run(tmp_path / 'data', tmp_path, 'january_2026')
    (tmp_path / 'january_2026_assignments.json').write_text('{}')
    record_result(tmp_path, 'january_2026', run)
    finish_run(tmp_path, 'january_2026', run, 'optimal')
    assert result_state(tmp_path / 'data', tmp_path, 'january_2026').can_export
    controller.start_search('january_2026')
    workers[0].finish()
    workers[1].finished.emit()  # No process was created.
    assert not result_state(tmp_path / 'data', tmp_path, 'january_2026').can_export


def test_stopped_solver_keeps_its_best_completed_result(pipeline, tmp_path):
    from src.run_status import begin_run, record_result, result_state
    controller, workers = pipeline
    controller.start_search('january_2026')
    workers[0].finish()
    run = begin_run(tmp_path / 'data', tmp_path, 'january_2026')
    (tmp_path / 'january_2026_assignments.json').write_text('{}')
    record_result(tmp_path, 'january_2026', run)
    controller.stop()
    workers[1].finish(-15)
    assert result_state(tmp_path / 'data', tmp_path, 'january_2026').can_export
