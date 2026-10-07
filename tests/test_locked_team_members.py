import pytest
from src.step_03_aggregate_groups import finalize_candidate_lists
from src.solver.solver import SATSolver

def test_finalize_candidate_lists_locked_filtering():
    member_map = {
        "Alice": {"name": "Alice", "role": "leader", "both": False, "locked": False},
        "Bob": {"name": "Bob", "role": "follower", "both": False, "locked": True},
        "Charlie": {"name": "Charlie", "role": "follower", "both": False, "locked": False},
    }

    # Group with no manual assignee
    group_auto = {
        "role": "any",
        "candidates_list": ["Alice", "Bob", "Charlie"],
        "assignee": None
    }

    finalize_candidate_lists(group_auto, member_map)

    # Bob is locked, so Bob should NOT be in filtered_candidates_list for automatic assignment
    assert "Alice" in group_auto["filtered_candidates_list"]
    assert "Charlie" in group_auto["filtered_candidates_list"]
    assert "Bob" not in group_auto["filtered_candidates_list"]


def test_finalize_candidate_lists_locked_manual_assignee():
    member_map = {
        "Alice": {"name": "Alice", "role": "leader", "both": False, "locked": False},
        "Bob": {"name": "Bob", "role": "follower", "both": False, "locked": True},
    }

    # Group with Bob explicitly manually assigned
    group_manual = {
        "role": "follower",
        "candidates_list": ["Alice", "Bob"],
        "assignee": "Bob"
    }

    finalize_candidate_lists(group_manual, member_map)

    # Bob is locked, but since Bob is the manual assignee, Bob should remain in filtered_candidates_list
    assert "Bob" in group_manual["filtered_candidates_list"]


def test_sat_solver_get_group_candidates_locked():
    team_members = [
        {"name": "Alice", "role": "leader", "both": False, "locked": False},
        {"name": "Bob", "role": "follower", "both": False, "locked": True},
        {"name": "Charlie", "role": "follower", "both": False, "locked": False},
    ]

    groups = [
        {
            "id": "G1",
            "name": "Auto Task",
            "role": "any",
            "assignee": None,
            "candidates_list": ["Alice", "Bob", "Charlie"],
            "filtered_candidates_list": ["Alice", "Bob", "Charlie"],
        },
        {
            "id": "G2",
            "name": "Manual Task for Bob",
            "role": "follower",
            "assignee": "Bob",
            "candidates_list": ["Bob"],
            "filtered_candidates_list": ["Bob"],
        }
    ]

    solver = SATSolver(groups, team_members)

    cands_auto = solver.get_group_candidates(groups[0])
    assert "Bob" not in cands_auto
    assert "Alice" in cands_auto
    assert "Charlie" in cands_auto

    cands_manual = solver.get_group_candidates(groups[1])
    assert cands_manual == ["Bob"]


def test_sat_solver_solve_with_locked_member():
    team_members = [
        {"name": "Alice", "role": "leader", "both": False, "locked": False},
        {"name": "Bob", "role": "follower", "both": False, "locked": True},
        {"name": "Charlie", "role": "follower", "both": False, "locked": False},
    ]

    groups = [
        {
            "id": "G10_1_0_1",
            "name": "Auto Task 1",
            "week": 1,
            "day": "Monday",
            "role": "any",
            "assignee": None,
            "candidates_list": ["Alice", "Bob", "Charlie"],
            "filtered_candidates_list": ["Alice", "Bob", "Charlie"],
            "task_count": 1,
            "effort": 1.0
        },
        {
            "id": "G10_1_0_2",
            "name": "Manual Task for Bob",
            "week": 1,
            "day": "Monday",
            "role": "follower",
            "assignee": "Bob",
            "candidates_list": ["Bob"],
            "filtered_candidates_list": ["Bob"],
            "task_count": 1,
            "effort": 1.0
        }
    ]

    solver = SATSolver(groups, team_members)
    results, incurred_penalties = solver.solve()

    # Manual task should stay assigned to Bob
    assert results["G10_1_0_2"]["assignee"] == "Bob"
    assert results["G10_1_0_2"]["method"] == "manual"

    # Auto task should NOT be assigned to Bob
    assert results["G10_1_0_1"]["assignee"] != "Bob"
