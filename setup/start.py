#!/usr/bin/env python3
r"""Cross-platform start routine for DeckLab.

Ensures the backend virtual environment is set up (so a single
`start.py` call works on a fresh checkout without running install.py
first) and starts both the backend API server (uvicorn) and the
frontend static server. Pure standard library, works the same on
macOS/Linux/Windows as long as a Python 3 interpreter is on PATH.

Usage:
  python3 setup/start.py  [--port 8765] [--backend-port 8000] [--backend-tests] [--no-browser] [--scryfall-primary] [--host HOST]
  python setup\start.py   [--port 8765] [--backend-port 8000] [--backend-tests] [--no-browser] [--scryfall-primary] [--host HOST]

  --log LEVEL             backend log level (app loggers + uvicorn);
                         default "warning"
  --host HOST             override the backend bind address (uvicorn --host);
                         the run mode otherwise decides it (--lan/--online:
                         all interfaces, --localdev: loopback).

Run modes (docs/concepts/15_ACCOUNT_SYSTEM_PLAN.md; guide: docs/Reference/SERVER_GUIDE.md).
Without a mode flag LAN mode applies:
  --lan                   (default) bind all interfaces; only allowlisted client
                          networks get in (default: the host's interface
                          subnets, needs psutil); accounts, sign-up needs an
                          invitation token
  --allow-network CIDR    LAN mode: allowed network, repeatable, e.g. 192.168.179.0/24
  --online                any address, HTTPS only: --tls-cert/--tls-key, or
                          --behind-tls-proxy when a proxy terminates TLS (binds
                          loopback; --trusted-proxy CIDR, repeatable, names the
                          proxies whose X-Forwarded-* headers are believed)
  --admin-port N          --behind-tls-proxy: loopback-only admin listener on this port
                          (default: backend port + 1; 0 = off). Same process; serves only
                          /admin and /api/admin; no authenticator code needed there.
  --localdev              loopback only; the built-in player "local" is
                          signed in automatically
  --singleplay            account-free loopback mode; fixed Offline player, shared
                          global decks only, no player or multiplayer databases/routes
First invitation on a fresh install: python backend/scripts/manage_accounts.py invite

LAN example:
  macOS/Linux: ./start.sh --allow-network 192.168.179.0/24
  Windows:     start.bat --allow-network 192.168.179.0/24
  On another device in the same LAN, open http://<server LAN IP>:8000.
  Use --backend-port PORT to change that port (not --port). Allow the backend
  port through the server firewall if needed; the frontend stays internal
  behind the backend proxy. The allowlist is a convenience boundary, accounts
  are the access control. See docs/Reference/OPERATIONS.md.
The accounts database is encrypted; its key must exist (first start creates it
on a fresh install): see docs/Reference/SERVER_GUIDE.md.

Worker/concurrency knobs (each also has a matching MTG_* env var and a
key in backend/mtg_analyzer/config.json; the flag wins over both):
  --server-threads N          how many games may be mid-step at once in the
                              one backend process (default 40)
  --analysis-jobs N           how many dynamic-analysis jobs run at once
  --analysis-match-workers N  worker processes ONE analysis job spreads its
                              matches across for real speed-up (0 = one per
                              CPU core, 1 = in-process)
"""

import argparse
import ipaddress
import os
import json
import queue
import secrets
import sys
import threading
import urllib.request
import signal
import socket
import subprocess
import time
import webbrowser
from contextlib import closing

from install import BACKEND_DIR, ROOT, ensure_backend_venv

FRONTEND_DIR = ROOT / "frontend"
NO_CACHE_SERVER = ROOT / "setup" / "no_cache_server.py"


# One input reader survives restarts; EOF leaves process supervision running.
_COMMANDS = queue.Queue()
_CONSOLE_TOKEN = secrets.token_urlsafe(32)
_POLL_SECONDS = 0.2
_STATUS_TIMEOUT_SECONDS = 3


def read_console() -> None:
    try:
        for line in sys.stdin:
            _COMMANDS.put(line.strip().lower())
    except (OSError, ValueError):
        pass  # No console (e.g. IDE or detached launch).


