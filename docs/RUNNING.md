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

Choose a month and year, then use Download Data, Start Search, and Export Assignments. Download includes conversion; Start Search checks the source data, rebuilds outdated converted tasks when necessary, and aggregates groups before starting the solver. Existing results load when the app opens or the selected month changes.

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

To reprocess an existing download, use `python src/step_02_convert_data.py december_2026` instead of the download step. The solver command requires verified conversion and aggregation stages. If their source files changed, rerun conversion and aggregation first; Search in the app handles this automatically.

## Saved result status

A search records its status and the data/settings used to produce its results in `data/results/<month>_<year>_run.json`. The desktop status line shows whether a saved solution is current, outdated, unverified, interrupted, or from a failed search.

Export and summary generation require a verified solution for the current inputs. Older results stay available for review. Results created before status tracking need one new search before export. Selecting another month alone does not invalidate a result; changing solver settings, team data, availability, or schedule input does.

Solutions are saved in separate directories under `data/results/.solutions/`. The run metadata points to one complete snapshot, and that pointer changes only after the new snapshot is ready. Stopping during a save leaves the previous complete snapshot available. The app and exports read the published snapshot; the familiar JSON/SVG paths directly under `results/` are convenience copies.

Unreadable reports show “Report unavailable” in the affected tabs, while the rest of the app stays usable. Run Search to rebuild the reports. Unknown candidate or manual-assignee names stop solving with instructions to update Configure Team or correct the source name.

Failed or infeasible solves and missing export inputs return a nonzero exit code. The app does not open a previous CSV after a failed export or summary step. Stopping a desktop search preserves export access to its best fully saved solution when one exists.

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
