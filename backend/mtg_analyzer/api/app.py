"""FastAPI application factory and instance for the DeckLab backend.

Reference: docs/concepts/04_SERVER_CLIENT_ARCHITECTURE.md (PART 7, Phase 1).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator

import anyio.to_thread
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from mtg_analyzer import config

from mtg_analyzer.api.archetypes import router as archetypes_router
from mtg_analyzer.api.cards import router as cards_router
from mtg_analyzer.api.combos import router as combos_router
from mtg_analyzer.api.decks import router as decks_router
from mtg_analyzer.api.dynamic_analysis import router as dynamic_analysis_router
from mtg_analyzer.api.frontend_proxy import router as frontend_proxy_router
from mtg_analyzer.api.game import router as game_router
from mtg_analyzer.api.images import router as images_router
from mtg_analyzer.api.import_external import router as import_external_router
from mtg_analyzer.api.mcp_seat import router as mcp_seat_router
from mtg_analyzer.api.mcp_settings import router as mcp_settings_router
from mtg_analyzer.api.multiplayer import router as multiplayer_router
from mtg_analyzer.api.dependencies import get_game_session_manager, get_lobby, get_player_asset_store
from mtg_analyzer.api.multiplayer_ws import router as multiplayer_ws_router
from mtg_analyzer.api.multiplayer_ws import sweeper
from mtg_analyzer.api.player_assets import router as player_assets_router
from mtg_analyzer.api.saved_decks import router as saved_decks_router
from mtg_analyzer.api.solo import router as solo_router
from mtg_analyzer.api.stats import router as stats_router

from mtg_analyzer.api.request_guard import LOCAL_DEV_ORIGIN_REGEX as _LOCAL_DEV_ORIGIN_REGEX
from mtg_analyzer.api.request_guard import RequestGuardMiddleware
from mtg_analyzer.security_headers import SecurityHeadersMiddleware

logger = logging.getLogger(__name__)

#: uvicorn accepts a `trace` level that Python's `logging` has no name for
#: — treat it as `DEBUG` for the app's own loggers.
_LOG_LEVEL_ALIASES = {"TRACE": "DEBUG"}


def _configure_logging() -> None:
    """Set the level of the app's own `mtg_analyzer.*` loggers from
    `config.LOG_LEVEL` (default WARNING).

    Nothing in this project configured logging before, so `mtg_analyzer.*`
    records fell through to `logging.lastResort` — visible only at WARNING+
    and never at the level the operator asked for. This gives the
    `mtg_analyzer` parent logger an explicit level (so `--log info` really
    surfaces INFO) and, via `basicConfig`, a root stderr handler when one
    isn't already installed (tests, `python -m …`); under uvicorn the root
    stays handler-less and `basicConfig` is a no-op, uvicorn's own handler
    doing the emitting. The root level itself is left at WARNING so raising
    the app to DEBUG doesn't also unmute every third-party library.
    """
    name = _LOG_LEVEL_ALIASES.get(config.LOG_LEVEL, config.LOG_LEVEL)
    level = logging.getLevelNamesMapping().get(name, logging.WARNING)
    logging.basicConfig(level=logging.WARNING)
    logging.getLogger("mtg_analyzer").setLevel(level)


def _apply_server_thread_workers() -> None:
    """Resize the AnyIO worker-thread pool to `config.SERVER_THREAD_WORKERS`.

    Every gameplay endpoint is a synchronous `def`, so Starlette hands each
    call to this pool; its size is therefore the ceiling on how many games
    can be mid-step at the same time in this single process. AnyIO's own
    default is 40. Runs once at startup, from inside the event loop (the
    limiter is loop-bound). A bad value is logged and left alone rather
    than crashing the server on boot.
    """
    try:
        limiter = anyio.to_thread.current_default_thread_limiter()
        previous = limiter.total_tokens
        limiter.total_tokens = config.SERVER_THREAD_WORKERS
        if config.SERVER_THREAD_WORKERS != previous:
            logger.info(
                "server worker-thread pool set to %d (was %d)",
                config.SERVER_THREAD_WORKERS,
                previous,
            )
    except Exception:  # pragma: no cover - defensive, never block startup
        logger.warning(
            "could not resize the worker-thread pool to %r; using the default",
            config.SERVER_THREAD_WORKERS,
            exc_info=True,
        )


@contextlib.asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Size the request thread pool, then run the multiplayer watchdog for
    as long as the server is up.

    The watchdog disconnects a player who is holding a table up (`config.
    MULTIPLAYER_IDLE_TIMEOUT_SECONDS`), gives up seats whose grace period
    lapsed, forgets an abandoned PLR-4 identity token past `config.
    CLIENT_TOKEN_VALIDITY_SECONDS` (purging its player_assets uploads too),
    and passes priority for anyone currently absent so the players who *are*
    there can keep playing — see `api/multiplayer_ws.sweep_once`. Nothing
    else in the app needs a background task, so this is the whole lifespan.
    """
    _apply_server_thread_workers()
    task = asyncio.create_task(
        sweeper(
            get_lobby(), get_game_session_manager(),
            None if config.SINGLEPLAY else get_player_asset_store(),
        )
    )
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


def create_app() -> FastAPI:
    _configure_logging()
    app = FastAPI(title="DeckLab API", lifespan=_lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=_LOCAL_DEV_ORIGIN_REGEX,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    # Added after CORS so it is outermost: Host/Origin are vetted first (BUG-40/41/42).
    app.add_middleware(RequestGuardMiddleware)
    # Outermost of all, so even the guard's own 400/403 refusals carry the headers (BUG-44).
    app.add_middleware(SecurityHeadersMiddleware)
    from mtg_analyzer.api.console_status import router as console_status_router
    app.include_router(console_status_router)
    app.include_router(decks_router)
    app.include_router(saved_decks_router)
    app.include_router(archetypes_router)
    app.include_router(cards_router)
    app.include_router(combos_router)
    app.include_router(images_router)
    from mtg_analyzer.api.bug_reports import router as bug_reports_router
    app.include_router(bug_reports_router)
    app.include_router(game_router)
    app.include_router(dynamic_analysis_router)
    if not config.SINGLEPLAY:
        app.include_router(player_assets_router)
    app.include_router(import_external_router)
    if not config.SINGLEPLAY:
        app.include_router(multiplayer_router)
        app.include_router(mcp_seat_router)
        app.include_router(multiplayer_ws_router)
    else:
        # Solo against bots needs the catalogue, but no lobby or player identity.
        from mtg_analyzer.api.multiplayer import list_bots
        app.add_api_route("/api/multiplayer/bots", list_bots, methods=["GET"])
    app.include_router(mcp_settings_router)
    app.include_router(solo_router)
    app.include_router(stats_router)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/runtime-config")
    def runtime_config() -> dict[str, object]:
        return {"singleplay": config.SINGLEPLAY}

    # Must be included last: its catch-all `/{path:path}` route would
    # otherwise shadow every route above it (see frontend_proxy.py).
    app.include_router(frontend_proxy_router)

    return app


app = create_app()
