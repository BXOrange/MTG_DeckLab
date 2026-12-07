"""Popularity (EDHREC rank) weighting shared by the planning tools (PAR-335).

Offline only: ranks come from the persistent `RawCardStore` (`edhrec_rank` of
the raw Scryfall record), never from a fetch. Used by `coverage_report.py`,
`commander_tail_report.py`, `find_fragments.py --axes` and `parser_probe.py`
(`rank`, `blocked`), so every planning number is read the same way.

Weight formula (`rank_weight`)
  Each card carries the weight of its rank bucket; a package's value is the
  SUM of the weights of the cards it would fully unlock (a "weighted
  whole-card unlock"); divide by effort for the ranking.

      top 500    32      rank   1 .. 500
      top 1,000  16      rank 501 .. 1,000
      top 2,000   8      rank 1,001 .. 2,000
      top 5,000   4      rank 2,001 .. 5,000
      rest        1      rank > 5,000
      unranked    0.5    no `edhrec_rank` (never played in Commander, so the
                         lowest weight; still positive so a package of only
                         unranked cards keeps a defined, last place)

  Why buckets, not a smooth curve: the buckets are the project's decision
  thresholds (a family ticket closes once its top-5,000 cards are done), so
  the weight steps exactly where the policy steps. Each step halves the value
  of a card, which tracks the roughly Zipf-shaped drop of deck inclusion with
  rank: 32 cards beyond rank 5,000 are worth one top-500 staple, and a
  cluster of 20 unranked cards (10) loses against three top-1,000 staples
  (48), which is the behavior the priority directive asks for.

Bucket report: `bucket_histogram` / `format_histogram` count cards per bucket
(top 500 / 1,000 / 2,000 / 5,000 / rest / unranked) and add the weighted sum.
"""

from __future__ import annotations

from collections import Counter
from typing import Iterable, Mapping

#: Upper rank bound (inclusive) of each ranked bucket, in order, with its
#: label and weight. The thresholds are the ones the BACKLOG completeness
#: rule and PAR-336 use; the weights are explained in the module docstring.
RANK_BUCKETS: tuple[tuple[int, str, float], ...] = (
    (500, "top 500", 32.0),
    (1000, "top 1,000", 16.0),
    (2000, "top 2,000", 8.0),
    (5000, "top 5,000", 4.0),
)
#: Label and weight for a ranked card beyond the last bucket bound.
REST_LABEL, REST_WEIGHT = "rest", 1.0
#: Label and weight for a card without an `edhrec_rank`: the lowest weight.
UNRANKED_LABEL, UNRANKED_WEIGHT = "unranked", 0.5

#: Report order of the buckets (best first).
BUCKET_LABELS: tuple[str, ...] = (*(label for _, label, _ in RANK_BUCKETS), REST_LABEL, UNRANKED_LABEL)

#: EDHREC rank of a Scryfall record; `None` when absent or not a positive int.
Ranks = Mapping[str, int]


def _rank_of(raw: dict) -> int | None:
    rank = raw.get("edhrec_rank")
    return rank if isinstance(rank, int) and not isinstance(rank, bool) and rank > 0 else None


def ranks_from_raw(raw_cards: Iterable[dict]) -> dict[str, int]:
    """Map card name -> EDHREC rank from raw Scryfall records.

    A double-faced / split card is reachable under its full name and under
    each face name, because the card cache and the parser use either form.
    Duplicate names keep the best (lowest) rank.
    """
    ranks: dict[str, int] = {}
    for raw in raw_cards:
        rank = _rank_of(raw)
        name = raw.get("name") or ""
        if rank is None or not name:
            continue
        for key in {name, *(part.strip() for part in name.split("//"))}:
            if key and rank < ranks.get(key, rank + 1):
                ranks[key] = rank
    return ranks


def load_ranks(store=None) -> dict[str, int]:
    """Name -> EDHREC rank from the persistent raw store (offline, read-only).

    `store` is a `RawCardStore` (or anything with `iter_raw()`); by default the
    production store is opened read-only and closed again. A missing or empty
    store gives an empty map: every card is then unranked, nothing crashes.
    """
    if store is not None:
        return ranks_from_raw(store.iter_raw())
    try:
        from mtg_analyzer.services.raw_card_store import RawCardStore
        with RawCardStore() as opened:
            return ranks_from_raw(opened.iter_raw())
    except Exception:  # a planning report must not die on an unreadable store
        return {}


def bucket_of(rank: int | None) -> str:
    """The bucket label of a rank (`None` = unranked)."""
    if rank is None:
        return UNRANKED_LABEL
    for bound, label, _weight in RANK_BUCKETS:
        if rank <= bound:
            return label
    return REST_LABEL


def rank_weight(rank: int | None) -> float:
    """Popularity weight of one card by rank (see the module docstring)."""
    if rank is None:
        return UNRANKED_WEIGHT
    for bound, _label, weight in RANK_BUCKETS:
        if rank <= bound:
            return weight
    return REST_WEIGHT


def card_weight(name: str, ranks: Ranks) -> float:
    return rank_weight(ranks.get(name))


def weighted(names: Iterable[str], ranks: Ranks) -> float:
    """Sum of the weights of the distinct cards in `names`."""
    return sum(card_weight(name, ranks) for name in set(names))


def bucket_histogram(names: Iterable[str], ranks: Ranks) -> Counter:
    """Distinct cards per bucket label (every label present, possibly 0)."""
    counts: Counter = Counter({label: 0 for label in BUCKET_LABELS})
    for name in set(names):
        counts[bucket_of(ranks.get(name))] += 1
    return counts


def format_histogram(names: Iterable[str], ranks: Ranks) -> str:
    """One line: `top 500 3 | top 1,000 19 | ... | unranked 1,204 | weight 1,234.5`."""
    names = list(set(names))
    counts = bucket_histogram(names, ranks)
    parts = [f"{label} {counts[label]:,}" for label in BUCKET_LABELS]
    return " | ".join(parts) + f" | weight {weighted(names, ranks):,.1f}"


def package_score(names: Iterable[str], ranks: Ranks, effort: float = 1.0) -> float:
    """Weighted whole-card unlock per effort (effort <= 0 counts as 1)."""
    return weighted(names, ranks) / (effort if effort > 0 else 1.0)
