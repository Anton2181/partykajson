import subprocess
import sys
from pathlib import Path


def test_matplotlib_setup_at_import_time():
    """The solver preloads the headless plotting backend before searching."""
    result = subprocess.run(
        [sys.executable, "-c", "import src.step_04_run_solver; import matplotlib; "
         "assert matplotlib.get_backend().lower() == 'agg'"],
        cwd=Path(__file__).resolve().parents[1],
        text=True, capture_output=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr
