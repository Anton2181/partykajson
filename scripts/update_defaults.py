"""Refresh editor reset defaults from the checked-in JSON configuration."""

import json
from pathlib import Path
import pprint

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
SRC_DIR = BASE_DIR / "src"


def load_json(filename):
    with (DATA_DIR / filename).open(encoding="utf-8") as source:
        return json.load(source)


def write_defaults(filename, values):
    content = '\n\n'.join(
        f"{name} = {pprint.pformat(value, indent=4, width=100)}"
        for name, value in values.items()
    ) + '\n'
    (SRC_DIR / filename).write_text(content, encoding="utf-8")
    print(f"Updated {filename}")


def main():
    write_defaults("default_team.py", {"DEFAULT_TEAM": load_json("team_members.json")})
    write_defaults("default_families.py", {"DEFAULT_FAMILIES": load_json("task_families.json")})
    config = load_json("penalty_config.json")
    write_defaults("default_config.py", {
        "DEFAULT_LADDER": config.get("ladder", []),
        "DEFAULT_PREFERRED_PAIRS": config.get("preferred_pairs", []),
    })


if __name__ == "__main__":
    main()
