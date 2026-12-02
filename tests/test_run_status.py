import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import pytest

from src.run_status import begin_run, finish_run, record_result, result_state, result_file
from src.preprocessing import aggregation_inputs, record_stage
from src.step_02_convert_data import convert_data
from src import step_03_aggregate_groups as aggregation


def prepare_processing(data):
    convert_data(PREFIX, data_dir=data)
    with patch.object(aggregation, 'DATA_DIR', data), patch.object(aggregation, 'PROCESSED_DIR', data / 'processed'):
        aggregation.aggregate_groups(PREFIX)


PREFIX = 'january_2026'


@pytest.fixture
def schedule(tmp_path):
    data = tmp_path / 'data'
    results = data / 'results'
    for folder in ('raw', 'processed', 'results'):
        (data / folder).mkdir(parents=True, exist_ok=True)
    files = {
        'penalty_config.json': {'ladder': ['Unassigned Group'], 'time_limit_seconds': 2, 'effort_threshold': 8},
        'team_members.json': [{'name': 'Alice', 'role': 'leader', 'both': False}],
        'task_families.json': [],
        f'processed/{PREFIX}_groups.json': [{
            'id': 'G1_1_1_1', 'name': 'Work', 'family': 'General', 'week': 1, 'day': 'Monday',
            'effort': 1, 'filtered_candidates_list': ['Alice'], 'tasks': [['T1_1_1_1', 'Work']],
        }],
        f'processed/{PREFIX}_tasks.json': [],
        'processed/tasks.json': [],
        'processed/calendar.json': {},
    }
    for name, value in files.items():
        (data / name).write_text(json.dumps(value))
    (data / f'raw/{PREFIX}.csv').write_text('Week,Day,Time,TODO,Assignee,EFFORT\n1,Monday,20-21,Work,,1\n')
    (data / 'raw/task_availability.csv').write_text('Name,Role,Work\nAlice,leader,Yes\n')
    (data / 'raw/calendar_availability.csv').write_text(',,,\n,,,\n,,,\n,,,Week 1\n,,,2026-01-05\n,,,Mon\n,Alice,,20-21\n')
    prepare_processing(data)
    return data, results


def save_solution(data, results):
    run = begin_run(data, results, PREFIX)
    for suffix, value in {
        'assignments': {'G1_1_1_1': {'assignee': 'Alice', 'method': 'forced'}},
        'assignments_by_person': {}, 'penalties': [],
    }.items():
        (results / f'{PREFIX}_{suffix}.json').write_text(json.dumps(value))
    record_result(results, PREFIX, run)
    finish_run(results, PREFIX, run, 'optimal')
    return run


def test_legacy_results_are_visible_but_unverified(schedule):
    data, results = schedule
    (results / f'{PREFIX}_assignments.json').write_text('{}')
    state = result_state(data, results, PREFIX)
    assert not state.can_export
    assert 'unverified' in state.message


@pytest.mark.parametrize('name', [
    f'raw/{PREFIX}.csv', 'raw/task_availability.csv', 'raw/calendar_availability.csv',
    f'processed/{PREFIX}_groups.json', f'processed/{PREFIX}_tasks.json',
    'processed/tasks.json', 'processed/calendar.json', 'team_members.json', 'task_families.json',
    'penalty_config.json',
])
def test_changed_inputs_block_export(schedule, name):
    data, results = schedule
    save_solution(data, results)
    assert result_state(data, results, PREFIX).can_export
    path = data / name
    if name == 'penalty_config.json':
        config = json.loads(path.read_text())
        config['effort_threshold'] = 10
        path.write_text(json.dumps(config))
    else:
        path.write_text(path.read_text() + '\n')
    state = result_state(data, results, PREFIX)
    assert not state.can_export
    assert 'out of date' in state.message


def test_scope_and_config_formatting_do_not_invalidate_results(schedule):
    data, results = schedule
    save_solution(data, results)
    config = json.loads((data / 'penalty_config.json').read_text())
    config['scope'] = {'month': 'February', 'year': 2026}
    (data / 'penalty_config.json').write_text(json.dumps(config, indent=4))
    assert result_state(data, results, PREFIX).can_export


