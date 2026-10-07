"""
Step 06 - Generate Weekly Text Summaries

Produces human-readable weekly schedule summaries from solver assignments,
formatted for sharing via messaging apps (WhatsApp, etc.).

Usage:
    python src/step_06_generate_summary.py [source_prefix]
    
    If no prefix is given, reads from penalty_config.json scope.
"""

import json
import sys
import csv
import io
from pathlib import Path
from collections import defaultdict
import ssl
from urllib.request import urlopen, Request
from urllib.error import URLError

import pandas as pd

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
BASE_DIR = Path(".")
DATA_DIR = BASE_DIR / "data"
RESULTS_DIR = DATA_DIR / "results"
RAW_DIR = DATA_DIR / "raw"

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
SHEETS_URL = (
    "https://docs.google.com/spreadsheets/d/"
    "1s1hdDGjMQTjT1P5zO3xMX__hM1V-5Y9rEGt8uUg5_B0/"
    "export?format=csv&gid=597024070"
)

VENUE_WST = (
    "Warszawska Szkoła Tanga - Warsaw Tango Partyka\n"
    "al. Prymasa Tysiąclecia 78A, 01-424 Warszawa\n"
    "Google Maps: https://maps.app.goo.gl/BCni5oE33knanqHJA"
)

CONTACT_FOOTER = (
    "If you have any doubts or questions, we're always here for you:\n"
    "Daniele - +39 3391490152 (ENG)\n"
    "Hugs!\n"
    "Partyka Team"
)

