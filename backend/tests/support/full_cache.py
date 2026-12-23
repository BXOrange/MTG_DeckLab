"""One fresh, observed parse of the card pool for independent full-cache checks.

No disk memo or test verdicts are reused. Public parse_oracle still returns
fresh specs; only its private memo is warmed by this session's observed pass.
"""

import os
import pickle
import sys
import time
from dataclasses import dataclass
from collections.abc import Iterable
from pathlib import Path

from mtg_analyzer.models.cards.card import Card
from mtg_analyzer.parser.oracle import gate
from mtg_analyzer.parser.oracle.catalogue import handlers as H

READING_FACTS = ("self_subject", "previous_subject", "group_subject", "previous_selector", "attached_subject")


@dataclass(frozen=True)
class FullCacheParse:
    cards: tuple[Card, ...]
    clauses: frozenset[tuple[str, frozenset[str]]]


#: Cards per task when the pass fans out; many small stripes keep the workers evenly loaded (long cards cluster by name).
STRIPES_PER_WORKER = 8


def _observe_serial(cards: tuple[Card, ...]):
    """One in-process observed pass: (clauses seen, fresh memo). Restores the hook and the live memo whatever happens."""
    seen = set()
    original_match = H._match_clause_once
    original_memo = gate._PARSE_CACHE
    fresh_memo = {}

    def record(clause, *, reading):
        seen.add((clause, frozenset(f for f in READING_FACTS if getattr(reading, f))))
        return original_match(clause, reading=reading)

    gate._PARSE_CACHE = fresh_memo  # warm input must not hide handler visits
    H._match_clause_once = record
    try:
        for card in cards:
            gate.parse_oracle(card)
    finally:
        H._match_clause_once = original_match
        gate._PARSE_CACHE = original_memo
    return seen, fresh_memo


def _observe_stripe(cards: tuple[Card, ...]):
    """Pool-worker entry: a fresh interpreter's cold, observed parse of one stripe."""
    return _observe_serial(cards)


def _observe_parallel(cards: tuple[Card, ...], workers: int):
    """The same observation, cold-parsed by `workers` freshly spawned interpreters.

    `spawn`, never `fork`: this runs inside a multi-threaded pytest-xdist worker, where fork can deadlock. Every
    stripe parses from an empty memo in its own process, so nothing persisted or inherited can stand in for a parse;
    a failing stripe re-raises here and the fixture fails (both checks stay unverified)."""
    import multiprocessing
    from concurrent.futures import ProcessPoolExecutor

    stripes = [cards[i::workers * STRIPES_PER_WORKER] for i in range(workers * STRIPES_PER_WORKER)]
    seen, memo = set(), {}
    with ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context("spawn")) as pool:
        for stripe_seen, stripe_memo in pool.map(_observe_stripe, [s for s in stripes if s]):
            seen |= stripe_seen
            memo.update(stripe_memo)
    return seen, memo


def _intern_verdicts(memo: dict) -> dict:
    """Unpickling a memo entry yields an equal but distinct coverage string, and callers compare it with `is`
    (`result.coverage is UNMODELED`): a test that met a transported entry failed on identity alone."""
    for result in memo.values():
        result.coverage = sys.intern(result.coverage)
    return memo


def observe_card_pool(cards: Iterable[Card], workers: int = 1) -> FullCacheParse:
    cards = tuple(cards)
    seen, fresh_memo = _observe_serial(cards) if workers <= 1 else _observe_parallel(cards, workers)
    # Only publish a completed pass. An exception leaves the original memo intact.
    gate._PARSE_CACHE.update(_intern_verdicts(fresh_memo))
    return FullCacheParse(cards, frozenset(seen))


#: Seconds between looks at the shared directory while another xdist worker is still parsing.
SHARED_PARSE_POLL_SECONDS = 0.5
_RESULT, _CLAIM, _FAILED = "observed_parse.pkl", "observed_parse.claim", "observed_parse.failed"


def observe_card_pool_shared(cards: Iterable[Card], workers: int, shared_dir: Path) -> FullCacheParse:
    """`observe_card_pool`, performed once per xdist run and handed to every worker (ENG-79).

    `shared_dir` must belong to this run alone (the xdist base temp root): the first worker to claim it parses the
    pool cold and publishes its observation there, the others wait and load it. That is one fresh, observed parse
    of this session, shared; nothing from an earlier run is ever read. A failed parse leaves a marker so every
    worker's fixture fails (both checks stay unverified) instead of waiting or re-parsing."""
    cards = tuple(cards)
    result, claim, failed = shared_dir / _RESULT, shared_dir / _CLAIM, shared_dir / _FAILED
    try:
        os.close(os.open(claim, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
    except FileExistsError:
        while not result.exists():
            if failed.exists():
                raise RuntimeError(f"the shared observed pool parse failed in another worker: {failed.read_text()}")
            time.sleep(SHARED_PARSE_POLL_SECONDS)
        with result.open("rb") as handle:
            seen, memo = pickle.load(handle)
        gate._PARSE_CACHE.update(_intern_verdicts(memo))
        return FullCacheParse(cards, frozenset(seen))
    try:
        parse = observe_card_pool(cards, workers=workers)
        # The memo this pass warmed is exactly what the other workers need; publish atomically.
        partial = result.with_suffix(".tmp")
        with partial.open("wb") as handle:
            pickle.dump((set(parse.clauses), dict(gate._PARSE_CACHE)), handle, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(partial, result)
        return parse
    except BaseException as error:
        failed.write_text(repr(error))
        raise