@pytest.mark.parametrize('suffix', ['assignments', 'assignments_by_person', 'penalties'])
def test_changed_or_partial_result_files_block_export(schedule, suffix):
    data, results = schedule
    save_solution(data, results)
    (results / f'{PREFIX}_{suffix}.json').write_text('partial')
    assert not result_state(data, results, PREFIX).can_export


def test_failed_new_run_does_not_make_previous_results_current(schedule):
    data, results = schedule
    old = save_solution(data, results)
    run = begin_run(data, results, PREFIX)
    assert not result_state(data, results, PREFIX).can_export
    finish_run(results, PREFIX, run, 'infeasible', 'Conflicting manual assignments')
    manifest = json.loads((results / f'{PREFIX}_run.json').read_text())
    assert manifest['result']['run_id'] == old
    assert not result_state(data, results, PREFIX).can_export
    assert 'older' in result_state(data, results, PREFIX).message


def test_interrupted_search_can_export_only_its_own_saved_solution(schedule):
    data, results = schedule
    save_solution(data, results)
    run = begin_run(data, results, PREFIX)
    finish_run(results, PREFIX, run, 'interrupted')
    assert not result_state(data, results, PREFIX).can_export
    run = begin_run(data, results, PREFIX)
    record_result(results, PREFIX, run)
    finish_run(results, PREFIX, run, 'interrupted')
    assert result_state(data, results, PREFIX).can_export


def test_corrupt_metadata_blocks_export(schedule):
    data, results = schedule
    save_solution(data, results)
    (results / f'{PREFIX}_run.json').write_text('{')
    assert not result_state(data, results, PREFIX).can_export


def test_infeasible_cli_run_returns_failure_and_preserves_previous_files(schedule):
    data, results = schedule
    save_solution(data, results)
    previous = (results / f'{PREFIX}_assignments.json').read_text()
    groups = [{'id': f'G1_1_1_{index}', 'name': 'Lesson', 'family': 'Teaching', 'week': 1,
               'day': 'Monday', 'assignee': name}
              for index, name in enumerate(('Alice', 'Bob'), 1)]
    (data / f'processed/{PREFIX}_groups.json').write_text(json.dumps(groups))
    (data / 'team_members.json').write_text(json.dumps([
        {'name': name, 'teaching_role': 'assistant'} for name in ('Alice', 'Bob')
    ]))
    record_stage(data, PREFIX, 'aggregation', aggregation_inputs(data, PREFIX))
    script = Path(__file__).resolve().parents[1] / 'src/step_04_run_solver.py'
    result = subprocess.run([sys.executable, str(script), PREFIX], cwd=data.parent,
                            text=True, capture_output=True, timeout=15)
    assert result.returncode != 0
    assert 'infeasible' in result.stderr
    assert (results / f'{PREFIX}_assignments.json').read_text() == previous
    manifest = json.loads((results / f'{PREFIX}_run.json').read_text())
    assert manifest['latest_run']['status'] == 'infeasible'
    assert not result_state(data, results, PREFIX).can_export


def test_successful_cli_run_produces_verified_exportable_result(schedule):
    data, results = schedule
    script = Path(__file__).resolve().parents[1] / 'src/step_04_run_solver.py'
    result = subprocess.run([sys.executable, str(script), PREFIX], cwd=data.parent,
                            text=True, capture_output=True, timeout=15)
    assert result.returncode == 0, result.stderr
    assert result_state(data, results, PREFIX).can_export
    result = subprocess.run([sys.executable, str(script.with_name('step_05_export_csv.py')), PREFIX],
                            cwd=data.parent, text=True, capture_output=True, timeout=15)
    assert result.returncode == 0, result.stderr
    assert 'Alice' in (results / f'{PREFIX}_filled.csv').read_text()


