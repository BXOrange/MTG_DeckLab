"""One fresh, observed parse of the card pool for independent full-cache checks.

No disk memo or test verdicts are reused. Public parse_oracle still returns
fresh specs; only its private memo is warmed by this session's observed pass.
"""

from dataclasses import dataclass
from collections.abc import Iterable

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


def observe_card_pool(cards: Iterable[Card], workers: int = 1) -> FullCacheParse:
    cards = tuple(cards)
    seen, fresh_memo = _observe_serial(cards) if workers <= 1 else _observe_parallel(cards, workers)
    # Only publish a completed pass. An exception leaves the original memo intact.
    gate._PARSE_CACHE.update(fresh_memo)
    return FullCacheParse(cards, frozenset(seen))