def print_server_status(command: str, backend_port: int | None) -> None:
    if backend_port is None:
        print("Kein Backend gestartet; Spieler-/Backend-Threadstatus nicht verfügbar.")
        return
    request = urllib.request.Request(
        f"http://127.0.0.1:{backend_port}/api/console-status",
        headers={"X-Console-Token": _CONSOLE_TOKEN},
    )
    try:
        # Local control traffic must not go through environment HTTP proxies.
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
            request, timeout=_STATUS_TIMEOUT_SECONDS
        ) as response:
            status = json.load(response)
        if command == "t":
            print(f"Backend: {len(status['threads'])} laufende Python-Threads: "
                  + ", ".join(status["threads"]))
        else:
            print(f"Verbundene Spieler: {len(status['players'])}: "
                  + (", ".join(status["players"]) or "keine"))
            print(f"Multiplayer-Spiele: {len(status['games'])}")
            for game in status["games"]:
                print(f"  {game['name']} ({game['id']}): {game['status']}")
            print(f"Weitere Spiel-WebSockets: {status['game_connections']}")
    except (OSError, ValueError) as exc:
        print(f"Statusabfrage fehlgeschlagen: {exc}")


def supervise(processes, backend_port: int | None) -> str:
    print(
        "\nServer-Steuerung — Taste eingeben und Enter drücken:\n"
        "  c  Server beenden\n"
        "  r  Server neu starten (laufende Spiele gehen verloren)\n"
        "  i  Anzahl/Namen verbundener Spieler und Spiele anzeigen\n"
        "  t  Anzahl/Namen laufender Backend-Threads anzeigen\n",
        flush=True,
    )
    while all(proc.poll() is None for proc in processes):
        try:
            command = _COMMANDS.get(timeout=_POLL_SECONDS)
        except queue.Empty:
            continue
        if command in {"c", "r"}:
            return command
        if command in {"i", "t"}:
            print_server_status(command, backend_port)
        elif command:
            print("Unbekannter Befehl. Verfügbar: c, r, i, t (jeweils + Enter).")
    return "c"


def run_backend_tests(python) -> None:
    print("Running backend tests ...")
    subprocess.run([str(python), "-m", "pytest", "tests/"], cwd=str(BACKEND_DIR), check=True)


# Importing the full card catalogue can take longer on cold or slow disks.
# A finite limit still catches a server that remains alive but never binds.
BACKEND_START_TIMEOUT_SECONDS = 300.0
BACKEND_START_NOTICE_SECONDS = 15.0


def wait_for_port(host: str, port: int, timeout: float = 15.0, *, process=None, notice_after=None) -> bool:
    deadline = time.monotonic() + timeout
    notice = time.monotonic() + notice_after if notice_after is not None else None
    while time.monotonic() < deadline:
        if process is not None and process.poll() is not None:
            return False
        if notice is not None and time.monotonic() >= notice:
            print("Backend is still starting; loading the card catalogue can take a while ...", flush=True)
            notice = None
        with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as sock:
            sock.settimeout(0.3)
            if sock.connect_ex((host, port)) == 0:
                return True
        time.sleep(0.2)
    return False


def _detect_lan_ip() -> str | None:
    """Best-effort local-network IP for the "open this from another
    computer" message. The standard trick: a UDP socket's connect() never
    actually sends a packet (UDP is connectionless) — it just makes the OS
    pick the local address it would route a public destination through,
    which getsockname() then reads back. Never allowed to block or fail
    startup: any error here just means the message falls back to printing
    the raw --host value instead of a concrete IP.
    """
    try:
        with closing(socket.socket(socket.AF_INET, socket.SOCK_DGRAM)) as sock:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
    except OSError:
        return None


#: Largest WebSocket frame uvicorn accepts (bytes); lobby messages are tiny, board views only flow outward.
WS_MAX_FRAME_BYTES = 65536

