"""Ordered, deterministic fan-out of a per-card parse over the card pool (PAR-355).

The whole-pool parse is the slow step of `parser_probe.py` (`snapshot`/`diff`), `coverage_report.py` and
`find_fragments.py`. Each card parses independently, so the pool is cut into contiguous chunks, the chunks are parsed
in forked workers and the per-chunk results are concatenated in chunk order: the merged list is item-for-item the
serial one, whatever the worker count or scheduling.

`fork` is used on purpose: the workers inherit the loaded card list and the already-imported parser instead of
pickling cards, and every worker keeps its own warm caches. Where `fork` does not exist (Windows), or with one job,
the map runs serially in-process, so the result is the same everywhere.
"""

from __future__ import annotations

import gc
import multiprocessing
import os
import re
from typing import Callable, Sequence, TypeVar

T = TypeVar("T")
R = TypeVar("R")

#: Environment override of the worker count (`1` forces the serial path).
JOBS_ENV = "MTG_PARSE_JOBS"
#: Chunks per worker. More than one so a slow chunk (a run of long cards) cannot leave the other workers idle.
CHUNKS_PER_WORKER = 32

#: The parser compiles about 22,000 distinct patterns over the pool; `re` keeps only 512 and recompiles the rest, which
#: costs about 15 % of the parse CPU. A pool-scan tool is short-lived, so the cache is lifted for the run.
RE_CACHE_SIZE = 1_000_000

# Set in the parent right before the pool forks; the workers read them through copy-on-write memory.
_WORK: tuple[Callable, Sequence] | None = None


def default_jobs() -> int:
    """`MTG_PARSE_JOBS`, else the CPU count."""
    env = os.environ.get(JOBS_ENV)
    if env:
        return max(1, int(env))
    return os.cpu_count() or 1


def _run_chunk(bounds: tuple[int, int]) -> list:
    func, items = _WORK  # type: ignore[misc]
    lo, hi = bounds
    return [func(item) for item in items[lo:hi]]


def ordered_map(func: Callable[[T], R], items: Sequence[T], jobs: int | None = None) -> list[R]:
    """`[func(item) for item in items]`, computed by `jobs` forked workers; `func` must be a module-level function.

    The results come back in input order. `func` must not depend on state a previous item left behind other than
    pure caches (each worker sees only its own chunks)."""
    global _WORK
    re._MAXCACHE = max(re._MAXCACHE, RE_CACHE_SIZE)  # type: ignore[attr-defined]
    jobs = default_jobs() if jobs is None else max(1, jobs)
    if jobs == 1 or len(items) < 3 or "fork" not in multiprocessing.get_all_start_methods():
        return [func(item) for item in items]
    # The first item runs here, before the fork: the parser builds its lazy tables on the first card, and the workers
    # then inherit them instead of each rebuilding them.
    first = func(items[0])
    rest = items[1:]
    n_chunks = min(len(rest), jobs * CHUNKS_PER_WORKER)
    step = -(-len(rest) // n_chunks)  # ceiling division
    bounds = [(lo, min(lo + step, len(rest))) for lo in range(0, len(rest), step)]
    _WORK = (func, rest)
    # Freeze the inherited heap out of the collector: a generational pass in a worker would touch (and so copy) every
    # page of the card list and parser tables the parent shares copy-on-write.
    gc.collect()
    gc.freeze()
    try:
        with multiprocessing.get_context("fork").Pool(min(jobs, len(bounds))) as pool:
            chunks = pool.map(_run_chunk, bounds, chunksize=1)
    finally:
        _WORK = None
        gc.unfreeze()
    return [first] + [result for chunk in chunks for result in chunk]
