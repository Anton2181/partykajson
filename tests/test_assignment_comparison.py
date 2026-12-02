from copy import deepcopy

import pytest

from src.assignment_alternatives import AssignmentAlternatives
from src.assignment_comparison import AssignmentComparison


def comparison(*, target=None, other=None, members=None, task_types=None, config=None):
    groups = [
        {'id': 'G1_1_1_1', 'name': 'Work', 'family': 'General', 'week': 1, 'day': 'Monday',
         'role': 'any', 'effort': 2, 'filtered_candidates_list': ['Alice', 'Bob'],
         'tasks': [['T1', 'Work']], **(target or {})},
        {'id': 'G1_1_2_1', 'name': 'Other', 'family': 'General', 'week': 1, 'day': 'Monday',
         'role': 'any', 'effort': 2, 'filtered_candidates_list': ['Alice', 'Bob', 'Carol'],
         'tasks': [['T2', 'Other']], **(other or {})},
    ]
    members = members or [{'name': name, 'role': 'leader'} for name in ('Alice', 'Bob', 'Carol')]
    tasks = [
        {'id': 'T1', 'name': 'Work', 'week': 1, 'day': 'Monday', 'time_slot': '20-21', 'effort': 2},
        {'id': 'T2', 'name': 'Other', 'week': 1, 'day': 'Monday', 'time_slot': '21-22', 'effort': 2},
    ]
    calendar = {'Week 1': {'Mon': {'date': '2026-01-05', 'time_slots': {
        '20-21': ['Alice', 'Bob', 'Carol'], '21-22': ['Alice', 'Bob', 'Carol'],
    }}}}
    assignments = {'G1_1_1_1': {'assignee': 'Alice'}, 'G1_1_2_1': {'assignee': 'Bob'}}
    model = AssignmentAlternatives(tasks, groups, calendar,
                                   task_types or [{'name': t['name'], 'candidates': ['Alice', 'Bob', 'Carol']} for t in tasks],
                                   assignments)
    service = AssignmentComparison(model, groups, members, config or {
        'ladder': ['Unassigned Group', 'Effort Equalization'], 'effort_threshold': 2,
    })
    return service


def test_workload_and_exact_penalties_keep_every_other_assignment_fixed():
    service = comparison()
    preview = service.preview('G1_1_1_1', 'Bob')
    workload = {row.person: row for row in preview.workloads}
    assert (workload['Alice'].effort_before, workload['Alice'].effort_after) == (2, 0)
    assert (workload['Bob'].effort_before, workload['Bob'].effort_after) == (2, 4)
    assert (workload['Bob'].assignments_before, workload['Bob'].assignments_after) == (1, 2)
    result = service.compare_penalties('G1_1_1_1', 'Bob')
    # Reoptimizing the other assignment could restore balance; the preview cannot.
    assert result.before == 4
    assert result.after == 12
    assert [(change.rule, change.delta) for change in result.changes] == [('Effort Equalization', 8)]


def test_preview_and_scoring_do_not_mutate_inputs_or_write_files(tmp_path, monkeypatch):
    service = comparison()
    before = deepcopy((service.groups, service.members, service.config, service.alternatives.targets, service.assignments))
    monkeypatch.chdir(tmp_path)
    service.preview('G1_1_1_1', 'Bob')
    service.compare_penalties('G1_1_1_1', 'Bob')
    assert (service.groups, service.members, service.config, service.alternatives.targets, service.assignments) == before
    assert list(tmp_path.iterdir()) == []


def test_missing_task_availability_is_an_explicit_override_and_can_be_scored():
    service = comparison(target={'filtered_candidates_list': ['Alice']}, task_types=[
        {'name': 'Work', 'candidates': ['Alice']}, {'name': 'Other', 'candidates': ['Bob']},
    ])
    preview = service.preview('G1_1_1_1', 'Bob')
    assert any(check.name == 'Task availability' and 'override' in check.detail for check in preview.checks)
    assert service.compare_penalties('G1_1_1_1', 'Bob').after == 12


def test_role_lock_priority_and_calendar_adjustments_are_visible():
    service = comparison(target={'role': 'follower', 'filtered_priority_candidates_list': ['Alice']},
                         members=[{'name': 'Alice', 'role': 'leader'}, {'name': 'Bob', 'role': 'leader', 'locked': True},
                                  {'name': 'Carol', 'role': 'follower'}])
    service.alternatives.calendar['Week 1']['Mon']['time_slots']['20-21'] = ['Alice']
    checks = service.preview('G1_1_1_1', 'Bob').checks
    warnings = {check.name for check in checks if check.severity == 'warning'}
    assert {'Role', 'Automatic assignments', 'Priority list', 'Date and time'} <= warnings