#: Loopback addresses uvicorn's own --host would also treat as local-only;
#: used only to decide whether the "reachable from this network" warning
#: below applies, not to validate --host itself (uvicorn does that).
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


#: Run modes (docs/concepts/15_ACCOUNT_SYSTEM_PLAN.md §1). No flag means LAN mode (PLR-9e cutover):
#: accounts and invitations, reachable only from the allowlisted networks.
RUN_MODES = ("lan", "online", "localdev")
DEFAULT_RUN_MODE = "lan"
#: `--lan` without `--host` binds every interface; the peer allowlist then decides who gets in.
LAN_BIND_HOST = "0.0.0.0"
#: `--online --behind-tls-proxy` without `--host` binds loopback: the same-host proxy is the only way in (BUG-52).
PROXY_BIND_HOST = "127.0.0.1"


#: Defaults of `--port` / `--backend-port`, shared with the argument parser in `main`.
DEFAULT_FRONTEND_PORT = 8765
DEFAULT_BACKEND_PORT = 8000
#: PLR-19: the admin listener defaults to the backend port + 1 (loopback only, proxy mode only).
ADMIN_PORT_OFFSET = 1
MAX_PORT = 65535


def resolve_run_mode(args, parser) -> tuple[str, str | None, dict]:
    """Validate the run-mode flags; return (mode, bind host, extra backend env)."""
    chosen = [m for m in RUN_MODES if getattr(args, m)]
    if len(chosen) > 1:
        parser.error("--lan, --online and --localdev are mutually exclusive")
    mode = chosen[0] if chosen else DEFAULT_RUN_MODE
    host = args.host
    env: dict = {}
    for cidr in args.allow_network:
        try:
            ipaddress.ip_network(cidr, strict=False)
        except ValueError:
            parser.error(f"--allow-network: invalid CIDR {cidr!r}")
    if args.allow_network:
        if mode != "lan":
            parser.error("--allow-network only applies to --lan")
        env["MTG_ALLOWED_NETWORKS"] = ",".join(args.allow_network)
    if mode == "localdev" and host is not None and host not in _LOOPBACK_HOSTS:
        parser.error("--localdev is loopback only and cannot be combined with a non-loopback --host")
    if mode == "online" and not (args.tls_cert and args.tls_key) and not args.behind_tls_proxy:
        parser.error("--online needs TLS: pass --tls-cert and --tls-key, or --behind-tls-proxy if a proxy terminates TLS")
    if mode != "online" and (args.tls_cert or args.tls_key or args.behind_tls_proxy):
        parser.error("--tls-cert/--tls-key/--behind-tls-proxy only apply to --online")
    if bool(args.tls_cert) != bool(args.tls_key):
        parser.error("--tls-cert and --tls-key must be given together")
    if mode == "lan" and host is None:
        host = LAN_BIND_HOST
    if mode == "online" and host is None:
        # BUG-52: behind a proxy only the proxy needs to reach the backend; binding every interface
        # would let anyone on the network send forged forwarding headers straight to it.
        host = PROXY_BIND_HOST if args.behind_tls_proxy else LAN_BIND_HOST
    if args.behind_tls_proxy and host not in _LOOPBACK_HOSTS:
        print(f"WARNING: --behind-tls-proxy with --host {host}: the backend is reachable around the proxy. "
              "Firewall the backend port to the proxy only.", file=sys.stderr)
    env["MTG_RUN_MODE"] = mode
    if args.tls_cert:
        env["MTG_TLS_CERT"], env["MTG_TLS_KEY"] = args.tls_cert, args.tls_key
    trusted = getattr(args, "trusted_proxy", None) or []
    for cidr in trusted:
        try:
            ipaddress.ip_network(cidr, strict=False)
        except ValueError:
            parser.error(f"--trusted-proxy: invalid CIDR {cidr!r}")
    if trusted:
        if not args.behind_tls_proxy:
            parser.error("--trusted-proxy only applies to --online --behind-tls-proxy")
        env["MTG_TRUSTED_PROXIES"] = ",".join(trusted)
    admin_port = getattr(args, "admin_port", None)
    if admin_port is not None and not args.behind_tls_proxy:
        parser.error("--admin-port only applies to --online --behind-tls-proxy")
    if args.behind_tls_proxy:
        # PLR-19: the proxied port can never prove a request is local (BUG-52), so the operator on this
        # machine gets a loopback-only admin listener (same process, same state) instead.
        backend_port = getattr(args, "backend_port", DEFAULT_BACKEND_PORT)
        if admin_port is None:
            admin_port = backend_port + ADMIN_PORT_OFFSET
        if admin_port != 0:  # 0 = no admin listener
            if not 1 <= admin_port <= MAX_PORT:
                parser.error(f"--admin-port must be between 1 and {MAX_PORT} (0 disables it)")
            if admin_port in (backend_port, getattr(args, "port", DEFAULT_FRONTEND_PORT)):
                parser.error("--admin-port must differ from --port and --backend-port")
            env["MTG_ADMIN_PORT"] = str(admin_port)
    if args.behind_tls_proxy:
        # Lets the backend accept `X-Forwarded-Proto: https` as proof of TLS for remote /admin (PLR-9d).
        env["MTG_BEHIND_TLS_PROXY"] = "1"
    return mode, host, env


