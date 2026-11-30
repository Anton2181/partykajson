"""Paths and process helpers shared by the Python entry points."""

from pathlib import Path
import sys


BASE_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = BASE_DIR / "src"
DATA_DIR = BASE_DIR / "data"
PROCESSED_DIR = DATA_DIR / "processed"
RESULTS_DIR = DATA_DIR / "results"
CONFIG_PATH = DATA_DIR / "penalty_config.json"


def ensure_data_directories(data_dir=DATA_DIR):
    for name in ("raw", "processed", "results"):
        (data_dir / name).mkdir(parents=True, exist_ok=True)


def script_command(script_name, args=None):
    """Use the interpreter running the app, including its active environment."""
    return [sys.executable, "-u", str(SRC_DIR / script_name), *(args or [])]


def parse_solver_progress(line):
    """Return progress fields for a solution line, or None for other output."""
    if "objective =" not in line:
        return None
    fields = dict(part.strip().split("=", 1) for part in line.split(",") if "=" in part)
    fields = {key.strip(): value.strip() for key, value in fields.items()}
    try:
        return {
            "time": float(fields["time"].removesuffix("s").strip()),
            "objective": float(fields["objective"]),
            "penalties": int(fields.get("penalties", 0)),
        }
    except (KeyError, ValueError):
        return None
