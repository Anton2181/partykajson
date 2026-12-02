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
from datetime import timedelta
import ssl
from urllib.request import urlopen, Request
from urllib.error import URLError

import pandas as pd

try:
    from src.run_status import require_current_result, result_file
except ModuleNotFoundError:
    from run_status import require_current_result, result_file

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
    "Leszno 32, 00-199 Warszawa\n"
    "Google Maps: https://maps.app.goo.gl/BCni5oE33knanqHJA"
)

CONTACT_FOOTER = (
    "If you have any doubts or questions, we're always here for you:\n"
    "Yulia - +48 503 585 981 (ENG/UKR)\n"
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
    path = result_file(RESULTS_DIR, prefix, "assignments")
    return load_json(path)


def load_raw_csv(prefix: str) -> pd.DataFrame:
    path = RAW_DIR / f"{prefix}.csv"
    df = pd.read_csv(path, encoding="utf-8")
    if "Week" not in df.columns:
        if "Fd" in df.columns:
            df = df.rename(columns={"Fd": "Week"})
        elif "week" in df.columns:
            df = df.rename(columns={"week": "Week"})
        elif len(df.columns) > 0 and str(df.columns[0]).strip().lower() in ["fd", "tydzien", "tydzień", "week"]:
            df = df.rename(columns={df.columns[0]: "Week"})
    return df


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
    if "Week" not in raw_df.columns:
        return topics
    week_rows = raw_df[pd.to_numeric(raw_df["Week"], errors="coerce") == float(week_num)]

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
            topics["int_technique_wed"] = topic
        elif "Beginners - Thursday" in task_name or "Beginners - Wednesday" in task_name:
            topics["beginner_thu"] = topic
            topics["beginner_wed"] = topic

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
        "DJ Sunday",
        "DJ - Sunday",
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


def build_class_day_section(
    day: str, roles: dict, topics: dict, sheet_topics: dict, week: int
) -> str:
    """
    Build the class schedule section for a given day (e.g. Tuesday, Wednesday, Thursday).
    Agnostic to which day of the week classes are held on.
    Only includes practice and DJ info if there are classes that day.
    """
    day_key = day.lower()[:3]
    lines = []

    # Identify any teaching roles for this day
    teachers_adv = roles.get(f"Teaching Advanced {day}", [])
    teachers_ia = (
        roles.get(f"Teaching Intermediate Advanced {day}", [])
        or roles.get(f"Teaching Intermediate / Advanced {day}", [])
    )
    teachers_int = (
        roles.get(f"Teaching Intermediate Close Embrace {day}", [])
        or roles.get(f"Teaching Intermediate Technique {day}", [])
    )
    teachers_beg = roles.get(f"Teaching Beginners {day}", [])

    has_classes = bool(teachers_adv or teachers_ia or teachers_int or teachers_beg)
    if not has_classes:
        return ""

    # --- 1. Advanced class (typically 19:00 - 20:00) ---
    if teachers_adv:
        teacher_str = pair_names(teachers_adv)
        topic_str = ""
        adv_topic = (
            sheet_topics.get(f"advanced_{day_key}", {}).get(week, "")
            or sheet_topics.get("advanced_tue", {}).get(week, "")
        )
        if adv_topic:
            topic_str = f" / Topic of the Lesson: {adv_topic}"
        lines.append(f"Advanced class with {teacher_str}{topic_str}")
        lines.append("19:00 - 20:00")
        lines.append(VENUE_WST)
        lines.append("")

    # --- 2. Intermediate / Advanced class (typically 19:00 - 20:00) ---
    if teachers_ia:
        teacher_str = pair_names(teachers_ia)
        topic_str = ""
        ia_topic = (
            sheet_topics.get(f"int_adv_{day_key}", {}).get(week, "")
            or sheet_topics.get("int_adv_wed", {}).get(week, "")
            or sheet_topics.get("int_adv_thu", {}).get(week, "")
        )
        if ia_topic:
            topic_str = f" / Topic of the Lesson: {ia_topic}"
        lines.append(f"Intermediate / Advanced class with {teacher_str}{topic_str}")
        lines.append("19:00 - 20:00")
        lines.append(VENUE_WST)
        lines.append("")

    # --- 3. Intermediate class (Close Embrace / Technique) (typically 20:00 - 21:00) ---
    if teachers_int:
        teacher_str = pair_names(teachers_int)
        topic_str = ""
        int_topic = (
            topics.get(f"int_technique_{day_key}", "")
            or topics.get("int_technique_thu", "")
            or topics.get("int_technique_wed", "")
            or sheet_topics.get(f"int_technique_{day_key}", {}).get(week, "")
            or sheet_topics.get("int_technique_wed", {}).get(week, "")
        )
        if int_topic:
            topic_str = f" / Topic of the Lesson: {int_topic}"
        lines.append(f"Intermediate class with {teacher_str}{topic_str}")
        lines.append("20:00 - 21:00")
        lines.append(VENUE_WST)
        lines.append("")

    # --- 4. Beginner class ---
    if teachers_beg:
        teacher_str = pair_names(teachers_beg)
        topic_str = ""
        beg_topic = (
            topics.get(f"beginner_{day_key}", "")
            or (topics.get("beginner_tue", "") if day == "Tuesday" else (topics.get("beginner_thu", "") or topics.get("beginner_wed", "")))
            or sheet_topics.get(f"beginner_{day_key}", {}).get(week, "")
            or (sheet_topics.get("beginner_tue", {}).get(week, "") if day == "Tuesday" else (sheet_topics.get("beginner_wed", {}).get(week, "") or sheet_topics.get("beginner_thu", {}).get(week, "")))
        )
        if beg_topic:
            topic_str = f" / Topic of the Lesson: {beg_topic}"
        lines.append(f"Beginner class with {teacher_str}{topic_str}")

        # Assistants
        assistants = (
            roles.get(f"Assisting Beginners {day}", [])
            or roles.get(f"Assisting Beginners - {day}", [])
        )
        if assistants:
            lines.append(f"Assistants: {pair_names(assistants)}")

        # Timing: if intermediate class runs until 21:00, beginners is 21:15 - 22:15, else 20:15 - 21:15
        if teachers_int:
            lines.append("21:15 - 22:15")
        else:
            lines.append("20:15 - 21:15")
        lines.append(VENUE_WST)
        lines.append("")

    # --- 5. Practice + DJ (only included if there ARE classes that day) ---
    if teachers_adv:
        lines.append("After the lesson we will Practice until Midnight + AFTERPARTY!")
    else:
        lines.append("After the lesson will be the usual Practice until Midnight + AFTERPARTY!")
    lines.append("")

    djs = roles.get(f"DJ {day}", []) or roles.get(f"DJ - {day}", [])
    if djs:
        lines.append(f"DJ: {pair_names(djs)}")
    else:
        lines.append("DJ: [TBD]")

    return "\n".join(lines).strip()


def build_tuesday_section(roles: dict, topics: dict, sheet_topics: dict, week: int) -> str:
    return build_class_day_section("Tuesday", roles, topics, sheet_topics, week)


def build_wednesday_section(roles: dict, topics: dict, sheet_topics: dict, week: int) -> str:
    return build_class_day_section("Wednesday", roles, topics, sheet_topics, week)


def build_thursday_section(roles: dict, topics: dict, sheet_topics: dict, week: int) -> str:
    return build_class_day_section("Thursday", roles, topics, sheet_topics, week)


def build_sunday_section(roles: dict) -> str:
    """Build Sunday Milonga section when active."""
    if not has_sunday_activity(roles):
        return ""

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

    return "\n".join(lines).strip()


def get_week_date_range(raw_df: pd.DataFrame, week_num: int) -> str:
    """
    Computes a date range string for the week, e.g.:
    '12 October - 18 October 2026' or '26 October - 1 November 2026'.
    """
    if raw_df is None or raw_df.empty or "Date" not in raw_df.columns or "Week" not in raw_df.columns:
        return ""
    week_mask = pd.to_numeric(raw_df["Week"], errors="coerce") == float(week_num)
    dates = pd.to_datetime(raw_df.loc[week_mask, "Date"], errors="coerce").dropna()
    if dates.empty:
        return ""
    sample_date = dates.iloc[0].date()
    monday = sample_date - timedelta(days=sample_date.weekday())
    sunday = monday + timedelta(days=6)
    m_month = monday.strftime("%B")
    s_month = sunday.strftime("%B")
    if monday.year != sunday.year:
        return f"{monday.day} {m_month} {monday.year} - {sunday.day} {s_month} {sunday.year}"
    elif monday.month != sunday.month:
        return f"{monday.day} {m_month} - {sunday.day} {s_month} {sunday.year}"
    else:
        return f"{monday.day} {m_month} - {sunday.day} {s_month} {sunday.year}"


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
    date_range = get_week_date_range(raw_df, week_num)
    if date_range:
        sections.append(f"Schedule of Lessons {date_range} (Topics and Locations)")
        sections.append("")

    sections.append("Hey,")
    sections.append("Check the schedule and dance with us on:")
    sections.append("")

    # --- MONDAY ---
    monday_sec = build_monday_section(roles)
    if monday_sec:
        sections.append("**MONDAY**")
        sections.append(monday_sec)
        sections.append("")

    # --- Weekday Classes (Day-agnostic: Tuesday, Wednesday, Thursday, Friday, Saturday) ---
    for day in ["Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]:
        day_sec = build_class_day_section(day, roles, csv_topics, sheet_topics, week_num)
        if day_sec:
            sections.append(f"**{day.upper()}**")
            sections.append(day_sec)
            sections.append("")

    # --- SUNDAY ---
    sunday_sec = build_sunday_section(roles)
    if sunday_sec:
        sections.append("**SUNDAY**")
        sections.append(sunday_sec)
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

    require_current_result(DATA_DIR, RESULTS_DIR, source_prefix)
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
