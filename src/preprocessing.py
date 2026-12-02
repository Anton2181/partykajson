"""Verify that converted tasks and aggregated groups match their source data."""

import hashlib
import json
from pathlib import Path

try:
    from src.run_status import atomic_write_json, file_digest
except ModuleNotFoundError:
    from run_status import atomic_write_json, file_digest


def conversion_inputs(data_dir, prefix):
    data_dir = Path(data_dir)
    return {name: file_digest(data_dir / name) for name in (
        f'raw/{prefix}.csv', 'raw/task_availability.csv', 'raw/calendar_availability.csv',
    )}


def aggregation_inputs(data_dir, prefix):
    data_dir = Path(data_dir)
    values = {name: file_digest(data_dir / name) for name in (
        f'processed/{prefix}_tasks.json', 'team_members.json', 'task_families.json',
    )}
    config = data_dir / 'penalty_config.json'
    pairs = json.loads(config.read_text(encoding='utf-8')).get('prohibited_pairs', []) if config.exists() else []
    values['prohibited_pairs'] = hashlib.sha256(json.dumps(pairs, sort_keys=True).encode()).hexdigest()
    return values


def _outputs(data_dir, prefix, stage):
    names = (f'processed/{prefix}_tasks.json', 'processed/tasks.json', 'processed/calendar.json')
    if stage == 'aggregation':
        names = (f'processed/{prefix}_groups.json',)
    return {name: file_digest(Path(data_dir) / name) for name in names}


def _path(data_dir, prefix):
    return Path(data_dir) / 'processed' / f'{prefix}_pipeline.json'


def _read(data_dir, prefix):
    try:
        value = json.loads(_path(data_dir, prefix).read_text(encoding='utf-8'))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _inputs(data_dir, prefix, stage):
    return conversion_inputs(data_dir, prefix) if stage == 'conversion' else aggregation_inputs(data_dir, prefix)


def record_stage(data_dir, prefix, stage, inputs):
    if inputs != _inputs(data_dir, prefix, stage):
        raise RuntimeError('Source data changed during preprocessing. Run Search again.')
    outputs = _outputs(data_dir, prefix, stage)
    if not all(outputs.values()):
        raise RuntimeError('Preprocessing did not produce all required files.')
    metadata = _read(data_dir, prefix)
    metadata[stage] = {'inputs': inputs, 'outputs': outputs}
    atomic_write_json(_path(data_dir, prefix), metadata)


def stage_is_current(data_dir, prefix, stage):
    try:
        saved = _read(data_dir, prefix).get(stage, {})
        inputs = _inputs(data_dir, prefix, stage)
        outputs = _outputs(data_dir, prefix, stage)
        return bool(all(inputs.values()) and all(outputs.values())
                    and saved.get('inputs') == inputs and saved.get('outputs') == outputs)
    except (OSError, ValueError, TypeError, AttributeError):
        return False


def ensure_conversion_current(data_dir, prefix):
    if not stage_is_current(data_dir, prefix, 'conversion'):
        if not all(conversion_inputs(data_dir, prefix).values()):
            raise RuntimeError('Source files are missing. Run Download Data before searching.')
        try:
            from src.step_02_convert_data import convert_data
        except ModuleNotFoundError:
            from step_02_convert_data import convert_data
        print('Rebuilding converted data from the current source files...')
        convert_data(prefix, data_dir=data_dir)


def require_preprocessing_current(data_dir, prefix):
    if not stage_is_current(data_dir, prefix, 'conversion') or not stage_is_current(data_dir, prefix, 'aggregation'):
        raise RuntimeError('Processed data is missing or out of date. Run Search in the app, or rerun conversion and aggregation before solving.')
