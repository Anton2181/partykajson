import asyncio
import sys
from unittest.mock import AsyncMock

from src import api


def test_live_solver_drains_diagnostic_output(tmp_path, monkeypatch):
    # More than a pipe buffer of diagnostics must not block live progress.
    code = ("import sys; "
            "[print('diagnostic ' * 20, file=sys.stderr) for _ in range(1000)]; "
            "print('Solution 1, time = 1.0 s, objective = 2.0, penalties = 3')")
    monkeypatch.setattr(api, "script_command", lambda _: [sys.executable, "-u", "-c", code])
    monkeypatch.setattr(api, "BASE_DIR", tmp_path)
    socket = AsyncMock()
    asyncio.run(asyncio.wait_for(api.websocket_solve(socket), timeout=10))
    messages = [call.args[0] for call in socket.send_json.call_args_list]
    assert any(message.get("parsed") == {"time": 1.0, "objective": 2.0, "penalties": 3}
               for message in messages)
    assert messages[-1] == {"status": "complete", "return_code": 0}
    socket.close.assert_awaited_once()


def test_failed_live_solver_is_reported_as_failed(tmp_path, monkeypatch):
    monkeypatch.setattr(api, 'script_command', lambda _: [sys.executable, '-c', 'raise SystemExit(1)'])
    monkeypatch.setattr(api, 'BASE_DIR', tmp_path)
    socket = AsyncMock()
    asyncio.run(api.websocket_solve(socket))
    assert socket.send_json.call_args.args[0] == {'status': 'failed', 'return_code': 1}
