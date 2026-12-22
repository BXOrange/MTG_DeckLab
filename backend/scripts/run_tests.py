#!/usr/bin/env python3
"""Run the backend test suite with automatic stuck-test detection.

Per-test timeouts already come from `pytest.ini` (pytest-timeout), which
raises inside a hung test via SIGALRM and lets the suite continue — the
common case needs nothing beyond the documented `python -m pytest`
command; the failing test's own report names it directly
("Timeout (>20.0s) from pytest-timeout.").

This wrapper is the belt-and-suspenders path for the rarer hang
pytest-timeout can't reach on its own (a session-scoped fixture,
collection, or a C-level block that never returns to Python bytecode
for SIGALRM to land in, or the thread-method fallback on platforms
without SIGALRM, which aborts the whole process instead of just the one
test): a hard wall-clock ceiling on the *entire run* that kills the
process group and reports exactly which test was executing when it
fired, so a hang is diagnosed from one command instead of a dangling
prompt.

Resolves the backend venv itself (`setup/install.py`'s `ensure_backend_
venv`/`VENV_DIR` — the same "venv_win on Windows, venv elsewhere" switch
`start.sh`/`start.py` already use, see `VENV_DIR`'s docstring for why a
venv isn't relocatable across that split) rather than trusting whatever
interpreter launched this script, so it works the same run from any
shell — no "activate the venv first" step to get wrong or forget.

Runs in parallel by default (ENG-79): `-n auto --dist loadgroup` via
pytest-xdist, so tests tagged `xdist_group` (every `full_cache_parse` user,
see `tests/conftest.py`) share one worker and the pool parse runs once.
`--serial` opts out for debugging an order-dependent failure; an explicit
`-n`/`-p no:xdist` in the pytest args also wins. Without pytest-xdist
installed (it lives in `requirements-dev.txt`) the run falls back to serial
with a notice instead of failing.

Usage (from backend/):
  python scripts/run_tests.py [--serial] [--hard-timeout SECONDS] [pytest args...]
"""
from __future__ import annotations

import argparse
import os
import re
import signal
import subprocess
import sys
import threading
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_ROOT.parent / "setup"))
from install import ensure_backend_venv  # noqa: E402 (path must be set first)

# Serial lines start with the node id; xdist lines are "[gw3] PASSED tests/..::..".
TEST_NODE_RE = re.compile(r"^(?:\[gw\d+\]\s+\S+\s+)?(tests/\S+::\S+)")

#: Worker count and distribution for the default parallel run. `loadgroup`
#: keeps every `xdist_group` on one worker and load-balances the rest.
#: Per-test ceiling under xdist: ten workers share the cores (and often the host with
#: other runs), so CPU-bound tests that take a few seconds alone can cross the serial 20s
#: ceiling (`pytest.ini`) without being hung. Still catches a real hang.
PARALLEL_TEST_TIMEOUT_S = 60
PARALLEL_ARGS = ["-n", "auto", "--dist", "loadgroup", "--timeout", str(PARALLEL_TEST_TIMEOUT_S)]


def parallel_args(python: Path, pytest_args: list[str], serial: bool) -> list[str]:
    """xdist arguments to prepend, or [] when serial was asked for or is impossible."""
    if serial or any(
        a == "no:xdist" or a.startswith(("-n", "--numprocesses", "--dist"))
        for a in pytest_args
    ):
        return []
    if subprocess.run([str(python), "-c", "import xdist"], capture_output=True).returncode != 0:
        print(
            "pytest-xdist is not installed (pip install -r backend/requirements-dev.txt); "
            "running serially.",
            file=sys.stderr,
        )
        return []
    return PARALLEL_ARGS


#: Whole-run wall-clock ceiling. Full-cache runtime depends on machine and pool;
#: this generous ceiling catches hangs, rather than enforcing a performance budget.
DEFAULT_HARD_TIMEOUT_S = 1800.0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--timings", type=Path, metavar="XML_PATH",
        help="write JUnit timings and show the slowest 25 setup/call/teardown phases; "
        "use separate paths for regular and --full-cache runs",
    )
    parser.add_argument(
        "--hard-timeout",
        type=float,
        default=DEFAULT_HARD_TIMEOUT_S,
        help="Overall wall-clock ceiling in seconds for the whole run "
        f"(default: {DEFAULT_HARD_TIMEOUT_S:.0f}). Only "
        "fires if a hang isn't already caught by pytest-timeout's own "
        "per-test timer.",
    )
    parser.add_argument(
        "--serial", action="store_true",
        help="run in one process (no pytest-xdist); use to debug order dependencies",
    )
    args, pytest_args = parser.parse_known_args()

    python = ensure_backend_venv()
    timing_args = []
    if args.timings is not None:
        timing_args = ["--durations=25", f"--junitxml={args.timings.resolve()}"]
    xdist_args = parallel_args(python, pytest_args, args.serial)
    cmd = [str(python), "-m", "pytest", "-v", *xdist_args, *timing_args, *pytest_args]
    proc = subprocess.Popen(
        cmd,
        cwd=BACKEND_ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        start_new_session=True,  # own process group, so a hard-timeout kill gets everything
    )

    last_test = "(collection / session setup -- no test had started yet)"
    killed = threading.Event()

    def kill_on_hard_timeout() -> None:
        killed.set()
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

    watchdog = threading.Timer(args.hard_timeout, kill_on_hard_timeout)
    watchdog.daemon = True
    watchdog.start()

    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            sys.stdout.write(line)
            sys.stdout.flush()
            match = TEST_NODE_RE.match(line.strip())
            if match:
                last_test = match.group(1)
        proc.wait()
    finally:
        watchdog.cancel()

    if killed.is_set():
        print(
            f"\nSTUCK TEST DETECTED: no result after {args.hard_timeout:.0f}s, "
            f"run killed. Last test that had started: {last_test}",
            file=sys.stderr,
        )
        return 124

    if proc.returncode is not None and proc.returncode < 0:
        print(
            f"\nSTUCK TEST DETECTED: pytest process was terminated (signal "
            f"{-proc.returncode}) -- see any thread dump above. Last test "
            f"that had started: {last_test}",
            file=sys.stderr,
        )
        return 124

    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