def start_backend(
    python, port: int, scryfall_primary: bool = False, extra_env=None, log_level: str = "warning",
    frontend_origin: str | None = None, host: str | None = None,
) -> subprocess.Popen:
    print(f"Starting backend API at http://localhost:{port} ...")
    if host is not None and host not in _LOOPBACK_HOSTS:
        # Reachable from the network: say where, and which mode guards it
        # (accounts + the peer allowlist), rather than leaving it silent.
        lan_ip = _detect_lan_ip()
        reachable_at = f"http://{lan_ip}:{port}" if lan_ip else f"http://{host}:{port}"
        if (extra_env or {}).get("MTG_RUN_MODE"):
            print(f"Backend reachable at {reachable_at} ({extra_env['MTG_RUN_MODE']} mode, accounts + peer allowlist).")
        else:
            print(f"WARNING: backend is reachable from the network at {reachable_at} (no run mode set).")
    admin_port = (extra_env or {}).get("MTG_ADMIN_PORT")
    if admin_port:
        print(f"Local admin listener at http://127.0.0.1:{admin_port}/admin (loopback only, no authenticator code).")
    env = os.environ.copy()
    env["MTG_CONSOLE_TOKEN"] = _CONSOLE_TOKEN
    if scryfall_primary:
        # See mtg_analyzer/config.py's SCRYFALL_PRIMARY: switches
        # LazyCardLoader from the default cache-primary loading policy to
        # always refetching a stale cached card from Scryfall.
        env["MTG_SCRYFALL_PRIMARY"] = "1"
    if host is not None:
        # Host-header / Origin allowlist (api/request_guard.py): a LAN client
        # reaching the server by this address must keep working.
        env["MTG_BIND_HOST"] = host
    if frontend_origin is not None:
        # Tells the backend's catch-all proxy (api/frontend_proxy.py) where
        # the frontend static server actually landed, in case --port picked
        # something other than config.py's built-in default (8765).
        env["MTG_FRONTEND_ORIGIN"] = frontend_origin
    # Worker knobs (--server-threads / --analysis-jobs /
    # --analysis-match-workers) are passed to the app as MTG_* env vars,
    # read by mtg_analyzer/config.py. See main().
    for key, value in (extra_env or {}).items():
        env[key] = str(value)
    # A single uvicorn process on purpose — no `--workers N`. The game
    # session manager, the multiplayer lobby and the dynamic-analysis job
    # registry are all in-memory, process-wide singletons
    # (api/dependencies.py), so a second worker process would not see a
    # session created on the first. Concurrency within the one process is
    # via the request thread pool (--server-threads) and, for analysis, a
    # per-job process pool (--analysis-match-workers).
    # `--log-level` defaults to "warning" here rather than uvicorn's own
    # "info": a normal run is quiet, and `--log` raises both this and the
    # app's `mtg_analyzer.*` loggers (via MTG_LOG_LEVEL, see main()).
    cmd = [
        str(python), "-m", "uvicorn", "mtg_analyzer.api.app:app",
        "--port", str(port), "--log-level", str(log_level),
        "--no-access-log",
        # PLR-9c: sockets carry small JSON control frames only, so compression buys nothing
        # (and invites compression-bomb/CRIME-style surprises), and a frame past the cap is
        # refused by the protocol layer before any handler sees it.
        "--ws-per-message-deflate", "false",
        "--ws-max-size", str(WS_MAX_FRAME_BYTES),
    ]
    if host is not None:
        # Omitted entirely (not just left at a default) when the caller
        # doesn't ask for it, so uvicorn's own default (127.0.0.1,
        # loopback-only) applies untouched — this flag only ever widens
        # reachability, never narrows or changes it by default.
        cmd += ["--host", host]
    cert, key = env.get("MTG_TLS_CERT"), env.get("MTG_TLS_KEY")
    if cert and key:
        cmd += ["--ssl-certfile", cert, "--ssl-keyfile", key]
    return subprocess.Popen(cmd, cwd=str(BACKEND_DIR), env=env)


