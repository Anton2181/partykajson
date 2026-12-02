import json
from unittest.mock import patch

from src.assignment_policy import AssignmentPolicy
from src import step_04_run_solver as runner
from src.solver.solver import SATSolver
from src.step_04_run_solver import calculate_dynamic_effort_threshold, generate_effort_chart, save_person_report


def sample_policy():
    team = [{'name': 'Alice'}, {'name': 'Bob'}, {'name': 'Locked', 'locked': True, 'board': True}]
    groups = []
    for index, (name, candidates, extra) in enumerate([
        ('Manual', ['Alice'], {'assignee': 'Locked'}),
        ('Priority', ['Alice', 'Bob'], {'filtered_priority_candidates_list': ['Alice', 'Bob']}),
        ('Single', ['Alice', 'Locked'], {}),
        ('Weekly', ['Alice', 'Bob'], {}),
        ('Weekly', ['Alice', 'Bob'], {'day': 'Tuesday'}),
        ('Choice', ['Alice', 'Bob'], {}),
    ], 1):
        groups.append({'id': f'G1_{index}_1_1', 'name': name, 'week': 1, 'day': 'Monday',
                       'family': 'General', 'effort': float(index),
                       'filtered_candidates_list': candidates, **extra})
    return groups, team


def test_shared_classification_covers_manual_priority_forced_and_automatic():
    groups, team = sample_policy()
    policy = AssignmentPolicy(groups, team)
    assert [policy.classify(group, policy.candidates(group)[0]) for group in groups] == [
        'manual', 'priority', 'forced', 'forced', 'forced', 'automatic',
    ]
    assert policy.candidates(groups[0]) == ['Locked']
    assert policy.candidates(groups[2]) == ['Alice']
    assert policy.classify(groups[0], None) == 'unassigned'
    assert calculate_dynamic_effort_threshold(groups, team) == 3


def test_solver_reports_and_chart_use_the_same_methods(tmp_path):
    groups, team = sample_policy()
    solver = SATSolver(groups, team, config={
        'ladder': ['Unassigned Group'], 'effort_threshold': 10, 'time_limit_seconds': 2,
    })
    assignments, penalties = solver.solve()
    expected = ['manual', 'priority', 'forced', 'forced', 'forced', 'automatic']
    assert [assignments[group['id']]['method'] for group in groups] == expected
    assert all(solver.is_exempt_assignment(group, assignments[group['id']]['assignee'])
               == (method != 'automatic') for group, method in zip(groups, expected))
    output = tmp_path / 'people.json'
    save_person_report(assignments, penalties, groups, output, team)
    report = json.loads(output.read_text())
    methods = {task['group_id']: task['method'] for person in report.values() for task in person['assignments']}
    assert methods == {group_id: row['method'] for group_id, row in assignments.items()}
    with patch('src.step_04_run_solver.plt.bar', wraps=runner.plt.bar) as bars:
        generate_effort_chart(assignments, groups, tmp_path / 'effort.svg', 10, team_members=team)
    totals = {call.kwargs['label']: sum(call.args[1]) for call in bars.call_args_list}
    assert totals == {'Manual': 1, 'Priority': 2, 'Forced': 12, 'Automatic': 6, 'Board credit': 10}


def test_empty_filtered_candidates_never_fall_back_to_unfiltered_candidates():
    group = {'id': 'G', 'name': 'Work', 'week': 1, 'filtered_candidates_list': [],
             'candidates_list': ['Alice']}
    assert AssignmentPolicy([group], [{'name': 'Alice'}]).candidates(group) == []


def test_weighted_ladder_allows_lower_priority_tradeoffs():
    group = {'id': 'G1_1_1_1', 'name': 'Work', 'week': 1, 'day': 'Monday', 'effort': 4,
             'filtered_candidates_list': ['Alice']}
    solver = SATSolver([group], [{'name': 'Alice'}], config={
        'ladder': ['Unassigned Group', 'Effort Equalization'],
        'penalty_ratio': 10, 'effort_threshold': 0, 'time_limit_seconds': 2,
    })
    result, penalties = solver.solve()
    assert result[group['id']]['assignee'] is None
    assert next(p['cost'] for p in penalties if p['rule'] == 'Unassigned Group') == 10


def test_unknown_candidates_are_rejected_before_model_creation():
    import pytest
    for field in ('candidates_list', 'filtered_candidates_list', 'filtered_priority_candidates_list'):
        group = {'id': 'G', 'name': 'Door', field: ['Unknown']}
        with pytest.raises(ValueError, match='Unknown.*Configure Team'):
            SATSolver([group], [{'name': 'Alice'}], config={'ladder': ['Unassigned Group']})


def test_unknown_manual_assignee_is_rejected_even_when_other_candidates_are_valid():
    import pytest
    group = {'id': 'G', 'name': 'Door', 'assignee': 'Alcie', 'filtered_candidates_list': ['Alice']}
    with pytest.raises(ValueError, match='Alcie'):
        SATSolver([group], [{'name': 'Alice'}], config={'ladder': ['Unassigned Group']})
