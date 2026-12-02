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
| `alternatives.py` | Task selection, the three alternative groups, replacement previews, and background penalty comparisons. |
| `pipeline.py` | Download, aggregation, solving, export/summary sequencing, and cancellation. |
| `script_worker.py` | Background subprocess execution and solver progress parsing. |
| `widgets.py` | Shared sorting items and SVG rendering. |
| `theme.py` | Shared colors and stylesheet. |

## Component boundaries

The main window owns a `ResultsPanel` and a `PipelineController`. The controller does not access window widgets. It emits messages, progress data, state changes, solver start/completion events, and exported file paths. The main window connects these signals to the views and platform file opener.

The result panel owns its chart timer and saved workload approvals. Each tab loads independently; a malformed report produces a visible error in that tab and does not prevent the window or other tabs from loading. Its `load_schedule(prefix, config)` method receives the selected schedule explicitly. Alternative availability calculations remain outside the UI in `src/assignment_alternatives.py`. `src/assignment_comparison.py` provides compatibility checks, workload changes, and hypothetical penalty changes. Its scorer uses `SATSolver.evaluate_assignments()` to fix every group assignment and evaluate the same model used for normal solving, without writing result files or invoking solution callbacks.

The alternatives panel evaluates penalties on a background QThread, caches the baseline for its loaded schedule, and discards results for obsolete selections. A queued selection waits for the current evaluation to finish. Closing the window joins the worker. Static checks remain available when a saved schedule is unverified or outdated, while exact penalty comparisons require current verified inputs and results. The hypothetical change is a manual replacement of one group; other assignments and group definitions are preserved. Assigned workload excludes board credit; penalty evaluation retains all normal board-credit and exemption rules.

Each editor resolves its configuration and related processed data from its supplied `data_path`. A dialog can be opened against a temporary data directory without changing module globals.

## Verification

`tests/test_ui_pipeline.py` checks chaining, failure, cancellation, progress forwarding, and shutdown using controllable workers. `tests/test_ui_integration.py` runs real Qt windows, QThreads, and short local scripts in an isolated process to check result loading, editor saves, workload approvals, solver progress, and export/summary completion. Other editor and alternatives tests cover their existing behavior.

The main window accepts optional data paths and a worker factory for isolated testing. Production startup uses the normal project data directory and `ScriptWorker`.
