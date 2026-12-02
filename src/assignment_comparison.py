"""Read-only replacement checks and fixed-schedule penalty comparisons."""

from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass

from .assignment_alternatives import DAY_SHORT
from .assignment_policy import dynamic_effort_threshold
from .solver.solver import SATSolver


@dataclass(frozen=True)
class Check:
    name: str
    detail: str
    severity: str = 'ok'


@dataclass(frozen=True)
class WorkloadChange:
    person: str
    effort_before: float
    effort_after: float
    assignments_before: int
    assignments_after: int


@dataclass(frozen=True)
class PenaltyChange:
    rule: str
    before: int
    after: int

    @property
    def delta(self):
        return self.after - self.before


@dataclass
class PenaltyComparison:
    before: int | None = None
    after: int | None = None
    changes: tuple[PenaltyChange, ...] = ()
    message: str = ''
    target_before: float | None = None
    target_after: float | None = None


@dataclass
class ReplacementPreview:
    current_assignee: str | None
    replacement: str
    checks: list[Check]
    workloads: list[WorkloadChange]


def _context(group):
    return group.get('name'), group.get('week'), DAY_SHORT.get(group.get('day'), group.get('day'))


def _day(group):
    return group.get('week'), DAY_SHORT.get(group.get('day'), group.get('day'))


def _linked(group, field, other_id):
    return any(reference[0] == other_id for reference in group.get(field, []))


def _hours(slot):
    if slot == 'All':
        return 0, 24
    try:
        start, end = (float(value) for value in slot.split('-'))
        return start, end if end > start else end + 24
    except (AttributeError, TypeError, ValueError):
        return None


def _overlaps(first_tasks, second_tasks):
    first = [_hours(task.get('time_slot')) for task in first_tasks]
    second = [_hours(task.get('time_slot')) for task in second_tasks]
    return any(a[0] < b[1] and b[0] < a[1] for a in first if a for b in second if b)