def _stop(proc: subprocess.Popen) -> None:
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def start_frontend(python, port: int, open_browser: bool) -> subprocess.Popen:
    url = f"http://localhost:{port}"
    if open_browser:
        # --frontend-only: this IS the URL to open (no backend proxy in front of it).
        print(f"Starting frontend at {url} (Ctrl+C to stop) ...")
    else:
        # Combined run: the backend proxies to this port (api/frontend_proxy.py);
        # nothing should open it directly, see run_servers().
        print(f"Starting frontend (internal, proxied by the backend) at {url} ...")
    # A custom no-cache server, not the stdlib `http.server` module
    # directly: plain http.server sends no Cache-Control header, so
    # browsers can serve a stale cached copy on a normal reload after a
    # file changes (see setup/no_cache_server.py).
    #
    # Uses the same venv `python` as the backend rather than
    # `sys.executable` (whatever launched this script): on macOS, a
    # process's permission to accept incoming local connections is
    # granted per binary identity, and the venv python is the one
    # already proven trusted by the backend server above. Spawning the
    # frontend under a different, unapproved python binary can leave it
    # silently unreachable (socket bound, but the OS drops incoming
    # connections) with no error from the child — which then looks like
    # this server simply "never becomes ready".
    frontend_proc = subprocess.Popen(
        [str(python), str(NO_CACHE_SERVER), str(port)], cwd=str(FRONTEND_DIR)
    )

    if open_browser:
        if not wait_for_port("127.0.0.1", port):
            # Don't leave the just-spawned server running as an orphan that
            # blocks this same port on the next attempt.
            _stop(frontend_proc)
            raise RuntimeError(f"Frontend server did not become ready on port {port}.")
        webbrowser.open(url)

    return frontend_proc


def run_servers(
    python, port: int, backend_port: int, open_browser: bool, scryfall_primary: bool = False,
    extra_env=None, log_level: str = "warning", host: str | None = None,
) -> str:
    # The backend proxies non-/api//ws requests to the frontend (see
    # api/frontend_proxy.py), so it's the only port a browser needs to
    # reach — tell it exactly where the frontend landed, since --port can
    # move that away from config.py's built-in default. The frontend
    # process itself always stays loopback-only regardless of --host: only
    # the backend needs to be reachable beyond this machine now.
    backend_proc = start_backend(
        python, backend_port, scryfall_primary=scryfall_primary, extra_env=extra_env, log_level=log_level,
        frontend_origin=f"http://127.0.0.1:{port}", host=host,
    )
    frontend_proc = None
    try:
        if not wait_for_port("127.0.0.1", backend_port, timeout=BACKEND_START_TIMEOUT_SECONDS,
                             process=backend_proc, notice_after=BACKEND_START_NOTICE_SECONDS):
            exit_code = backend_proc.poll()
            if exit_code is not None:
                raise RuntimeError(f"Backend API exited with code {exit_code} before becoming ready on port {backend_port}; see the error above.")
            raise RuntimeError(f"Backend API did not become ready on port {backend_port} after {BACKEND_START_TIMEOUT_SECONDS:.0f} seconds.")

        # open_browser=False here even when the caller wants a browser
        # opened: the frontend is now an internal proxy target, not
        # something to open directly — see the webbrowser.open() call below,
        # once both servers (and the proxy path between them) are ready.
        frontend_proc = start_frontend(python, port, open_browser=False)

        if open_browser:
            if not wait_for_port("127.0.0.1", port):
                _stop(frontend_proc)
                raise RuntimeError(f"Frontend server did not become ready on port {port}.")
            webbrowser.open(f"http://localhost:{backend_port}")

        return supervise([backend_proc, frontend_proc], backend_port)
    except Exception as exc:
        print(f"Startup failed: {exc}")
        _stop(backend_proc)
        raise
    finally:
        if frontend_proc is not None:
            _stop(frontend_proc)
        _stop(backend_proc)


