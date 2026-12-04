"""Console commands stop/restart supervision; EOF never stops servers."""
import importlib.util
from pathlib import Path
import queue
import sys
from types import SimpleNamespace

import pytest


@pytest.fixture
def launcher(monkeypatch):
    setup = Path(__file__).resolve().parents[2] / "setup"
    monkeypatch.syspath_prepend(str(setup))
    spec = importlib.util.spec_from_file_location("console_launcher", setup / "start.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("command", ["c", "r"])
def test_exit_commands(launcher, command):
    launcher._COMMANDS.put(command)
    assert launcher.supervise([SimpleNamespace(poll=lambda: None)], 8000) == command


def test_info_then_threads_then_stop(launcher, monkeypatch):
    seen = []
    monkeypatch.setattr(launcher, "print_server_status", lambda cmd, port: seen.append((cmd, port)))
    for cmd in ["i", "t", "c"]:
        launcher._COMMANDS.put(cmd)
    launcher.supervise([SimpleNamespace(poll=lambda: None)], 8000)
    assert seen == [("i", 8000), ("t", 8000)]


def test_eof_does_not_enqueue_shutdown(launcher, monkeypatch):
    monkeypatch.setattr(sys, "stdin", iter([]))
    launcher.read_console()
    with pytest.raises(queue.Empty):
        launcher._COMMANDS.get_nowait()


def test_child_exit_ends_supervision(launcher):
    assert launcher.supervise([SimpleNamespace(poll=lambda: 1)], 8000) == "c"


@pytest.mark.parametrize("mode_args", [[], ["--singleplay"]])
def test_restart_keeps_options_and_stops_each_process(launcher, monkeypatch, mode_args):
    calls, stopped = [], []
    monkeypatch.setattr(sys, "argv", ["start.py", "--backend-only", "--no-browser", "--backend-port", "8123", *mode_args])
    monkeypatch.setattr(launcher, "ensure_backend_venv", lambda: "python")
    monkeypatch.setattr(launcher.threading.Thread, "start", lambda self: None)
    monkeypatch.setattr(launcher.signal, "signal", lambda *args: None)
    monkeypatch.setattr(launcher, "_stop", stopped.append)

    def start(*args, **kwargs):
        proc = SimpleNamespace(poll=lambda: None)
        calls.append((args, kwargs, proc))
        return proc

    monkeypatch.setattr(launcher, "start_backend", start)
    launcher._COMMANDS.put("r")
    launcher._COMMANDS.put("c")
    launcher.main()
    assert len(calls) == 2
    assert calls[0][:2] == calls[1][:2]
    assert calls[0][0] == ("python", 8123)
    assert calls[0][1]["extra_env"].get("MTG_SINGLEPLAY") == ("1" if mode_args else None)
    assert stopped == [call[2] for call in calls]


def test_wait_for_port_stops_when_backend_exits(launcher, monkeypatch):
    class FailedSocket:
        def settimeout(self, timeout):
            pass

        def connect_ex(self, address):
            return 1

        def close(self):
            pass

    states = iter([None, 2])
    monkeypatch.setattr(launcher.socket, 'socket', lambda *args: FailedSocket())
    monkeypatch.setattr(launcher.time, 'sleep', lambda seconds: None)
    assert not launcher.wait_for_port('127.0.0.1', 8000, process=SimpleNamespace(poll=lambda: next(states)))


def test_wait_for_port_allows_slow_backend_to_finish(launcher, monkeypatch, capsys):
    class Socket:
        def settimeout(self, timeout):
            pass

        def connect_ex(self, address):
            return next(results)

        def close(self):
            pass

    results = iter([1, 0])
    ticks = iter([0, 0, 0, 16, 16, 16])
    monkeypatch.setattr(launcher.socket, 'socket', lambda *args: Socket())
    monkeypatch.setattr(launcher.time, 'monotonic', lambda: next(ticks))
    monkeypatch.setattr(launcher.time, 'sleep', lambda seconds: None)
    assert launcher.wait_for_port('127.0.0.1', 8000, timeout=300, process=SimpleNamespace(poll=lambda: None), notice_after=15)
    assert 'still starting' in capsys.readouterr().out