@pytest.mark.parametrize('reverse', [False, True])
def test_hard_exclusivity_is_reported_in_either_direction(reverse):
    links = {'exclusive_groups': [['G1_1_1_1' if reverse else 'G1_1_2_1', 'Other']]}
    service = comparison(**({'other': links} if reverse else {'target': links}))
    assert any(check.severity == 'blocked' and check.name == 'Conflicting duty'
               for check in service.preview('G1_1_1_1', 'Bob').checks)
    result = service.compare_penalties('G1_1_1_1', 'Bob')
    assert result.after is None
    assert 'hard scheduling constraint' in result.message


def test_manual_exclusivity_override_is_distinguished_from_a_hard_block():
    service = comparison(target={'exclusive_groups': [['G1_1_2_1', 'Other']]}, other={'assignee': 'Bob'})
    checks = service.preview('G1_1_1_1', 'Bob').checks
    assert any(check.name == 'Conflicting duty' and 'Manual overlap' in check.detail for check in checks)
    assert not any(check.severity == 'blocked' for check in checks)
    assert service.compare_penalties('G1_1_1_1', 'Bob').after == 12


def test_time_overlap_is_a_review_warning_without_inventing_a_hard_constraint():
    service = comparison()
    service.alternatives.tasks['T2']['time_slot'] = '20-22'
    checks = service.preview('G1_1_1_1', 'Bob').checks
    assert any(check.name == 'Overlapping duty' and check.severity == 'warning' for check in checks)
    assert not any(check.severity == 'blocked' for check in checks)
    assert service.compare_penalties('G1_1_1_1', 'Bob').after == 12


def test_teaching_and_prohibited_pair_conflicts_are_hard_blocks():
    service = comparison(target={'name': 'Class', 'family': 'Teaching'},
                         other={'name': 'Class', 'family': 'Teaching'}, members=[
                             {'name': 'Alice', 'role': 'leader', 'teaching_role': 'teacher'},
                             {'name': 'Bob', 'role': 'leader', 'teaching_role': 'assistant'},
                             {'name': 'Carol', 'role': 'leader', 'teaching_role': 'assistant'},
                         ])
    service.alternatives.assignments['G1_1_2_1']['assignee'] = 'Carol'
    service.assignments['G1_1_2_1'] = 'Carol'
    assert any(check.name == 'Teaching partners' and check.severity == 'blocked'
               for check in service.preview('G1_1_1_1', 'Bob').checks)
    assert service.compare_penalties('G1_1_1_1', 'Bob').after is None
    service = comparison(target={'name': 'Class'}, other={'name': 'Class'}, config={
        'ladder': ['Unassigned Group'], 'prohibited_pairs': [['Bob', 'Carol']], 'effort_threshold': 2,
    })
    service.alternatives.assignments['G1_1_2_1']['assignee'] = 'Carol'
    service.assignments['G1_1_2_1'] = 'Carol'
    assert any(check.name == 'Prohibited pairs' and check.severity == 'blocked'
               for check in service.preview('G1_1_1_1', 'Bob').checks)
    assert service.compare_penalties('G1_1_1_1', 'Bob').after is None


def test_unknown_member_cannot_be_scored():
    service = comparison()
    assert any(check.name == 'Team member' and check.severity == 'blocked'
               for check in service.preview('G1_1_1_1', 'Unknown').checks)
    assert service.compare_penalties('G1_1_1_1', 'Unknown').after is None


def test_fixed_evaluation_rejects_an_incomplete_schedule():
    from src.solver.solver import SATSolver
    service = comparison()
    solver = SATSolver(service.groups, service.members, service.config)
    with pytest.raises(ValueError, match='every group'):
        solver.evaluate_assignments({'G1_1_1_1': 'Alice'})


def test_dynamic_targets_and_disabled_rules_use_the_solver_settings():
    service = comparison(config={'ladder': ['Unassigned Group', 'Effort Equalization'], 'effort_threshold': 0})
    result = service.compare_penalties('G1_1_1_1', 'Bob')
    assert (result.target_before, result.target_after) == (1, 0)
    assert sum(change.delta for change in result.changes) == result.after - result.before
    service = comparison(config={'ladder': ['Unassigned Group', 'Effort Equalization'],
                                 'disabled_rules': ['Effort Equalization'], 'effort_threshold': 2})
    result = service.compare_penalties('G1_1_1_1', 'Bob')
    assert result.before == result.after == 0
    assert result.changes == ()


def test_filling_an_unassigned_group_shows_coverage_and_fairness_tradeoffs():
    service = comparison()
    service.alternatives.assignments['G1_1_1_1']['assignee'] = None
    service.assignments['G1_1_1_1'] = None
    preview = service.preview('G1_1_1_1', 'Bob')
    assert preview.current_assignee is None
    assert len(preview.workloads) == 1
    result = service.compare_penalties('G1_1_1_1', 'Bob')
    changes = {change.rule: change.delta for change in result.changes}
    assert changes == {'Unassigned Group': -10, 'Effort Equalization': 4}
    assert (result.before, result.after) == (18, 12)
