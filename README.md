# Partyka Assigner Script

**Automated Scheduling & Assignment Solver**

The Partyka Assigner Script is a Python-based tool designed to automate the complex task of assigning roles and shifts to team members. It uses the **Google OR-Tools CP-SAT** solver to find optimized schedules that respect hard constraints (availability, exclusions) while minimizing soft penalties (fairness, preferences, burnout prevention).

## Quick Start

### 1. Prerequisites
- Python 3.10+
- Virtual Environment (Recommended)

### 2. Setup
```bash
# Create virtual env
python3 -m venv .venv
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

### 3. Running the desktop app

```bash
python src/gui.py
```

Choose the month, then use **Download Data**, **Start Search**, and **Export Assignments**. Download converts the data, and Start Search aggregates groups before solving. The app runs directly from Python using your active environment.

For command-line pipeline steps, the local API, and tests, see [Running from Python](docs/RUNNING.md).

### Checking alternative assignees

In the desktop app (`python src/gui.py`), open **Alternatives** and search for a task, including unassigned tasks. You can also double-click a task in **Assignments**, or select it and click **Check alternatives for selected task**.

People appear once, in the first matching group:

1. Available on the date and time, with declared availability for the task type.
2. Available on the date and time and assigned another duty that day, without availability for the task type.
3. Other people available on the date and time.

The view shows existing duties beside each person and excludes the current assignee. Bundled assignments require availability for every included task and time slot. These are availability checks; role, pairing and other solver rules still need review. Select a candidate to inspect **Compatibility**, **Assigned workload**, and **Penalty changes**. The preview checks roles, teaching partners, prohibited pairs, existing-duty conflicts, and required availability overrides. Workload shows the current and replacement assignees' effort and assignment counts.

Penalty comparisons use the existing solver rules with every other assignee and group definition fixed, modeling the replacement as a manual assignment in the source sheet. They run in the background and require a current verified saved solution. Changes to group structure or role allocation during later sheet processing can produce different results. Update the source sheet when you choose a replacement.

Use **Refresh** to reload saved data. Tasks without a specific day or time show an explanation instead of candidate lists.

## Documentation Map

Detailed documentation is located in the `docs/` folder:

- **[SOLVER_ARCHITECTURE.md](docs/SOLVER_ARCHITECTURE.md)**: High-level overview of how the solver interprets data, builds the model, and finds solutions.
- **[PENALTIES.md](docs/PENALTIES.md)**: The "Rulebook". Detailed geometric formulas and logic for every penalty (Role Diversity, Cooldowns, etc.).
- **[EXCEPTIONS_AND_OVERRIDES.md](docs/EXCEPTIONS_AND_OVERRIDES.md)**: Explains when rules are broken. Covers Manual Assignments, Unavoidable Candidates, and Priority Lists.
- **[DATA_PIPELINE.md](docs/DATA_PIPELINE.md)**: How raw CSVs are transformed into the `groups.json` format.
- **[DESIGN_PHILOSOPHY.md](docs/DESIGN_PHILOSOPHY.md)**: The "Why". Explains the Penalty Ladder and the preference for Soft Constraints.
- **[GUI_ARCHITECTURE.md](docs/GUI_ARCHITECTURE.md)**: Desktop component responsibilities and signal flow.
- **[RUNNING.md](docs/RUNNING.md)**: Running the desktop app, command-line pipeline, API, and tests from Python.

## Project Structure

- `src/`: Source code.
  - `solver/`: Core logic (`solver.py`, `penalties.py`).
  - `ui/`: Desktop editors, result views, and pipeline controller.
  - `gui.py`: Desktop launcher.
  - `step_*.py`: Pipeline scripts.
- `data/`: Input/Output data.
  - `raw/`: CSVs from Google Sheets.
  - `processed/`: JSONs used by the solver.
- `tests/`: Pytest suite.
- `docs/`: Markdown documentation.
