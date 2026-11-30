"""Task identity shared by schedule conversion and CSV export."""

from collections import defaultdict

import pandas as pd


DAY_NUM_MAP = {
    "Monday": 1, "Tuesday": 2, "Wednesday": 3, "Thursday": 4,
    "Friday": 5, "Saturday": 6, "Sunday": 7,
}


def get_schedule_week(row):
    for column in ("Week", "week", "Fd"):
        value = row.get(column)
        if pd.notna(value) and str(value).strip():
            return int(value)
    return None


class TaskIdGenerator:
    def __init__(self):
        self.daily_tasks = defaultdict(dict)
        self.occurrences = defaultdict(int)

    def next_task(self, week, day, name):
        week_num = int(week) if pd.notna(week) and week != "" else 0
        day_num = DAY_NUM_MAP.get(day, 0) if pd.notna(day) else 0
        task_name = str(name).strip()
        context = (week_num, day_num)
        registry = self.daily_tasks[context]
        if task_name not in registry:
            registry[task_name] = len(registry) + 1

        # Count within the fields encoded in the ID, regardless of time slot.
        key = (*context, task_name)
        self.occurrences[key] += 1
        repeat = self.occurrences[key]
        return f"T{week_num}_{day_num}_{registry[task_name]}_{repeat}", repeat