def test_missing_export_input_fails_without_replacing_previous_csv(schedule):
    data, results = schedule
    save_solution(data, results)
    (data / f'raw/{PREFIX}.csv').unlink()
    output = results / f'{PREFIX}_filled.csv'
    output.write_text('previous export')
    script = Path(__file__).resolve().parents[1] / 'src/step_05_export_csv.py'
    result = subprocess.run([sys.executable, str(script), PREFIX], cwd=data.parent,
                            text=True, capture_output=True, timeout=15)
    assert result.returncode != 0
    assert output.read_text() == 'previous export'


def test_summary_rejects_stale_results_before_fetching_topics(schedule, monkeypatch):
    from src.step_06_generate_summary import generate_summaries
    data, results = schedule
    save_solution(data, results)
    (data / 'team_members.json').write_text('[]')
    monkeypatch.chdir(data.parent)
    with patch('src.step_06_generate_summary.fetch_sheet_topics') as fetch:
        with pytest.raises(RuntimeError, match='out of date'):
            generate_summaries(PREFIX)
        fetch.assert_not_called()


def test_interrupted_result_does_not_display_previous_chart(schedule):
    from src.run_status import chart_is_current, record_chart
    data, results = schedule
    run = save_solution(data, results)
    chart = results / f'{PREFIX}_effort_chart.svg'
    chart.write_text('<svg/>')
    record_chart(results, PREFIX, run)
    assert chart_is_current(results, PREFIX)
    run = begin_run(data, results, PREFIX)
    record_result(results, PREFIX, run)
    finish_run(results, PREFIX, run, 'interrupted')
    assert result_state(data, results, PREFIX).can_export
    assert not chart_is_current(results, PREFIX)


def test_empty_schedule_is_a_valid_completed_search(schedule, monkeypatch):
    from src.step_04_run_solver import run_solver
    data, results = schedule
    (data / f'processed/{PREFIX}_groups.json').write_text('[]')
    (data / 'team_members.json').write_text('[]')
    (data / f'raw/{PREFIX}.csv').write_text('Week,Day,Time,TODO,Assignee,EFFORT\n')
    prepare_processing(data)
    monkeypatch.chdir(data.parent)
    run_solver(PREFIX)
    assert json.loads((results / f'{PREFIX}_assignments.json').read_text()) == {}
    assert result_state(data, results, PREFIX).can_export


def test_ctrl_c_preserves_best_saved_solution(schedule, monkeypatch):
    from src.step_04_run_solver import run_solver
    data, results = schedule
    monkeypatch.chdir(data.parent)

    class InterruptedSolver:
        def __init__(self, *args, **kwargs):
            pass
        def extract_solution(self, provider):
            return {'G1_1_1_1': {'assignee': 'Alice'}}, []
        def solve(self, solution_callback):
            solution_callback(self)
            raise KeyboardInterrupt

    with patch('src.step_04_run_solver.SATSolver', InterruptedSolver):
        run_solver(PREFIX)
    assert result_state(data, results, PREFIX).can_export
    assert 'stopped' in result_state(data, results, PREFIX).message


def test_stale_conversion_is_rejected_then_search_rebuilds_it(schedule, monkeypatch):
    from src.step_04_run_solver import run_solver
    from src.step_05_export_csv import export_csv_for_month
    from src.preprocessing import stage_is_current
    data, results = schedule
    monkeypatch.chdir(data.parent)
    (data / 'team_members.json').write_text(json.dumps([
        {'name': name, 'role': 'leader', 'both': False} for name in ('Alice', 'Bob')
    ]))
    (data / 'raw/task_availability.csv').write_text('Name,Role,Work,New duty\nAlice,leader,Yes,No\nBob,leader,No,Yes\n')
    (data / 'raw/calendar_availability.csv').write_text(',,,\n,,,\n,,,\n,,,Week 1\n,,,2026-01-05\n,,,Mon\n,Alice,,20-21\n,Bob,,20-21\n')
    (data / f'raw/{PREFIX}.csv').write_text('Week,Day,Time,TODO,Assignee,EFFORT\n1,Monday,20-21,New duty,,1\n')
    with pytest.raises(RuntimeError, match='out of date'):
        run_solver(PREFIX)
    assert not result_state(data, results, PREFIX).can_export
    # The same aggregation entry point used by Search repairs conversion first.
    with patch.object(aggregation, 'DATA_DIR', data), patch.object(aggregation, 'PROCESSED_DIR', data / 'processed'):
        aggregation.aggregate_groups(PREFIX)
    assert stage_is_current(data, PREFIX, 'conversion')
    assert stage_is_current(data, PREFIX, 'aggregation')
    run_solver(PREFIX)
    export_csv_for_month(PREFIX)
    import pandas as pd
    exported = pd.read_csv(results / f'{PREFIX}_filled.csv')
    assert exported.iloc[0]['TODO'] == 'New duty'
    assert exported.iloc[0]['Assignee'] == 'Bob'


