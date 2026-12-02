"""Candidate selection and assignment provenance shared by solving and reporting."""

from collections import defaultdict


class AssignmentPolicy:
    def __init__(self, groups, team_members):
        self.members = {member['name']: member for member in team_members}
        self.forced_groups = set()
        by_week = defaultdict(list)
        for group in groups:
            if group.get('name') is not None and group.get('week') is not None:
                by_week[(group['name'], group['week'])].append(group)
        for weekly_groups in by_week.values():
            candidates = {name for group in weekly_groups for name in self.candidates(group)}
            if len(candidates) == len(weekly_groups):
                self.forced_groups.update(group['id'] for group in weekly_groups)

    def candidates(self, group):
        if group.get('assignee'):
            return [group['assignee']]
        names = group.get('filtered_priority_candidates_list') or group.get('filtered_candidates_list', [])
        return sorted({name for name in names if not self.members.get(name, {}).get('locked', False)})

    def classify(self, group, person):
        if not person:
            return 'unassigned'
        if group.get('assignee') == person:
            return 'manual'
        candidates = self.candidates(group)
        if person not in candidates:
            return 'automatic'
        if person in group.get('filtered_priority_candidates_list', []):
            return 'priority'
        if len(candidates) == 1 or group['id'] in self.forced_groups:
            return 'forced'
        return 'automatic'

    def is_exempt(self, group, person):
        return self.classify(group, person) in {'manual', 'priority', 'forced'}


def validate_team_references(groups, team_members):
    names = [member.get('name') for member in team_members]
    if any(not isinstance(name, str) or not name.strip() for name in names) or len(names) != len(set(names)):
        raise ValueError('Team members must have unique, nonempty names. Correct Configure Team before searching.')
    known = set(names)
    unknown = defaultdict(set)
    for group in groups:
        references = {group['assignee']} if group.get('assignee') else set()
        for field in ('candidates_list', 'filtered_candidates_list', 'priority_candidates_list', 'filtered_priority_candidates_list'):
            references.update(group.get(field, []))
        for name in references - known:
            unknown[str(name)].add(group.get('name', group['id']))
    if unknown:
        details = '; '.join(f"{name!r} ({', '.join(sorted(tasks)[:3])})" for name, tasks in sorted(unknown.items()))
        raise ValueError(f'Unknown team members: {details}. Add them in Configure Team or correct the source names before searching.')
