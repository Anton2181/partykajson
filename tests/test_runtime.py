import json
from pathlib import Path
import subprocess
import sys

import pytest

from src import runtime


@pytest.mark.parametrize("line,expected", [
    ("Solution 3, time = 2.50 s, objective = 10.0, penalties = 2",
     {"time": 2.5, "objective": 10.0, "penalties": 2}),
    ("Solution 1, time = 0.1 s, objective = 1e5",
     {"time": 0.1, "objective": 100000.0, "penalties": 0}),
    ("Loading groups...", None),
    ("objective = 10", None),
    ("time = invalid s, objective = 10", None),
    ("time = 1 s, objective = 10, penalties = unknown", None),
])
def test_parse_solver_progress(line, expected):
    assert runtime.parse_solver_progress(line) == expected


def test_script_runs_in_the_active_python_environment(tmp_path, monkeypatch):
    script_dir = tmp_path / "scripts"
    script_dir.mkdir()
    (script_dir / "probe.py").write_text(
        "import json, sys; from pathlib import Path; "
        "print(json.dumps([sys.executable, str(Path.cwd()), sys.argv[1:]]))"
    )
    monkeypatch.setattr(runtime, "SRC_DIR", script_dir)
    result = subprocess.run(runtime.script_command("probe.py", ["argument with spaces"]),
                            cwd=tmp_path, text=True, capture_output=True, check=True)
    executable, cwd, args = json.loads(result.stdout)
    assert Path(executable).resolve() == Path(sys.executable).resolve()
    assert Path(cwd).resolve() == tmp_path.resolve()
    assert args == ["argument with spaces"]
