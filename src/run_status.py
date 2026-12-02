"""Track which search produced saved results and whether they can be exported."""

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import shutil
from pathlib import Path
from uuid import uuid4


@dataclass(frozen=True)
class ResultState:
    can_export: bool
    message: str


def atomic_write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f'.{path.name}.{uuid4().hex}.tmp')
    try:
        temporary.write_text(json.dumps(value, indent=4, ensure_ascii=False), encoding='utf-8')
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _now():
    return datetime.now(timezone.utc).isoformat()


def file_digest(path, *, config=False):
    if not path.exists():
        return None
    content = path.read_bytes()
    if config:
        value = json.loads(content)
        # Selecting a different month only changes the view; the run has its own prefix.
        value.pop('scope', None)
        content = json.dumps(value, sort_keys=True, ensure_ascii=False).encode('utf-8')
    return hashlib.sha256(content).hexdigest()


def input_fingerprints(data_dir, prefix):
    data_dir = Path(data_dir)
    names = [
        f'raw/{prefix}.csv', 'raw/task_availability.csv', 'raw/calendar_availability.csv',
        f'processed/{prefix}_tasks.json',
        f'processed/{prefix}_groups.json', f'processed/{prefix}_pipeline.json', 'processed/tasks.json', 'processed/calendar.json',
        'team_members.json', 'task_families.json', 'penalty_config.json',
    ]
    return {name: file_digest(data_dir / name, config=name == 'penalty_config.json') for name in names}


def _outputs(results_dir, prefix):
    return {suffix: file_digest(Path(results_dir) / f'{prefix}_{suffix}.json')
            for suffix in ('assignments', 'assignments_by_person', 'penalties')}


def _path(results_dir, prefix):
    return Path(results_dir) / f'{prefix}_run.json'


def _read(results_dir, prefix):
    path = _path(results_dir, prefix)
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}


def begin_run(data_dir, results_dir, prefix):
    try:
        manifest = _read(results_dir, prefix)
    except (OSError, ValueError):
        manifest = {}
    if not isinstance(manifest, dict):
        manifest = {}
    manifest["schema_version"] = 1
    run_id = uuid4().hex
    manifest['latest_run'] = {
        'run_id': run_id, 'status': 'running', 'started_at': _now(),
        'inputs': input_fingerprints(data_dir, prefix),
    }
    atomic_write_json(_path(results_dir, prefix), manifest)
    return run_id


def _result_directory(results_dir, result):
    root = Path(results_dir).resolve()
    directory = (root / result['directory']).resolve() if result.get('directory') else root
    if not directory.is_relative_to(root):
        raise ValueError('Saved result location is outside the results directory.')
    return directory


def result_directory(results_dir, prefix):
    return _result_directory(results_dir, _read(results_dir, prefix).get('result', {}))


def result_file(results_dir, prefix, suffix, extension='json'):
    return result_directory(results_dir, prefix) / f'{prefix}_{suffix}.{extension}'


def new_snapshot(results_dir, prefix, run_id):
    directory = Path(results_dir) / '.solutions' / prefix / run_id / uuid4().hex
    directory.mkdir(parents=True, exist_ok=False)
    return directory


def atomic_copy(source, destination):
    destination = Path(destination)
    temporary = destination.with_name(f'.{destination.name}.{uuid4().hex}.tmp')
    try:
        shutil.copyfile(source, temporary)
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


def record_result(results_dir, prefix, run_id, *, directory=None):
    manifest = _read(results_dir, prefix)
    run = manifest['latest_run']
    if run['run_id'] != run_id:
        raise RuntimeError('Another search has replaced this run.')
    storage = Path(directory) if directory is not None else Path(results_dir)
    result = {
        'run_id': run_id, 'saved_at': _now(), 'inputs': run['inputs'],
        'outputs': _outputs(storage, prefix),
    }
    if directory is not None:
        if not all(result['outputs'].values()):
            raise RuntimeError('The new solution snapshot is incomplete.')
        result['directory'] = str(storage.resolve().relative_to(Path(results_dir).resolve()))
        chart = file_digest(storage / f'{prefix}_effort_chart.svg')
        if chart:
            result['chart'] = {'digest': chart, 'assignments': result['outputs']['assignments']}
    manifest['result'] = result
    atomic_write_json(_path(results_dir, prefix), manifest)


