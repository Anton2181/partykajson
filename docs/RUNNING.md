# Running from Python

The project runs directly from source. It does not need an executable or app bundle.

## Setup

From the project directory, create a Python 3.10+ environment and install dependencies:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

On Windows, activate with `.venv\Scripts\activate`.

## Desktop app

```sh
python src/gui.py
```

Choose a month and year, then use Download Data, Start Search, and Export Assignments. Download includes conversion; Start Search aggregates groups once before starting the solver. Existing results load when the app opens or the selected month changes.

The GUI and API use the same Python interpreter that launched them for pipeline subprocesses. No particular virtual environment name or location is required. The GUI stores data under the project's `data/` directory, without changing the caller's working directory or redirecting data to Documents.

## Command-line pipeline

Run these commands from the project directory, replacing the month as needed:

```sh
python src/step_01_download_data.py "December 2026"
python src/step_03_aggregate_groups.py december_2026
python src/step_04_run_solver.py december_2026
python src/step_05_export_csv.py december_2026
python src/step_06_generate_summary.py december_2026
```

To reprocess an existing download, use `python src/step_02_convert_data.py december_2026` instead of the download step. The solver command consumes already aggregated groups.

## Local API

```sh
python -m uvicorn src.api:app --host 127.0.0.1 --port 8000
```

## Tests

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

GUI tests use Qt's offscreen mode in isolated processes. They do not open desktop windows or replace other tests' imports.

## Editor defaults

The Reset Defaults actions use `src/default_team.py`, `src/default_families.py`, and `src/default_config.py`. After intentionally changing the baseline JSON configuration, refresh these defaults with:

```sh
python scripts/update_defaults.py
```

This regenerates only the defaults modules; it does not rewrite the GUI source.