class AssignmentComparison:
    def __init__(self, alternatives, groups, team_members, config):
        self.alternatives = alternatives
        self.groups = deepcopy(groups)
        self.members = deepcopy(team_members)
        self.member_map = {member['name']: member for member in self.members}
        self.config = deepcopy(config)
        self.assignments = {group['id']: alternatives.assignee(group['id']) for group in self.groups}
        self._baseline = None
        self._baseline_computed = False

    def _effort(self, group_id):
        group = self.alternatives.targets[group_id]
        if 'effort' in group:
            return float(group['effort'])
        return sum(float(task.get('effort', 0)) for task in self.alternatives.tasks_for(group_id))

    def preview(self, group_id, person):
        model = self.alternatives
        group = model.targets[group_id]
        current = model.assignee(group_id)
        checks = []
        member = self.member_map.get(person)
        if member is None:
            checks.append(Check('Team member', 'Add this person in Configure Team before assigning.', 'blocked'))
        else:
            required = group.get('role', 'any')
            role = member.get('role')
            if required == 'any' or member.get('both') or role == required:
                checks.append(Check('Role', f"Matches the {required} role."))
            else:
                checks.append(Check('Role', f"Requires {required}; this person's role is {role or 'not configured'}. Role adjustment is needed.", 'warning'))
            if member.get('locked'):
                checks.append(Check('Automatic assignments', 'Locked member: an explicit manual assignment is required.', 'warning'))

        tasks = model.tasks_for(group_id)
        missing_types = sorted({task['name'] for task in tasks if person not in model.capabilities.get(task['name'].strip(), set())})
        if not tasks or len(tasks) != len(group.get('tasks', [])):
            checks.append(Check('Task availability', 'Task details are incomplete; availability cannot be fully checked.', 'warning'))
        elif missing_types:
            checks.append(Check('Task availability', 'Manual task-availability override required: ' + '; '.join(missing_types), 'warning'))
        else:
            checks.append(Check('Task availability', 'Declared availability covers every task type.'))
        calendar_missing = []
        for task in tasks:
            slots = model.calendar_day(task).get('time_slots', {})
            names = set(slots.get(str(task.get('time_slot')).strip(), [])) | set(slots.get('All', []))
            if not task.get('day') or not task.get('time_slot') or person not in names:
                calendar_missing.append(task.get('time_slot') or 'unspecified time')
        if not tasks or calendar_missing:
            checks.append(Check('Date and time', 'Date/time availability needs verification or a manual override.', 'warning'))
        else:
            checks.append(Check('Date and time', 'Available throughout all included time slots.'))
        priority = group.get('filtered_priority_candidates_list', [])
        if priority and person not in priority:
            checks.append(Check('Priority list', 'Outside the priority list; an explicit manual assignment overrides it.', 'warning'))
        if group.get('assignee') and group['assignee'] != person:
            checks.append(Check('Current assignment', f"Replaces an existing manual assignment to {group['assignee']}.", 'warning'))

        after = {target_id: model.assignee(target_id) for target_id in model.targets}
        after[group_id] = person
        conflicts = 0
        for other_id, other in model.targets.items():
            if other_id == group_id or after[other_id] != person:
                continue
            hard = _linked(group, 'exclusive_groups', other_id) or _linked(other, 'exclusive_groups', group_id)
            soft = _linked(group, 'soft_exclusive_groups', other_id) or _linked(other, 'soft_exclusive_groups', group_id)
            overlap = (group.get('day') and _day(group) == _day(other) and
                       _overlaps(tasks, model.tasks_for(other_id)))
            if hard or soft or overlap:
                conflicts += 1
                label = model.duties_label(other_id)
                if hard and other.get('assignee') != person:
                    checks.append(Check('Conflicting duty', f'Hard exclusivity conflict: {label}', 'blocked'))
                elif hard:
                    checks.append(Check('Conflicting duty', f'Manual overlap override: {label}. The solver permits this when both duties are manually assigned.', 'warning'))
                elif soft:
                    checks.append(Check('Conflicting duty', f'Soft exclusivity overlap: {label}. This can add a penalty.', 'warning'))
                else:
                    checks.append(Check('Overlapping duty', f'Time overlaps with {label}. Check whether the duties can be combined.', 'warning'))
        if not conflicts:
            checks.append(Check('Existing duties', 'No known exclusivity or time-overlap conflicts.'))

        peers = {assigned for target_id, assigned in after.items()
                 if assigned and _context(model.targets[target_id]) == _context(group)}
        prohibited = [other for other in peers if other != person and
                      any(set(pair) == {person, other} for pair in self.config.get('prohibited_pairs', []))]
        if prohibited:
            checks.append(Check('Prohibited pairs', 'Cannot share this group with ' + ', '.join(sorted(prohibited)) + '.', 'blocked'))
        else:
            checks.append(Check('Prohibited pairs', 'No prohibited pairing in this group.'))
        if group.get('family') == 'Teaching':
            people = {assigned for target_id, assigned in after.items() if assigned and
                      model.targets[target_id].get('family') == 'Teaching' and
                      _context(model.targets[target_id]) == _context(group)}
            unknown = people - self.member_map.keys()
            assistants = {name for name in people if self.member_map.get(name, {}).get('teaching_role', 'teacher') == 'assistant'}
            teachers = people - assistants - unknown
            if unknown:
                checks.append(Check('Teaching partners', 'Teaching roles are unknown for: ' + ', '.join(sorted(unknown)), 'blocked'))
            elif len(assistants) > 1:
                checks.append(Check('Teaching partners', 'This would assign more than one assistant to the same Teaching group.', 'blocked'))
            elif assistants and not teachers:
                checks.append(Check('Teaching partners', 'An assistant needs a teacher in this Teaching group.', 'blocked'))
            else:
                checks.append(Check('Teaching partners', f'Compatible: {len(teachers)} teacher(s), {len(assistants)} assistant(s).'))

        workloads = []
        for name in dict.fromkeys(name for name in (current, person) if name):
            before_ids = [target_id for target_id in model.targets if model.assignee(target_id) == name]
            after_ids = [target_id for target_id in model.targets if after[target_id] == name]
            workloads.append(WorkloadChange(name, sum(self._effort(target_id) for target_id in before_ids),
                                            sum(self._effort(target_id) for target_id in after_ids), len(before_ids), len(after_ids)))
        return ReplacementPreview(current, person, checks, workloads)

    def _score(self, groups, assignments):
        config = deepcopy(self.config)
        if float(config.get('effort_threshold', 8)) == 0:
            config['effort_threshold'] = dynamic_effort_threshold(groups, self.members)
        config['time_limit_seconds'] = 2
        solver = SATSolver(groups, self.members, config=config)
        score = solver.evaluate_assignments(assignments)
        return score, solver.last_status, config.get('effort_threshold', 8)

    def compare_penalties(self, group_id, person):
        if group_id not in self.assignments:
            return PenaltyComparison(message='Run Search to compare penalties for this ungrouped task.')
        if person not in self.member_map:
            return PenaltyComparison(message='Add this person in Configure Team before comparing penalties.')
        if not self._baseline_computed:
            self._baseline = self._score(self.groups, self.assignments)
            self._baseline_computed = True
        before, before_status, target_before = self._baseline
        if before is None:
            return PenaltyComparison(message=f'The current fixed schedule could not be scored ({before_status}). Run Search again.')
        groups = deepcopy(self.groups)
        next(group for group in groups if group['id'] == group_id)['assignee'] = person
        assignments = {**self.assignments, group_id: person}
        after, after_status, target_after = self._score(groups, assignments)
        if after is None:
            message = ('This replacement violates a hard scheduling constraint with the other assignees fixed.'
                       if after_status == 'infeasible' else f'Penalty comparison could not finish ({after_status}).')
            return PenaltyComparison(before=before['total_cost'], message=message)
        by_rule_before, by_rule_after = defaultdict(int), defaultdict(int)
        for penalty in before['penalties']:
            by_rule_before[penalty['rule']] += penalty['cost']
        for penalty in after['penalties']:
            by_rule_after[penalty['rule']] += penalty['cost']
        other_before = before['total_cost'] - sum(by_rule_before.values())
        other_after = after['total_cost'] - sum(by_rule_after.values())
        if other_before != other_after:
            by_rule_before['Other solver costs'] = other_before
            by_rule_after['Other solver costs'] = other_after
        order = list(dict.fromkeys([*self.config.get('ladder', []), *by_rule_before, *by_rule_after]))
        changes = tuple(PenaltyChange(rule, by_rule_before[rule], by_rule_after[rule]) for rule in order
                        if by_rule_before[rule] != by_rule_after[rule])
        return PenaltyComparison(before['total_cost'], after['total_cost'], changes,
                                 'Models a manual replacement; other assignees and group definitions stay fixed.', target_before, target_after)