DAY_ORDER = ["Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def abbreviate_name(full_name: str) -> str:
    """'Natalia Khotsianovska' -> 'Natalia K.'"""
    parts = full_name.strip().split()
    if len(parts) < 2:
        return full_name
    return f"{parts[0]} {parts[-1][0]}."


def pair_names(names: list[str]) -> str:
    """Join abbreviated names with ' & '."""
    return " & ".join(abbreviate_name(n) for n in names)


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------
def get_source_prefix() -> str:
    """Determine the month prefix from config or CLI."""
    if len(sys.argv) > 1:
        return sys.argv[1]
    config_path = DATA_DIR / "penalty_config.json"
    if config_path.exists():
        config = load_json(config_path)
        scope = config.get("scope", {})
        if "month" in scope and "year" in scope:
            return f"{scope['month'].lower()}_{scope['year']}"
    return "may_2026"


def load_assignments(prefix: str) -> dict:
    path = RESULTS_DIR / f"{prefix}_assignments.json"
    return load_json(path)


def load_raw_csv(prefix: str) -> pd.DataFrame:
    path = RAW_DIR / f"{prefix}.csv"
    return pd.read_csv(path, encoding="utf-8")


def load_team_members() -> list[dict]:
    return load_json(DATA_DIR / "team_members.json")


# ---------------------------------------------------------------------------
# Google Sheets topics
# ---------------------------------------------------------------------------
def fetch_sheet_topics() -> dict:
    """
    Returns a dict like:
    {
        "advanced_tue": {32: "Milonghero - Vals / ...", 33: "...", ...},
        "int_adv_wed": {32: "Tango / ...", ...},
        "int_technique_wed": {32: "topic...", ...},
        "beginner_tue": {32: "topic...", ...},
        "beginner_wed": {32: "topic...", ...},
    }
    """
    result = {
        "advanced_tue": {},
        "int_adv_wed": {},
        "int_technique_wed": {},
        "beginner_tue": {},
        "beginner_wed": {},
    }

    try:
        # macOS Python often lacks root SSL certs; try verified first, then unverified
        raw = None
        for ctx in [ssl.create_default_context(), ssl._create_unverified_context()]:
            try:
                req = Request(SHEETS_URL, headers={"User-Agent": "Mozilla/5.0"})
                with urlopen(req, timeout=15, context=ctx) as resp:
                    raw = resp.read().decode("utf-8-sig")
                break  # success
            except (URLError, ssl.SSLError):
                continue  # try unverified context
        if raw is None:
            print("[WARNING] Could not fetch Google Sheets topics (SSL failed)")
            return result
    except Exception as e:
        print(f"[WARNING] Could not fetch Google Sheets topics: {e}")
        return result

    reader = csv.reader(io.StringIO(raw))
    rows = list(reader)

    if len(rows) < 8:
        print("[WARNING] Sheet has unexpected format (too few rows)")
        return result

    # Row index 3 (0-based) = week numbers header: ",,,Week 1,Week 2,..."
    week_header = rows[3]
    # Build column_index -> week_number mapping
    col_to_week = {}
    for col_idx in range(3, len(week_header)):
        val = week_header[col_idx].strip()
        if val.startswith("Week "):
            try:
                wnum = int(val.replace("Week ", ""))
                col_to_week[col_idx] = wnum
            except ValueError:
                pass

    # Row mapping (0-indexed in the CSV):
    # Row 4 = Advanced (Tue) - Subject row
    # Row 5 = Intermediate Bridge Course (Wed) - Subject row
    # Row 6-ish = Intermediate Technique (Wed) - multiline, tricky
    # Last rows = Beginner (Tue), Beginner (Wed)

    # Let's find rows by looking for identifiers in column 1
    row_map = {}
    for row_idx, row in enumerate(rows):
        if len(row) > 1:
            label = row[1].strip() if row[1] else ""
            if "Advanced (Tue)" in label:
                row_map["advanced_tue"] = row_idx
            elif "Intermediate Bridge Course (Wed)" in label:
                row_map["int_adv_wed"] = row_idx
            elif "Intermediate Technique (Wed)" in label:
                row_map["int_technique_wed"] = row_idx
            elif "Beginner (Tue)" in label:
                row_map["beginner_tue"] = row_idx
            elif "Beginner (Wed)" in label:
                row_map["beginner_wed"] = row_idx

    # Extract topics for each class type
    for key, row_idx in row_map.items():
        row = rows[row_idx]
        for col_idx, week_num in col_to_week.items():
            if col_idx < len(row):
                topic = row[col_idx].strip() if row[col_idx] else ""
                if topic and topic.lower() != "subject":
                    result[key][week_num] = topic

    return result


# ---------------------------------------------------------------------------
# Assignment extraction
# ---------------------------------------------------------------------------
def get_week_roles(assignments: dict, week_num: int) -> dict:
    """
    Returns a dict mapping group_name -> list of assignee names
    for a specific week number.
    
    Key format in assignments: G{week}_{day}_{group}_{repeat}
    Day encoding: 0=null, 1=Mon, 2=Tue, 3=Wed, ..., 7=Sun
    """
    roles = defaultdict(list)
    prefix = f"G{week_num}_"

    for key, val in assignments.items():
        if not key.startswith(prefix):
            continue
        group_name = val.get("group_name", "")
        assignee = val.get("assignee", "")
        if group_name and assignee:
            roles[group_name].append(assignee)

    return dict(roles)


def get_raw_topics(raw_df: pd.DataFrame, week_num: int) -> dict:
    """
    Extract topics from the raw CSV TOPIC column for a specific week.
    Returns dict mapping a normalized class key -> topic string.
    """
    topics = {}
    week_rows = raw_df[raw_df["Week"] == float(week_num)]

    for _, row in week_rows.iterrows():
        topic = row.get("TOPIC")
        if pd.isna(topic) or not str(topic).strip():
            continue
        topic = str(topic).strip()
        task_name = str(row.get("TODO", "")).strip()

        # Map task names to our keys
        if "Beginner / Intermediate - Tuesday" in task_name:
            topics["beginner_tue"] = topic
        elif "Intermediate / Close Embrace - Thursday" in task_name or "Intermediate / Close Embrace - Wednesday" in task_name:
            topics["int_technique_thu"] = topic
        elif "Beginners - Thursday" in task_name or "Beginners - Wednesday" in task_name:
            topics["beginner_thu"] = topic

    return topics


# ---------------------------------------------------------------------------
# Summary builder
# ---------------------------------------------------------------------------
def has_sunday_activity(roles: dict) -> bool:
    """Check if there are any Sunday-specific group assignments."""
    sunday_groups = [
        "Sunday Milonga Installation",
        "Sunday Milonga Deinstallation",
        "Sunday Registrations 21:30",
        "Sunday Registrations 23:00",
        "Food Supply Sunday",
    ]
    return any(g in roles for g in sunday_groups)


def build_monday_section(roles: dict) -> str:
    """Build the Monday section of the summary."""
    lines = []
    
    # --- Free Beginners ---
    teachers_free = roles.get("Teaching Free Beginners", [])
    if teachers_free:
        lines.append(f"Free Beginners class with {pair_names(teachers_free)}")
        lines.append("20:00 - 21:00")
        lines.append(VENUE_WST)
        lines.append("")

    # --- Guided Practice ---
    teachers_guided = roles.get("Teaching Guided Practice", [])
    if not teachers_guided:
        teachers_guided = roles.get("Conducting the Guided Practice - Monday", [])
        
    if teachers_guided:
        if teachers_free:
            lines.append("After the lesson there will be a Guided Practice until 23:00!")
            lines.append("")
            
        lines.append(f"Guided Practice with {pair_names(teachers_guided)}")
        lines.append("21:00 - 23:00")
        lines.append(VENUE_WST)
        lines.append("")
        
    return "\n".join(lines).strip()


def build_tuesday_section(roles: dict, topics: dict, sheet_topics: dict, week: int) -> str:
    """Build the Tuesday section of the summary."""
    lines = []

    # --- Advanced class ---
    teachers = roles.get("Teaching Advanced Tuesday", [])
    if teachers:
        teacher_str = pair_names(teachers)
        topic_str = ""
        # Advanced Tuesday topic from Google Sheets
        adv_topic = sheet_topics.get("advanced_tue", {}).get(week, "")
        if adv_topic:
            topic_str = f" / Topic of the Lesson: {adv_topic}"
        lines.append(f"Advanced class with {teacher_str}{topic_str}")
        lines.append("19:00 - 20:00")
        lines.append(VENUE_WST)
        lines.append("")

    # --- Beginner class ---
    teachers = roles.get("Teaching Beginners Tuesday", [])
    if teachers:
        teacher_str = pair_names(teachers)
        topic_str = ""
        # Beginner Tue topic from raw CSV first, then sheets
        beg_topic = topics.get("beginner_tue", "")
        if not beg_topic:
            beg_topic = sheet_topics.get("beginner_tue", {}).get(week, "")
        if beg_topic:
            topic_str = f" / Topic of the Lesson: {beg_topic}"
        lines.append(f"Beginner class with {teacher_str}{topic_str}")

        # Assistants
        assistants = roles.get("Assisting Beginners Tuesday", [])
        if assistants:
            lines.append(f"Assistants: {pair_names(assistants)}")

        lines.append("20:15 - 21:15")
        lines.append(VENUE_WST)
        lines.append("")

    # Practice + DJ
    lines.append("After the lesson we will Practice until Midnight + AFTERPARTY!")
    lines.append("")

    djs = roles.get("DJ Tuesday", [])
    if djs:
        lines.append(f"DJ: {pair_names(djs)}")
    else:
        lines.append("DJ: [TBD]")

    return "\n".join(lines)


def build_thursday_section(
    roles: dict, topics: dict, sheet_topics: dict, week: int
) -> str:
    """Build the Thursday section of the summary."""
    lines = []

    # --- Intermediate / Advanced class ---
    teachers = roles.get("Teaching Intermediate Advanced Thursday", []) or roles.get("Teaching Intermediate Advanced Wednesday", [])
    if teachers:
        teacher_str = pair_names(teachers)
        topic_str = ""
        ia_topic = sheet_topics.get("int_adv_wed", {}).get(week, "")
        if ia_topic:
            topic_str = f" / Topic of the Lesson: {ia_topic}"
        lines.append(f"Intermediate / Advanced class with {teacher_str}{topic_str}")
        lines.append("19:00 - 20:00")
        lines.append(VENUE_WST)
        lines.append("")

    # --- Intermediate class (Close Embrace / Technique) ---
    teachers = roles.get("Teaching Intermediate Close Embrace Thursday", []) or roles.get("Teaching Intermediate Close Embrace Wednesday", [])
    if teachers:
        teacher_str = pair_names(teachers)
        topic_str = ""
        int_topic = topics.get("int_technique_thu", "") or topics.get("int_technique_wed", "")
        if not int_topic:
            int_topic = sheet_topics.get("int_technique_wed", {}).get(week, "")
        if int_topic:
            topic_str = f" / Topic of the Lesson: {int_topic}"
        lines.append(f"Intermediate class with {teacher_str}{topic_str}")
        lines.append("20:00 - 21:00")
        lines.append(VENUE_WST)
        lines.append("")

    # --- Beginner class ---
    teachers = roles.get("Teaching Beginners Thursday", []) or roles.get("Teaching Beginners Wednesday", [])
    if teachers:
        teacher_str = pair_names(teachers)
        topic_str = ""
        beg_topic = topics.get("beginner_thu", "") or topics.get("beginner_wed", "")
        if not beg_topic:
            beg_topic = sheet_topics.get("beginner_wed", {}).get(week, "")
        if beg_topic:
            topic_str = f" / Topic of the Lesson: {beg_topic}"
        lines.append(f"Beginner class with {teacher_str}{topic_str}")

        # Assistants
        assistants = roles.get("Assisting Beginners Thursday", []) or roles.get("Assisting Beginners Wednesday", [])
        if assistants:
            lines.append(f"Assistants: {pair_names(assistants)}")

        lines.append("21:15 - 22:15")
        lines.append(VENUE_WST)
        lines.append("")

    # Practice + DJ
    if teachers or roles.get("DJ Thursday"):
        lines.append("After the lesson will be the usual Practice until Midnight + AFTERPARTY!")
        lines.append("")

    djs = roles.get("DJ Thursday", []) or roles.get("DJ Wednesday", [])
    if djs:
        lines.append(f"DJ: {pair_names(djs)}")
    elif teachers:
        lines.append("DJ: [TBD]")

    res = "\n".join(lines).strip()
    return res if res else "NO PRACTICE"


def build_sunday_section(roles: dict) -> str:
    """Build Sunday Milonga section when active."""
    if not has_sunday_activity(roles):
        return "NO PRACTICE"

    lines = []
    lines.append("Partyka Milonga")
    lines.append("18:00 - 22:00")
    lines.append(VENUE_WST)
    lines.append("Price: 20 zl")

    # TDJ — look for DJ Sunday group (may appear as "DJ Sunday" or "DJ - Sunday")
    sunday_dj = roles.get("DJ Sunday", []) or roles.get("DJ - Sunday", [])
    if sunday_dj:
        lines.append(f"TDJ - {pair_names(sunday_dj)}")
    else:
        lines.append("TDJ - [TBD]")

    lines.append("Facebook event Link: [link here]")
    lines.append("")

    # MC
    mc = roles.get("Weekly Master of Ceremony", [])
    if mc:
        lines.append(f"Master of Ceremony: {pair_names(mc)}")
    else:
        lines.append("Master of Ceremony: [TBD]")

    return "\n".join(lines)


def build_week_summary(
    week_num: int,
    assignments: dict,
    raw_df: pd.DataFrame,
    sheet_topics: dict,
) -> str:
    """Build the full weekly text summary."""
    roles = get_week_roles(assignments, week_num)
    csv_topics = get_raw_topics(raw_df, week_num)

    sections = []
    sections.append("Hey,")
    sections.append("Check the schedule and dance with us on:")
    sections.append("")

    # --- MONDAY ---
    monday_sec = build_monday_section(roles)
    if monday_sec:
        sections.append("**MONDAY**")
        sections.append(monday_sec)
        sections.append("")

    # --- TUESDAY ---
    sections.append("**TUESDAY**")
    sections.append(build_tuesday_section(roles, csv_topics, sheet_topics, week_num))
    sections.append("")

    # --- WEDNESDAY ---
    sections.append("**WEDNESDAY**")
    sections.append("NO PRACTICE")
    sections.append("")

    # --- THURSDAY ---
    sections.append("**THURSDAY**")
    sections.append(build_thursday_section(roles, csv_topics, sheet_topics, week_num))
    sections.append("")

    # --- FRIDAY ---
    sections.append("**FRIDAY**")
    sections.append("NO PRACTICE")
    sections.append("")

    # --- SATURDAY ---
    sections.append("**SATURDAY**")
    sections.append("NO PRACTICE")
    sections.append("")

    # --- SUNDAY ---
    sections.append("**SUNDAY**")
    sections.append(build_sunday_section(roles))
    sections.append("")

    # --- Footer ---
    sections.append(CONTACT_FOOTER)

    return "\n".join(sections)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def generate_summaries(source_prefix: str = None):
    if not source_prefix:
        source_prefix = get_source_prefix()

    print(f"Generating summaries for: {source_prefix}")

    # Load data
    assignments = load_assignments(source_prefix)
    raw_df = load_raw_csv(source_prefix)
    team_members = load_team_members()

    # Determine weeks from assignments
    weeks = set()
    for key in assignments:
        # Format: G{week}_{day}_{group}_{repeat}
        parts = key.split("_")
        if len(parts) >= 4:
            try:
                w = int(parts[0][1:])  # Strip 'G' prefix
                weeks.add(w)
            except ValueError:
                pass

    weeks = sorted(weeks)
    print(f"Found weeks: {weeks}")

    # Fetch class topics from Google Sheets
    print("Fetching class topics from Google Sheets...")
    sheet_topics = fetch_sheet_topics()
    print(f"  Advanced Tue topics: {len(sheet_topics.get('advanced_tue', {}))} weeks")
    print(f"  Int/Adv Wed topics: {len(sheet_topics.get('int_adv_wed', {}))} weeks")

    # Generate per-week summaries
    all_summaries = []
    for week in weeks:
        print(f"\n{'='*60}")
        print(f"  WEEK {week}")
        print(f"{'='*60}")

        summary = build_week_summary(week, assignments, raw_df, sheet_topics)
        all_summaries.append(f"WEEK {week}\n" + "="*30 + "\n\n" + summary)
        print(summary)

    # Save to a single file
    output_path = RESULTS_DIR / f"{source_prefix}_summaries.txt"
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(("\n\n" + "-"*60 + "\n\n").join(all_summaries))
    print(f"\nSaved all summaries to: {output_path}\n")


if __name__ == "__main__":
    prefix = None
    if len(sys.argv) > 1:
        prefix = sys.argv[1]
    generate_summaries(prefix)
