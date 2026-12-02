
import json
import pathlib
import sys
import math

# Resolve imports from the source tree even when launched outside the project.
if __package__ in (None, ""):
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from src.solver.solver import SATSolver
from src.assignment_policy import AssignmentPolicy
from src.preprocessing import require_preprocessing_current
from src.run_status import atomic_write_json, begin_run, finish_run, record_result, result_state, new_snapshot, atomic_copy

# Pre-load Matplotlib to avoid font cache building delay during solve
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

def load_json(path):
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)
        
def calculate_dynamic_effort_threshold(groups, team_members):
    policy = AssignmentPolicy(groups, team_members)
    available = {person for group in groups for person in policy.candidates(group)
                 if not policy.members.get(person, {}).get('locked', False)}
    auto_effort = sum(group.get('effort', 0.0) for group in groups
                      if any(not policy.is_exempt(group, person) for person in policy.candidates(group)))
    return math.floor(auto_effort / len(available)) if available else 0.0


def run_solver(source_prefix=None):
    data_dir = pathlib.Path('data')
    results_dir = data_dir / 'results'
    results_dir.mkdir(parents=True, exist_ok=True)
    config_path = data_dir / 'penalty_config.json'
    config = load_json(config_path) if config_path.exists() else {}
    if not source_prefix:
        scope = config.get('scope', {})
        source_prefix = (f"{scope['month'].lower()}_{scope['year']}"
                         if 'month' in scope and 'year' in scope
                         else scope.get('prefix', 'january_2026'))
    run_id = begin_run(data_dir, results_dir, source_prefix)
    solver = None
    try:
        require_preprocessing_current(data_dir, source_prefix)
        config = load_json(config_path) if config_path.exists() else {}
        groups_file = data_dir / 'processed' / f'{source_prefix}_groups.json'
        print(f'Loading groups from {groups_file}...')
        groups = load_json(groups_file)
        team_members = load_json(data_dir / 'team_members.json')
        effort_threshold = config.get('effort_threshold', 8.0)
        if float(effort_threshold) == 0.0:
            effort_threshold = calculate_dynamic_effort_threshold(groups, team_members)
            print(f'Dynamic Mode Enabled: Auto-Threshold Calculated as {effort_threshold} effort per person.')
        config['effort_threshold'] = effort_threshold
        print('Initializing Solver...')
        solver = SATSolver(groups, team_members, config=config)

        def on_solution_found(provider):
            assignments, penalties = solver.extract_solution(provider)
            save_results(assignments, penalties, results_dir, source_prefix, groups,
                         effort_threshold, team_members, run_id=run_id)

        print('Solving...')
        assignments, penalties = solver.solve(solution_callback=on_solution_found)
        if solver.last_status not in {'optimal', 'feasible'}:
            message = f'No solution found ({solver.last_status}).'
            raise RuntimeError(message)
        # Empty schedules are valid solutions too.
        save_results(assignments, penalties, results_dir, source_prefix, groups,
                     effort_threshold, team_members, run_id=run_id)
        finish_run(results_dir, source_prefix, run_id, solver.last_status)
    except KeyboardInterrupt:
        finish_run(results_dir, source_prefix, run_id, 'interrupted', 'Search stopped')
        if not result_state(data_dir, results_dir, source_prefix).can_export:
            raise RuntimeError('Search stopped without a usable saved solution.')
    except Exception as error:
        status = solver.last_status if solver is not None else 'failed'
        if status not in {'infeasible', 'unknown', 'model_invalid'}:
            status = 'failed'
        finish_run(results_dir, source_prefix, run_id, status, str(error))
        raise


def save_results(assignments, penalties, results_dir, source_prefix, groups, effort_threshold=8.0, team_members=None, *, run_id=None):
    penalties.sort(key=lambda item: (-item['cost'], item['rule']))
    storage = new_snapshot(results_dir, source_prefix, run_id) if run_id is not None else results_dir
    atomic_write_json(storage / f'{source_prefix}_assignments.json', assignments)
    atomic_write_json(storage / f'{source_prefix}_penalties.json', penalties)
    save_person_report(assignments, penalties, groups,
                       storage / f'{source_prefix}_assignments_by_person.json', team_members)
    generate_effort_chart(assignments, groups, storage / f'{source_prefix}_effort_chart.svg',
                          effort_threshold, team_members=team_members)
    if run_id is not None:
        # Publish only a complete solution. Earlier snapshots remain untouched.
        record_result(results_dir, source_prefix, run_id, directory=storage)
        # Retain the familiar paths as convenience copies; the app reads the snapshot.
        for suffix in ('assignments.json', 'penalties.json', 'assignments_by_person.json', 'effort_chart.svg'):
            source = storage / f'{source_prefix}_{suffix}'
            destination = results_dir / source.name
            if source.exists():
                atomic_copy(source, destination)
            elif suffix == 'effort_chart.svg':
                destination.unlink(missing_ok=True)


