"""Background execution and progress parsing for pipeline scripts."""

import os
import subprocess

from PyQt6.QtCore import QThread, pyqtSignal

from ..runtime import BASE_DIR, script_command, parse_solver_progress


class ScriptWorker(QThread):
    progress_signal = pyqtSignal(str) # Raw output line
    data_signal = pyqtSignal(dict)    # Parsed data for graph

    def __init__(self, script_name, args=None, parse_output=False, base_dir=BASE_DIR):
        super().__init__()
        self.base_dir = base_dir
        self.script_name = script_name
        self.args = args or []
        self.parse_output = parse_output
        self.is_running = True
        self.process = None

    def run(self):
        if not self.is_running:
            return
        # Force unbuffered output to get real-time updates
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"

        cmd = script_command(self.script_name, self.args)

        try:
            self.process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, # Merge stderr
                text=True,
                env=env, # Pass env with PYTHONUNBUFFERED
                cwd=self.base_dir,
                bufsize=0 # Unbuffered pipe
            )

            # A stop can arrive while Popen is creating the child process.
            if not self.is_running:
                self.stop()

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

    def _parse_solver_line(self, line):
        data = parse_solver_progress(line)
        if data is not None:
            self.data_signal.emit(data)

    def stop(self):
        self.is_running = False
        if self.process and self.process.poll() is None:
            try:
                self.process.terminate()
            except ProcessLookupError:
                pass  # The child exited between poll() and terminate().

