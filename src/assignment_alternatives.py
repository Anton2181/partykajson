"""Read-only alternatives based on declared calendar and task availability."""

from dataclasses import dataclass


DAY_SHORT = {
    "Monday": "Mon", "Tuesday": "Tue", "Wednesday": "Wed", "Thursday": "Thu",
    "Friday": "Fri", "Saturday": "Sat", "Sunday": "Sun",
}
DAY_ORDER = {day: index for index, day in enumerate(DAY_SHORT.values(), 1)}


@dataclass(frozen=True)
class Alternative:
    name: str
    assignments_on_day: tuple[str, ...]


@dataclass
class AlternativeResult:
    by_task_type: list[Alternative]
    assigned_on_day: list[Alternative]
    calendar_only: list[Alternative]
    message: str = ""


class AssignmentAlternatives:
    def __init__(self, tasks, groups, calendar, task_types, assignments):
        self.tasks = {task["id"]: task for task in tasks}
        self.calendar = calendar
        self.capabilities = {
            task["name"].strip(): set(task.get("candidates", [])) for task in task_types
        }
        self.assignments = assignments
        self.targets = {group["id"]: group for group in groups}
        covered = {ref[0] for group in groups for ref in group.get("tasks", [])}
        # Tasks can be inspected before aggregation or a solver run as well.
        for task in tasks:
            if task["id"] not in covered:
                self.targets[task["id"]] = {
                    **task, "tasks": [[task["id"], task["name"]]], "role": "any",
                }
        self.targets = dict(sorted(self.targets.items(), key=lambda item: (
            item[1].get("week") or 0,
            DAY_ORDER.get(DAY_SHORT.get(item[1].get("day"), item[1].get("day")), 8),
            item[1].get("name", "").casefold(), item[0],
        )))

    def assignee(self, target_id):
        # An explicit null in the solution means unassigned, even with a manual input.
        if target_id in self.assignments:
            return self.assignments[target_id].get("assignee")
        return self.targets[target_id].get("assignee")

    def tasks_for(self, target_id):
        return [self.tasks[ref[0]] for ref in self.targets[target_id].get("tasks", [])
                if ref[0] in self.tasks]

    def calendar_day(self, task):
        day = DAY_SHORT.get(task.get("day"), task.get("day"))
        return self.calendar.get(f"Week {task.get('week')}", {}).get(day, {})

    def date_label(self, target_id):
        target = self.targets[target_id]
        date = self.calendar_day(target).get("date")
        return str(date) if date else f"W{target.get('week', '?')} {target.get('day') or '(no day)'}"

    def duties_label(self, target_id):
        target = self.targets[target_id]
        slots = list(dict.fromkeys(task.get("time_slot") or "?" for task in self.tasks_for(target_id)))
        role = target.get("role", "any")
        return f"{target['name']} [{role}] ({', '.join(slots) or '?'})"

    def alternatives_for(self, target_id):
        result = AlternativeResult([], [], [])
        target = self.targets[target_id]
        tasks = self.tasks_for(target_id)
        if not tasks or len(tasks) != len(target.get("tasks", [])):
            result.message = "Task details are missing. Download and process the schedule to check availability."
            return result
        if any(not task.get("week") or not task.get("day") or not task.get("time_slot") for task in tasks):
            result.message = "A specific day and time are needed to check date + time availability for this task."
            return result

        available = None
        capable = None
        for task in tasks:
            day = self.calendar_day(task)
            if not day:
                result.message = "Calendar availability is missing for this date. Download the availability data."
                return result
            slots = day.get("time_slots", {})
            names = set(slots.get(str(task["time_slot"]).strip(), [])) | set(slots.get("All", []))
            available = names if available is None else available & names
            names = self.capabilities.get(task["name"].strip(), set())
            capable = names if capable is None else capable & names

        # All members of a bundle must be covered, including their separate time slots.
        target_days = {(task["week"], DAY_SHORT.get(task["day"], task["day"])) for task in tasks}
        duties = {}
        for other_id, other in self.targets.items():
            person = self.assignee(other_id)
            day_key = (other.get("week"), DAY_SHORT.get(other.get("day"), other.get("day")))
            if person and day_key in target_days:
                duties.setdefault(person, []).append(self.duties_label(other_id))

        for name in sorted(available - {self.assignee(target_id)}, key=str.casefold):
            entry = Alternative(name, tuple(duties.get(name, [])))
            if name in capable:
                result.by_task_type.append(entry)
            elif entry.assignments_on_day:
                result.assigned_on_day.append(entry)
            else:
                result.calendar_only.append(entry)
        if not available - {self.assignee(target_id)}:
            result.message = "No alternative assignees have declared availability for this date and time."
        return result
