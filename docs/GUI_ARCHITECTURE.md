# Desktop interface structure

`src/gui.py` is the launcher. Both `python src/gui.py` and `python -m src.gui` start the same window.

The components live in `src/ui/`:

| Module | Responsibility |
| --- | --- |
| `main_window.py` | Configuration sidebar, console, selected month, and connections between components. |
| `priority_editor.py` | Penalty order and enabled rules. |
| `families_editor.py` | Task families, group properties, and exclusivity relationships. |
| `team_editor.py` | Team roles, teaching roles, preferred pairs, and prohibited pairs. |
| `results.py` | Result tabs, live charts, assignment sorting, penalties, and workload approvals. |
| `alternatives.py` | Task selection and the three groups of alternative assignees. |
| `pipeline.py` | Download, aggregation, solving, export/summary sequencing, and cancellation. |
| `script_worker.py` | Background subprocess execution and solver progress parsing. |
| `widgets.py` | Shared sorting items and SVG rendering. |
| `theme.py` | Shared colors and stylesheet. |

## Component boundaries

The main window owns a `ResultsPanel` and a `PipelineController`. The controller does not access window widgets. It emits messages, progress data, state changes, solver start/completion events, and exported file paths. The main window connects these signals to the views and platform file opener.

The result panel owns its chart timer and saved workload approvals. Each tab loads independently; a malformed report produces a visible error in that tab and does not prevent the window or other tabs from loading. Its `load_schedule(prefix, config)` method receives the selected schedule explicitly. Alternative availability calculations remain outside the UI in `src/assignment_alternatives.py`.

Each editor resolves its configuration and related processed data from its supplied `data_path`. A dialog can be opened against a temporary data directory without changing module globals.

## Verification

`tests/test_ui_pipeline.py` checks chaining, failure, cancellation, progress forwarding, and shutdown using controllable workers. `tests/test_ui_integration.py` runs real Qt windows, QThreads, and short local scripts in an isolated process to check result loading, editor saves, workload approvals, solver progress, and export/summary completion. Other editor and alternatives tests cover their existing behavior.

The main window accepts optional data paths and a worker factory for isolated testing. Production startup uses the normal project data directory and `ScriptWorker`.