def main() -> None:
    parser = argparse.ArgumentParser(description="Start DeckLab.")
    parser.add_argument("--port", type=int, default=DEFAULT_FRONTEND_PORT, help="Frontend server port (default: 8765)")
    parser.add_argument("--backend-port", type=int, default=DEFAULT_BACKEND_PORT, help="Backend API port (default: 8000)")
    parser.add_argument("--backend-tests", action="store_true", help="Run the backend pytest suite first")
    parser.add_argument("--no-browser", action="store_true", help="Don't auto-open a browser tab")
    parser.add_argument("--backend-only", action="store_true", help="Start the backend API without the frontend server")
    parser.add_argument("--frontend-only", action="store_true", help="Start the frontend server without the backend API")
    parser.add_argument("--singleplay", action="store_true",
                        help="Offline player with global decks only; no player database or multiplayer lobby")
    parser.add_argument(
        "--host",
        default=None,
        metavar="HOST",
        help=(
            "Override the backend bind address, passed straight through as uvicorn's own "
            "--host. Default: decided by the run mode (--lan/--online bind all interfaces, "
            "--localdev/--singleplay stay on loopback). Accounts are required in LAN/online "
            "mode, not in --localdev or --singleplay (see SERVER_GUIDE.md). "
            "The frontend static server (setup/no_cache_server.py) always stays "
            "loopback-only regardless of this flag — the backend proxies it "
            "internally, so only the backend needs to be reachable beyond this "
            "machine (see api/frontend_proxy.py)."
        ),
    )
    parser.add_argument("--lan", action="store_true", help="LAN mode: bind all interfaces, accept only allowlisted networks (PLR-9)")
    parser.add_argument("--online", action="store_true", help="Online mode: any address, HTTPS only (needs --tls-cert/--tls-key or --behind-tls-proxy)")
    parser.add_argument("--localdev", action="store_true", help="Local dev mode: loopback only, enables the default-localuser")
    parser.add_argument(
        "--allow-network", action="append", default=[], metavar="CIDR",
        help="LAN mode: allowed client network, e.g. 192.168.179.0/24 (repeatable; replaces the interface-subnet default)",
    )
    parser.add_argument(
        "--admin-port", type=int, default=None, metavar="N",
        help=(
            "--behind-tls-proxy: port of the loopback-only admin listener (same process; /admin and "
            "/api/admin only, no authenticator code needed). Default: --backend-port + 1; 0 disables it."
        ),
    )
    parser.add_argument("--tls-cert", default=None, metavar="FILE", help="--online: TLS certificate (PEM)")
    parser.add_argument("--tls-key", default=None, metavar="FILE", help="--online: TLS private key (PEM)")
    parser.add_argument("--behind-tls-proxy", action="store_true", help="--online: a reverse proxy in front terminates TLS")
    parser.add_argument(
        "--trusted-proxy", action="append", default=[], metavar="CIDR",
        help="--behind-tls-proxy: reverse-proxy address whose X-Forwarded-* headers are believed (repeatable; default loopback)",
    )
    parser.add_argument(
        "--scryfall-primary",
        action="store_true",
        help=(
            "Always refetch a stale cached card from Scryfall instead of serving it "
            "as-is (this project's original behavior). Default is cache-primary: an "
            "already-cached card is never auto-refetched, avoiding surprise Scryfall "
            "calls (and rate limits) on an ordinary deck load."
        ),
    )
    parser.add_argument(
        "--log",
        default=None,
        metavar="LEVEL",
        choices=["critical", "error", "warning", "info", "debug", "trace"],
        help=(
            "Backend log level for both the app's own loggers and uvicorn. "
            "Default: warning (quiet). Use 'info' or 'debug' to see engine/parser detail."
        ),
    )
    # Worker/concurrency knobs. Each maps to an MTG_* env var read by
    # mtg_analyzer/config.py, and overrides both backend/mtg_analyzer/
    # config.json and the built-in default. Left unset here, the file /
    # default decide.
    parser.add_argument(
        "--server-threads", type=int, default=None, metavar="N",
        help="How many blocking requests (i.e. games mid-step) the backend handles at once (default 40).",
    )
    parser.add_argument(
        "--analysis-jobs", type=int, default=None, metavar="N",
        help="How many dynamic-analysis jobs run concurrently (admission cap, default 4).",
    )
    parser.add_argument(
        "--analysis-match-workers", type=int, default=None, metavar="N",
        help=(
            "Worker processes ONE dynamic-analysis job spreads its independent match "
            "simulations across (real speed-up). 0 = one per CPU core, 1 = in-process."
        ),
    )
    args = parser.parse_args()
    if args.singleplay:
        if args.frontend_only or args.lan or args.online:
            parser.error("--singleplay requires a local backend")
        args.localdev = True
    run_mode, args.host, mode_env = resolve_run_mode(args, parser)
    if args.singleplay:
        mode_env["MTG_SINGLEPLAY"] = "1"

    worker_env = dict(mode_env)
    if args.server_threads is not None:
        worker_env["MTG_SERVER_THREAD_WORKERS"] = args.server_threads
    if args.analysis_jobs is not None:
        worker_env["MTG_DYNAMIC_ANALYSIS_WORKERS"] = args.analysis_jobs
    if args.analysis_match_workers is not None:
        worker_env["MTG_DYNAMIC_ANALYSIS_MATCH_WORKERS"] = args.analysis_match_workers

    # No --log: uvicorn is quieted to "warning" (vs its own "info" default)
    # and the app's own loggers keep their config.json / WARNING default.
    # With --log: force both to that level (MTG_LOG_LEVEL wins over the file).
    log_level = args.log or "warning"
    if args.log is not None:
        worker_env["MTG_LOG_LEVEL"] = args.log

    if args.backend_only and args.frontend_only:
        parser.error("--backend-only and --frontend-only cannot be used together")

    print("Ensuring backend virtual environment is set up ...")
    python = ensure_backend_venv()
    print()

    if args.backend_tests:
        run_backend_tests(python)
        print()

    threading.Thread(target=read_console, name="console-input", daemon=True).start()

    def handle_sigterm(_signum, _frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, handle_sigterm)
    try:
        while True:
            if args.backend_only or args.frontend_only:
                proc = None
                try:
                    if args.backend_only:
                        proc = start_backend(
                            python, args.backend_port, scryfall_primary=args.scryfall_primary,
                            extra_env=worker_env, log_level=log_level, host=args.host,
                        )
                    else:
                        proc = start_frontend(python, args.port, open_browser=not args.no_browser)
                    action = supervise([proc], args.backend_port if args.backend_only else None)
                finally:
                    if proc is not None:
                        _stop(proc)
            else:
                action = run_servers(
                    python, args.port, args.backend_port,
                    open_browser=not args.no_browser, scryfall_primary=args.scryfall_primary,
                    extra_env=worker_env, log_level=log_level, host=args.host,
                )
            if action != "r":
                break
            print("Server werden neu gestartet ...", flush=True)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
