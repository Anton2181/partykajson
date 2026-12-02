import pandas as pd
import json
from pathlib import Path
import sys

try:
    from src.schedule_identity import TaskIdGenerator, get_schedule_week
    from src.run_status import require_current_result, result_file
except ModuleNotFoundError:
    from schedule_identity import TaskIdGenerator, get_schedule_week
    from run_status import require_current_result, result_file


def load_json(path):
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)


def export_csv_for_month(source_prefix=None):
    # Use CWD-relative data path
    base_dir = Path(".")
    data_dir = base_dir / "data"
    results_dir = data_dir / "results"
    raw_dir = data_dir / "raw"
    processed_dir = data_dir / "processed" # Needed? groups_path uses it.

    # 1. Determine Prefix
    penalty_config_path = data_dir / "penalty_config.json"
    
    if not source_prefix:
        if penalty_config_path.exists():
            config = load_json(penalty_config_path)
            scope = config.get("scope", {})
            if "month" in scope and "year" in scope:
                source_prefix = f"{scope['month'].lower()}_{scope['year']}"
            else:
                source_prefix = scope.get("prefix", "january_2026")
        else:
             source_prefix = "january_2026"

    print(f"Exporting for prefix: {source_prefix}")

    # 2. Load Input Data
    # A. Raw CSV (Source of Truth for ordering/structure)
    raw_csv_path = raw_dir / f"{source_prefix}.csv"
    if not raw_csv_path.exists():
        raise FileNotFoundError(f"Raw CSV not found at {raw_csv_path}")

    jan_df = pd.read_csv(raw_csv_path, encoding='utf-8')
    
    # B. Groups Definition (Maps Task ID <-> Group)
    groups_path = processed_dir / f"{source_prefix}_groups.json"
    groups = load_json(groups_path)
    
    # C. Assignments (Maps Group <-> Assignee)
    assignments_path = result_file(results_dir, source_prefix, "assignments")
    if not assignments_path.exists():
        raise FileNotFoundError(f"Assignments file not found at {assignments_path}. Run solver first.")
        
    require_current_result(data_dir, results_dir, source_prefix)
    assignments = load_json(assignments_path)

    # 3. Build Assignment Map (Task ID -> Assignee)
    task_id_to_assignee = {}
    
    # Map Group ID -> Assignee
    # The assignments JSON is {GroupID: AssigneeName} or {GroupID: {assignee: ..., method: ...}}
    # Let's inspect the structure from previous steps. 
    # Based on previous output: "G15_7_1_1": {"group_name": "...", "assignee": "Name", ...}
    
    for group in groups:
        g_id = group['id']
        
        # Determine Assignee
        assigned_person = None
        
        # Check solver output first
        if g_id in assignments:
            val = assignments[g_id]
            if isinstance(val, dict):
                assigned_person = val.get('assignee')
            else:
                # Fallback if simple key-value (older versions?)
                assigned_person = val
        
        # Fallback to group definition (Manual assignments)
        if g_id not in assignments:
            assigned_person = group.get('assignee')
            
        if assigned_person:
            # Propagate to all tasks in this group
            for task_ref in group['tasks']:
                 # task_ref is [id, name]
                 t_id = task_ref[0]
                 task_id_to_assignee[t_id] = assigned_person

    print(f"Mapped {len(task_id_to_assignee)} tasks to assignees.")

    # 4. Recreate task IDs using the same rules as conversion.
    task_ids = TaskIdGenerator()
    
    # Prepare Output Columns
    # We want to fill 'Assignee' column. Ensure it exists.
    if 'Assignee' not in jan_df.columns:
        jan_df['Assignee'] = None
    else:
        # Empty CSV columns are inferred as floats; assignments contain names.
        jan_df['Assignee'] = jan_df['Assignee'].astype(object)
        
    # Iterate and Fill
    # Using index to update directly
    for idx, row in jan_df.iterrows():
        week = get_schedule_week(row)
        day = row.get('Day')
        name = row.get('TODO')
        
        # Skip empty names/breaklines
        if pd.isna(name): continue
        
        task_id, _ = task_ids.next_task(week, day, name)
        
        # --- Fill Logic ---
        if task_id in task_id_to_assignee:
            jan_df.at[idx, 'Assignee'] = task_id_to_assignee[task_id]

    # 5. Sanitize Output (Remove newlines that break simple parsers)
    # Replace \n and \r with spaces in all object (string) columns
    print("Sanitizing output (removing newlines)...")
    for col in jan_df.columns:
        if jan_df[col].dtype == 'object':
            # Use regex to replace newlines/carriage returns
            jan_df[col] = jan_df[col].replace(r'[\r\n]+', ' ', regex=True)

    # Normalize Week column name if needed
    if 'Week' not in jan_df.columns:
        if 'Fd' in jan_df.columns:
            jan_df = jan_df.rename(columns={'Fd': 'Week'})
        elif len(jan_df.columns) > 0 and str(jan_df.columns[0]).strip().lower() in ['fd', 'tydzien', 'tydzień']:
            jan_df = jan_df.rename(columns={jan_df.columns[0]: 'Week'})

    # Format Week column to remove decimals (18.0 -> 18)
    if 'Week' in jan_df.columns:
        def fmt_week(x):
            try:
                if pd.isna(x) or str(x).strip() == "":
                    return ""
                return str(int(float(x)))
            except:
                return str(x)
        jan_df['Week'] = jan_df['Week'].apply(fmt_week)

    # 6. Save Output
    output_path = results_dir / f"{source_prefix}_filled.csv"
    
    # Use standard CSV settings
    jan_df.to_csv(output_path, index=False, encoding='utf-8-sig')
    print(f"Exported filled CSV to {output_path}")

if __name__ == "__main__":
    p = None
    if len(sys.argv) > 1:
        p = sys.argv[1]
    export_csv_for_month(p)