def finish_run(results_dir, prefix, run_id, status, message=''):
    manifest = _read(results_dir, prefix)
    if manifest['latest_run']['run_id'] != run_id:
        raise RuntimeError('Another search has replaced this run.')
    manifest['latest_run'].update(status=status, finished_at=_now(), message=message)
    atomic_write_json(_path(results_dir, prefix), manifest)


def interrupt_run(results_dir, prefix):
    """Called by the desktop controller after a stopped child has exited."""
    try:
        run = _read(results_dir, prefix).get('latest_run', {})
        if run.get('status') == 'running':
            finish_run(results_dir, prefix, run['run_id'], 'interrupted', 'Search stopped.')
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass  # Missing metadata remains unverified and cannot be exported.


def result_state(data_dir, results_dir, prefix):
    try:
        manifest = _read(results_dir, prefix)
        run = manifest.get('latest_run', {})
        result = manifest.get('result', {})
        status = run.get('status')
        storage = _result_directory(results_dir, result)
        exists = (storage / f'{prefix}_assignments.json').exists()
        if status == 'running':
            return ResultState(False, 'Search is running or did not finish. Saved results are not ready for export.')
        if status in {'failed', 'infeasible', 'unknown', 'model_invalid'}:
            detail = (run.get('message') or status.replace('_', ' ')).rstrip('.')
            suffix = (' Showing older saved results.' if result.get('run_id') != run.get('run_id')
                      else ' Saved results remain available for review.') if exists else ''
            return ResultState(False, f'Last search did not produce a usable result: {detail}.{suffix}')
        if not exists:
            return ResultState(False, 'No saved solution for this month. Run Search first.')
        if manifest.get('schema_version') != 1 or not result or not run:
            return ResultState(False, 'Saved results are unverified. Run Search again before exporting.')
        if result.get('run_id') != run.get('run_id'):
            return ResultState(False, 'The last search has no saved solution. Showing older results; run Search again before exporting.')
        if status not in {'optimal', 'feasible', 'interrupted'}:
            return ResultState(False, 'Saved results are unverified. Run Search again before exporting.')
        if result.get('inputs') != input_fingerprints(data_dir, prefix):
            return ResultState(False, 'Input data or settings changed. Saved results are out of date; run Search again before exporting.')
        if result.get('outputs') != _outputs(storage, prefix):
            return ResultState(False, 'Saved result files are incomplete or changed. Run Search again before exporting.')
        if status == 'interrupted':
            return ResultState(True, 'Search stopped. The best saved solution is available for export.')
        return ResultState(True, f'Current solution ({status}). Ready for export.')
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ResultState(False, 'Result status could not be verified. Run Search again before exporting.')


def require_current_result(data_dir, results_dir, prefix):
    state = result_state(data_dir, results_dir, prefix)
    if not state.can_export:
        raise RuntimeError(state.message)


def record_failed_search(data_dir, results_dir, prefix, message):
    """Record failures that occur before the child can initialize its own run."""
    try:
        run = _read(results_dir, prefix).get('latest_run', {})
        if run.get('status') in {'failed', 'infeasible', 'unknown', 'model_invalid'}:
            return
        run_id = (run['run_id'] if run.get('status') == 'running'
                  else begin_run(data_dir, results_dir, prefix))
        finish_run(results_dir, prefix, run_id, 'failed', message)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass  # Verification still blocks unreadable or incomplete results.


def record_chart(results_dir, prefix, run_id):
    manifest = _read(results_dir, prefix)
    result = manifest['result']
    storage = _result_directory(results_dir, result)
    assignments = file_digest(storage / f'{prefix}_assignments.json')
    if result['run_id'] != run_id or assignments != result['outputs']['assignments']:
        raise RuntimeError('Saved assignments changed while rendering the effort chart.')
    result['chart'] = {
        'assignments': assignments,
        'digest': file_digest(storage / f'{prefix}_effort_chart.svg'),
    }
    atomic_write_json(_path(results_dir, prefix), manifest)


def chart_is_current(results_dir, prefix):
    """Hide a previous chart when a newer solution was saved before it rendered."""
    try:
        manifest = _read(results_dir, prefix)
        if not manifest:
            return True  # Legacy charts can be reviewed under the unverified status.
        storage = _result_directory(results_dir, manifest.get('result', {}))
        chart = manifest.get('result', {}).get('chart', {})
        return bool(chart.get('digest') and
                    chart['digest'] == file_digest(storage / f'{prefix}_effort_chart.svg') and
                    chart['assignments'] == file_digest(storage / f'{prefix}_assignments.json'))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False
