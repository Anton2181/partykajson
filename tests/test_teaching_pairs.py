import pytest

from src.step_03_aggregate_groups import process_groups
from src.solver.solver import SATSolver


def member(name, teaching_role="teacher", role="leader", **attributes):
    result = {"name": name, "role": role, "both": False, **attributes}
    if teaching_role is not None:
        result["teaching_role"] = teaching_role
    return result


def slot(index, candidates, **attributes):
    return {"id": f"G1_1_1_{index}", "name": "Class", "family": "Teaching",
            "week": 1, "day": "Monday", "repeat_index": index, "effort": 1.0,
            "filtered_candidates_list": candidates, **attributes}


def solve(groups, team, **config):
    return SATSolver(groups, team, config={
        "ladder": ["Unassigned Group"], "time_limit_seconds": 2,
        **config,
    }).solve()


@pytest.mark.parametrize("first_role,second_role", [
    ("teacher", "teacher"), ("teacher", "assistant"),
    ("assistant", "teacher"), (None, "assistant"),
])
def test_compatible_teaching_pair_fills_both_slots(first_role, second_role):
    groups = [slot(1, ["Alice"]), slot(2, ["Bob"])]

    assignments, _ = solve(groups, [member("Alice", first_role), member("Bob", second_role)])

    assert [assignments[g["id"]]["assignee"] for g in groups] == ["Alice", "Bob"]


def test_two_assistants_cannot_be_assigned_without_a_teacher():
    groups = [slot(1, ["Alice"]), slot(2, ["Bob"])]

    assignments, _ = solve(groups, [member("Alice", "assistant"), member("Bob", "assistant")])

    assert all(result["assignee"] is None for result in assignments.values())


def test_solver_selects_teacher_even_when_two_assistants_are_preferred_pair():
    groups = [slot(1, ["Alice"]), slot(2, ["Bob", "Teacher"])]

    assignments, _ = solve(groups, [member("Alice", "assistant"), member("Bob", "assistant"),
                                   member("Teacher")],
                           ladder=["Unassigned Group", "Preferred Pair"],
                           preferred_pairs=[["Alice", "Bob"]])

    assert [assignments[g["id"]]["assignee"] for g in groups] == ["Alice", "Teacher"]


@pytest.mark.parametrize("other_attributes", [
    {"name": "Another Class"}, {"week": 2}, {"day": "Tuesday"},
    {"family": "Assisting"},
])
def test_teacher_in_another_context_cannot_supervise_assistant(other_attributes):
    groups = [slot(1, ["Alice"]), slot(2, ["Teacher"], **other_attributes)]

    assignments, _ = solve(groups, [member("Alice", "assistant"), member("Teacher")])

    assert assignments[groups[0]["id"]]["assignee"] is None
    assert assignments[groups[1]["id"]]["assignee"] == "Teacher"


def test_locked_teacher_does_not_enable_assistant_assignment():
    groups = [slot(1, ["Alice"]), slot(2, ["Teacher"])]

    assignments, _ = solve(groups, [member("Alice", "assistant"), member("Teacher", locked=True)])

    assert all(result["assignee"] is None for result in assignments.values())


def test_two_assistants_are_allowed_outside_teaching():
    groups = [slot(1, ["Alice"], family="Assisting"), slot(2, ["Bob"], family="Assisting")]

    assignments, _ = solve(groups, [member("Alice", "assistant"), member("Bob", "assistant")])

    assert [assignments[g["id"]]["assignee"] for g in groups] == ["Alice", "Bob"]


def test_manual_assignments_cannot_override_teaching_pair_rule():
    groups = [slot(1, ["Alice"], assignee="Alice"), slot(2, ["Bob"], assignee="Bob")]

    assignments, _ = solve(groups, [member("Alice", "assistant"), member("Bob", "assistant")])

    assert assignments == {}


def test_split_tasks_count_same_assistant_once():
    groups = [slot(1, ["Alice"], assignee="Alice"),
              slot(2, ["Alice"], assignee="Alice", repeat_index=1),
              slot(3, ["Teacher"], assignee="Teacher", repeat_index=2)]

    assignments, _ = solve(groups, [member("Alice", "assistant"), member("Teacher")])

    assert [assignments[g["id"]]["assignee"] for g in groups] == ["Alice", "Alice", "Teacher"]


def test_at_most_one_assistant_even_if_three_slots_are_configured():
    groups = [slot(1, ["Alice"]), slot(2, ["Bob"]), slot(3, ["Teacher"])]

    assignments, _ = solve(groups, [member("Alice", "assistant"), member("Bob", "assistant"),
                                   member("Teacher")])

    assigned = [result["assignee"] for result in assignments.values() if result["assignee"]]
    assert "Teacher" in assigned
    assert len(assigned) == 2


@pytest.mark.parametrize("manual_assistant", [False, True])
def test_aggregation_relaxes_assistant_only_priorities_to_allow_teacher(manual_assistant):
    team = [member("Alice", "assistant", "leader"),
            member("Bob", "assistant", "follower"),
            member("Teacher", "teacher", "follower")]
    tasks = [{"id": f"T1_1_1_{index}", "name": "Lesson", "week": 1, "day": "Monday",
              "repeat_index": index, "assignee": "Alice" if manual_assistant and index == 1 else None,
              "candidates": ["Alice", "Bob", "Teacher"], "effort": 1.0}
             for index in (1, 2)]
    families = [{"name": "Teaching", "groups": [{
        "name": "Class", "tasks": ["Lesson"],
        "leader-group-count": 1, "follower-group-count": 1,
        "PriorityAssignees": ["Alice", "Bob"],
    }]}]

    groups = process_groups(tasks, families, team)
    assignments, _ = solve(groups, team)

    assert {result["assignee"] for result in assignments.values()} == {"Alice", "Teacher"}
    follower = next(group for group in groups if group["role"] == "follower")
    assert "Teacher" in follower["filtered_priority_candidates_list"]
    if manual_assistant:
        assert next(group for group in groups if group["role"] == "leader")["assignee"] == "Alice"