def save_person_report(assignments, penalties, groups, output_path, team_members=None):
    # assignments: dict of group_id -> {assignee, method, ...}
    # penalties: list of {person_name, rule, cost, details, ...}
    
    group_map = {g['id']: g for g in groups}
    person_data = {}
    policy = AssignmentPolicy(groups, team_members or [])
    
    # 1. Map Assignments to People
    for g_id, res in assignments.items():
        person = res.get('assignee')
        if not person: continue
        
        if person not in person_data:
            person_data[person] = {
                "assignments": [],
                "penalties": []
            }
            
        group = group_map.get(g_id)
        if not group: continue
        
        person_data[person]["assignments"].append({
            "week": group.get('week'),
            "day": group.get('day'),
            "group_name": group.get('name'),
            "family": group.get('family'),
            "role": group.get('role'),
            "group_id": g_id,
            "method": policy.classify(group, person)
        })
        
    # 2. Map Penalties to People
    for p in penalties:
        # Some penalties are group-based (Unassigned), skip those here unless we want to list them under "Unassigned" person?
        # User asked for "person-week-day-groups-rule broken". "Unassigned" isn't a person.
        person = p.get('person_name')
        if not person: continue # Skip group penalties
        
        if person not in person_data:
            person_data[person] = {
                "assignments": [],
                "penalties": []
            }
            
        person_data[person]["penalties"].append({
            "rule": p.get('rule'),
            "cost": p.get('cost'),
            "details": p.get('details')
        })
        
    # 3. Sort Assignments by Week/Day
    for person in person_data:
        # Sort assignments: Week (asc), Day (custom order if needed, but string comp Tue<Wed works or map)
        # Week is int. Day is string.
        # Simple tuple sort (week, day)
        person_data[person]["assignments"].sort(key=lambda x: (x.get('week', 0), x.get('day') or ''))
        
    atomic_write_json(output_path, person_data)

def generate_effort_chart(assignments, groups, output_path, effort_threshold=8.0, args=None, team_members=None):
    # 1. Map Group ID -> Effort and Original Assignee
    # groups contains the INPUT state
    group_map = {g['id']: g for g in groups}
    
    policy = AssignmentPolicy(groups, team_members or [])
    effort_by_method = {method: {} for method in ('manual', 'priority', 'forced', 'automatic')}
    board_bonus_effort = {}
    all_people = {member['name'] for member in team_members or []}
    for member in team_members or []:
        if member.get('board', False):
            board_bonus_effort[member['name']] = effort_threshold
    for group_id, details in assignments.items():
        person = details.get('assignee')
        if not person:
            continue
        all_people.add(person)
        group = group_map.get(group_id)
        if group is None:
            continue
        method = policy.classify(group, person)
        bucket = effort_by_method[method]
        bucket[person] = bucket.get(person, 0.0) + group.get('effort', 0.0)

    # 4. Sort by Total Effort (Rising)
    people_sorted = sorted(all_people, key=lambda person: (
        sum(bucket.get(person, 0.0) for bucket in effort_by_method.values())
        + board_bonus_effort.get(person, 0.0), person,
    ))
    if not people_sorted:
        output_path.with_suffix('.svg').unlink(missing_ok=True)
        return
    plt.figure(figsize=(12, 5))
    bottom = [0.0] * len(people_sorted)
    buckets = [(method.title(), values) for method, values in effort_by_method.items()]
    buckets.append(('Board credit', board_bonus_effort))
    for label, bucket in buckets:
        values = [bucket.get(person, 0.0) for person in people_sorted]
        plt.bar(people_sorted, values, bottom=bottom, label=label)
        bottom = [base + value for base, value in zip(bottom, values)]

    plt.xticks(rotation=60, ha='right')
    plt.ylabel("Load (Effort)")
    plt.title("Effort per person")
    plt.legend()
    
    # Add dashed line at configured threshold
    plt.axhline(y=effort_threshold, color='black', linestyle='--')
    
    plt.tight_layout()
    # Save as SVG for infinite scalability/sharpness in GUI
    svg_path = output_path.with_suffix('.svg')
    # Atomic write: save to tmp, then rename
    tmp_path = svg_path.with_suffix('.tmp')
    plt.savefig(tmp_path, format='svg')
    plt.close('all')
    
    if tmp_path.exists():
        tmp_path.replace(svg_path)

if __name__ == "__main__":
    p = None
    if len(sys.argv) > 1:
        p = sys.argv[1]
    try:
        run_solver(p)
    except Exception as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