def test_interrupting_a_new_snapshot_preserves_the_previous_complete_one(schedule):
    from src import step_04_run_solver as runner
    from src.run_status import atomic_write_json
    data, results = schedule
    groups = json.loads((data / f'processed/{PREFIX}_groups.json').read_text())
    members = json.loads((data / 'team_members.json').read_text())
    run = begin_run(data, results, PREFIX)
    with patch.object(runner, 'generate_effort_chart'):
        runner.save_results({'G1_1_1_1': {'assignee': 'Alice'}}, [], results, PREFIX, groups,
                            team_members=members, run_id=run)
        previous = result_file(results, PREFIX, 'assignments')

        def write_then_interrupt(path, value):
            atomic_write_json(path, value)
            if path.name.endswith('_assignments.json'):
                raise KeyboardInterrupt

        with patch.object(runner, 'atomic_write_json', side_effect=write_then_interrupt):
            with pytest.raises(KeyboardInterrupt):
                runner.save_results({'G1_1_1_1': {'assignee': None}}, [], results, PREFIX, groups,
                                    team_members=members, run_id=run)
    finish_run(results, PREFIX, run, 'interrupted')
    assert result_file(results, PREFIX, 'assignments') == previous
    assert json.loads(previous.read_text())['G1_1_1_1']['assignee'] == 'Alice'
    assert result_state(data, results, PREFIX).can_export


def test_interruption_after_publish_does_not_depend_on_convenience_copies(schedule):
    from src import step_04_run_solver as runner
    data, results = schedule
    groups = json.loads((data / f'processed/{PREFIX}_groups.json').read_text())
    members = json.loads((data / 'team_members.json').read_text())
    run = begin_run(data, results, PREFIX)
    with patch.object(runner, 'generate_effort_chart'), patch.object(runner, 'atomic_copy', side_effect=KeyboardInterrupt):
        with pytest.raises(KeyboardInterrupt):
            runner.save_results({'G1_1_1_1': {'assignee': 'Alice'}}, [], results, PREFIX, groups,
                                team_members=members, run_id=run)
    finish_run(results, PREFIX, run, 'interrupted')
    assert not (results / f'{PREFIX}_assignments.json').exists()
    assert result_state(data, results, PREFIX).can_export
    assert json.loads(result_file(results, PREFIX, 'assignments').read_text())['G1_1_1_1']['assignee'] == 'Alice'


def test_old_convenience_copy_cannot_replace_the_published_solution(schedule):
    from src import step_04_run_solver as runner
    data, results = schedule
    groups = json.loads((data / f'processed/{PREFIX}_groups.json').read_text())
    members = json.loads((data / 'team_members.json').read_text())
    run = begin_run(data, results, PREFIX)
    with patch.object(runner, 'generate_effort_chart'):
        runner.save_results({'G1_1_1_1': {'assignee': 'Alice'}}, [], results, PREFIX, groups,
                            team_members=members, run_id=run)
    finish_run(results, PREFIX, run, 'optimal')
    (results / f'{PREFIX}_assignments.json').write_text('broken convenience copy')
    assert result_state(data, results, PREFIX).can_export
    assert json.loads(result_file(results, PREFIX, 'assignments').read_text())['G1_1_1_1']['assignee'] == 'Alice'
