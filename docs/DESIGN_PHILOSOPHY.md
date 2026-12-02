# Design Philosophy

This document outlines the core principles behind the solver's design, focusing on flexibility, scalability, and "Soft" regulation.

## 1. The Penalty Ladder: Relative Priority
The core concept of our optimization strategy is the **Penalty Ladder** (defined in `penalty_config.json`).
- **Hierarchy**: Rules are ordered from **Most Important** (Top) to **Least Important** (Bottom).
- **Geometric Scaling**: We use a `penalty_ratio` (default 10) to give higher rules larger weights.
    - Rule 1 Cost: $10^9$
    - Rule 2 Cost: $10^8$
    - ...
    - Rule 10 Cost: $10^0$
- **Trade-offs are allowed**: The solver minimizes the total weighted cost. Enough lower-priority penalties can outweigh one higher-priority penalty. For example, a coverage cost of 10 can be traded against a fairness cost of 16. Reordering the ladder changes these weights; it does not impose a strict optimization order. Hard constraints remain mandatory.

## 2. Geometric Penalties ($3^N$)
Within a specific rule (e.g., "Don't work too many days in a row"), we often use a **Geometric Progression** (Base 3) for costs: $Cost = P \cdot 3^{N-2}$.
- **1 Excess**: Small cost. (Acceptable if necessary).
- **2 Excess**: 3x Cost. (Painful).
- **3 Excess**: 9x Cost. (Very bad).
- **Philosophy**: "Rare exceptions are okay, but don't abuse them." This allows the solver to find solutions in tight constraints by making *one* person suffer a bit, rather than failing completely.

## 3. "Pay for What You Use" (Modularity)
The codebase is designed to support a dynamic list of rules without performance penalties.
- **Configurable**: You can add or remove strings from the `ladder` list in `penalty_config.json`.
- **Zero Overhead**: In `solver.py`, every complex logic block is guarded by `if PENALTY_VALUE > 0:`.
    - If you remove "Role Diversity" from the config, `PENALTY_VALUE` becomes 0.
    - The solver **skips** the entire block of code that calculates diversity constraints.
    - This means you can have 50 available rules but only run 3, and it will be as fast as a solver designed for only those 3.

## 4. Soft vs Hard Constraints
We prefer **Soft Constraints** (Penalties) over **Hard Constraints** (Forbidden states).
- **Hard**: "Person CANNOT work 3 days." -> Result: Solver returns `INFEASIBLE` (Crash/No Schedule).
- **Soft**: "Person PAYS 1,000,000 to work 3 days." -> Result: Solver avoids it if possible, but if it's the *only* way to cover the shift, it does it and reports the cost.
- **Benefit**: Soft constraints allow an imperfect feasible schedule, with compromises shown in the Penalties report. Contradictory hard constraints can still make a search infeasible. The app reports that status and keeps older results available for review.
