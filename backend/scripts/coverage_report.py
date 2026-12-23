#!/usr/bin/env python3
"""Measure card-modeling coverage over the whole cache and rank the backlog.

Reference: docs/concepts/09_ORACLE_EFFECT_PARSER.md ("THE PROCESSING LIST"),
and the plan (Phase 0b/0d). Replaces the old ad-hoc REPL ritual with one
reproducible command that also *persists* results to the engineering DB
(`services/coverage_db.py`), so a re-run only re-parses cards whose content
signature changed — the deterministic pipeline gets cheaper each time and no
LLM is involved at any step.

"Covered" here means the card actually *behaves*: the oracle parser returned
MODELED, **or** the card is hand-registered in `game/card_catalogue`
(AUTHORED). The processing-list ranking counts only *uncovered* cards' unclaimed
clauses, template-abstracted — that ranking is the build order for the next
handlers.

Usage (from backend/, venv active):
  python scripts/coverage_report.py [--top N] [--limit N] [--json OUT] [--no-db]

Popularity (PAR-335): the report also prints how the covered and the open cards
fall into EDHREC rank buckets (top 500 / 1,000 / 2,000 / 5,000 / rest /
unranked; ranks read offline from the raw store, weights in `popularity.py`)
and adds a `rank_buckets` object to the `--json` output.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import behaviour_evidence, popularity  # noqa: E402  (backend/scripts; EDHREC rank buckets and weights)
from mtg_analyzer.game.card_registry import card_coverage, is_authored_card  # noqa: E402
from mtg_analyzer.parser.oracle import NEVER_SUPPORTED, abstract_clause, parse_oracle  # noqa: E402
from mtg_analyzer.services.card_database import CardDatabase, DEFAULT_DB_PATH  # noqa: E402
from mtg_analyzer.services import coverage_db as cov  # noqa: E402
from mtg_analyzer.services.raw_card_store import RawCardStore  # noqa: E402
from scripts.parallel_pool import JOBS_ENV, ordered_map  # noqa: E402  (PAR-355: forked, order-preserving parse)


def _parse_card(card):
    """The ledger fields of one card the ledger has no fresh row for: (coverage, is_covered, unclaimed, source,
    evidence hash or None).

    PAR-355: the evidence hash of a covered card is derived here, in the worker that just parsed it, so the
    parser's per-process parse cache answers the spec derivation instead of the report parsing the card again."""
    authored = is_authored_card(card)
    result = card_coverage(card)  # BUG-86: every half the engine binds
    source = "authored" if authored else "parser"
    if result.coverage == NEVER_SUPPORTED:
        coverage = cov.NEVER_SUPPORTED
    else:
        coverage = cov.MODELED if result.modeled else cov.UNMODELED
    is_covered = authored or result.modeled
    chash = cov.evidence_hash(card) if is_covered and coverage != cov.NEVER_SUPPORTED else None
    return coverage, is_covered, ([] if is_covered else list(result.unclaimed)), source, chash


def measure(cards, cov_db, use_ledger=True, status=None, jobs=None, evidence_hashes=None):
    """Return (total, covered, never_supported, template_counter). Reuses ledger rows when fresh.

    `status`, when a dict, is filled with card name -> "covered" / "open" /
    "never_supported" for the popularity bucket report (PAR-335).

    The cards without a fresh ledger row are parsed by `jobs` forked workers (PAR-355); the ledger is read and
    written by this process only, in card order, so the result and the ledger are the same as a serial run.

    `evidence_hashes`, when a dict, is filled with card name -> (card, evidence hash) for the covered cards parsed
    here (the last card of a name wins)."""
    total = covered = never_supported = 0
    template_cards: Counter[str] = Counter()
    reused = parsed = 0

    hashes = [cov.content_hash(card) for card in cards]
    rows = [cov_db.get(chash) if (cov_db and use_ledger) else None for chash in hashes]
    misses = [card for card, row in zip(cards, rows) if row is None]
    fresh = iter(ordered_map(_parse_card, misses, jobs))

    for card, chash, row in zip(cards, hashes, rows):
        # RULE 123.2: Sticker Sheets are inserts, not cards. Keep their
        # NEVER_SUPPORTED ledger rows/count, but exclude them from coverage's
        # card denominator (ordinary cards mentioning stickers still count).
        if (getattr(card, "type_line", "") or "").strip().casefold() != "stickers":
            total += 1

        if row is not None:
            reused += 1
            is_covered, unclaimed, coverage = row.covered, row.unclaimed, row.coverage
        else:
            parsed += 1
            coverage, is_covered, unclaimed, source, ehash = next(fresh)
            if evidence_hashes is not None and ehash is not None:
                evidence_hashes[getattr(card, "name", "") or ""] = (card, ehash)
            if cov_db:
                cov_db.upsert(chash, getattr(card, "name", "") or "",
                              coverage, source, unclaimed)

        if coverage == cov.NEVER_SUPPORTED:
            never_supported += 1
            if status is not None:
                status[getattr(card, "name", "") or ""] = "never_supported"
        elif is_covered:
            covered += 1
            if status is not None:
                status[getattr(card, "name", "") or ""] = "covered"
        else:
            if status is not None:
                status[getattr(card, "name", "") or ""] = "open"
            # count each template once per card (dedup) — cards, not clauses
            for template in {abstract_clause(c) for c in unclaimed if c.strip()}:
                template_cards[template] += 1

    return total, covered, never_supported, template_cards, reused, parsed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--top", type=int, default=40, help="how many backlog templates to print")
    parser.add_argument("--limit", type=int, default=None, help="measure only the first N cards (quick test)")
    parser.add_argument("--card-db", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument("--coverage-db", type=Path, default=cov.DEFAULT_COVERAGE_DB_PATH)
    parser.add_argument("--json", type=Path, default=None, help="also write the full report as JSON here")
    parser.add_argument("--jobs", type=int, default=None,
                        help="parse workers (default: every CPU; 1 = serial; PAR-355)")
    parser.add_argument("--no-db", action="store_true", help="don't read/write the engineering ledger")
    parser.add_argument(
        "--commander-legal-only", action="store_true",
        help="also filter the card list down to Commander-legal names "
             "(legalities.commander == legal/restricted, per the persistent "
             "RawCardStore) and print a separate 'Commander-legal coverage' line",
    )
    parser.add_argument(
        "--evidence", action="store_true",
        help="bind every covered card (and castable back half) on a real GameObject and record the `bound` "
             "evidence level in the ledger (about 0.3 ms per card); without it the histogram only reads "
             "the levels already recorded",
    )
    args = parser.parse_args()
    if args.jobs is not None:
        os.environ[JOBS_ENV] = str(args.jobs)

    cards = CardDatabase(args.card_db).list_cards()
    if args.limit is not None:
        cards = cards[: args.limit]

    if args.commander_legal_only:
        with RawCardStore() as raw_store:
            legal_names = cov.commander_legal_names(raw_store)
        cards = [card for card in cards if getattr(card, "name", None) in legal_names]

    cov_db = None if args.no_db else cov.CoverageDatabase(args.coverage_db)
    status: dict[str, str] = {}
    fresh_hashes: dict[str, tuple] = {}
    total, covered, never_supported, template_cards, reused, parsed = measure(
        cards, cov_db, status=status, evidence_hashes=fresh_hashes)
    ranks = popularity.load_ranks()
    by_name = {getattr(card, "name", "") or "": card for card in cards}
    covered_names = [name for name, state in status.items() if state == "covered"]
    # `evidence_hash` re-derives each card's specs (a parse); the parse caches live in the forked workers of
    # `measure`, so the hashes are computed the same forked, order-preserving way (PAR-355).
    # The cards parsed by `measure` already carry theirs; only ledger-reused cards are hashed here.
    fresh = {name: ehash for name, (card, ehash) in fresh_hashes.items() if by_name.get(name) is card}
    stale = [name for name in covered_names if name not in fresh]
    stale_hashes = dict(zip(stale, ordered_map(cov.evidence_hash, [by_name[name] for name in stale])))
    evidence_hashes = [fresh[name] if name in fresh else stale_hashes[name] for name in covered_names]
    evidence, bind_failures = behaviour_evidence.measure_evidence(
        ((name, chash, by_name[name]) for name, chash in zip(covered_names, evidence_hashes)),
        cov_db, run_bound=args.evidence)
    evidence_buckets = {level: dict(popularity.bucket_histogram(
        [name for name, (got, _) in evidence.items() if got == level], ranks))
        for level in cov.EVIDENCE_LEVELS}
    rank_buckets = {kind: dict(popularity.bucket_histogram(
        [name for name, state in status.items() if state == kind], ranks))
        for kind in ("covered", "open", "never_supported")}

    ranked = sorted(template_cards.items(), key=lambda kv: (-kv[1], kv[0]))
    handled = cov_db.handled_templates() if cov_db else {}
    fraction = (covered / total) if total else 1.0

    if cov_db and total:  # an empty (wiped) card cache must not write a 0/0 snapshot
        cov_db.record_snapshot(
            total, covered, ranked[: args.top],
            scope="commander" if args.commander_legal_only else "cache",
        )

    scope = "Commander-legal coverage" if args.commander_legal_only else "Coverage"
    print(f"\n{scope}: {covered}/{total} = {fraction:.1%} covered "
          f"(reused {reused} from ledger, parsed {parsed}, "
          f"{never_supported} permanently unsupported)")
    print(f"PARSER_VERSION={cov.PARSER_VERSION}  card_db={args.card_db}")
    print("\nEDHREC rank buckets (cards; covered share per bucket):")
    print(f"  {'bucket':<10s}{'covered':>9s}{'open':>9s}{'never':>9s}{'covered %':>11s}")
    for label in popularity.BUCKET_LABELS:
        done, todo, never = (rank_buckets[k][label] for k in ("covered", "open", "never_supported"))
        share = done / (done + todo) if done + todo else 1.0
        print(f"  {label:<10s}{done:>9d}{todo:>9d}{never:>9d}{share:>11.1%}")
    print("\nBehaviour evidence (covered cards; bound = bind_from_catalogue ran, executed = smoke tier):")
    print(f"  {'bucket':<10s}" + "".join(f"{level:>10s}" for level in cov.EVIDENCE_LEVELS))
    for label in popularity.BUCKET_LABELS:
        print(f"  {label:<10s}" + "".join(f"{evidence_buckets[level][label]:>10d}" for level in cov.EVIDENCE_LEVELS))
    evidence_totals = {level: sum(1 for got, _ in evidence.values() if got == level) for level in cov.EVIDENCE_LEVELS}
    print(f"  {'all':<10s}" + "".join(f"{evidence_totals[level]:>10d}" for level in cov.EVIDENCE_LEVELS))
    if bind_failures:
        print(f"\nBind failures ({sum(bind_failures.values())} cards, by category):")
        for category, n in bind_failures.most_common():
            print(f"  {n:5d}  {category}")
    print(f"\nTop {args.top} backlog templates (cards blocked → template):")
    for template, n in ranked[: args.top]:
        mark = " [handled?]" if template in handled else ""
        print(f"  {n:5d}  {template}{mark}")

    if args.json:
        args.json.write_text(json.dumps({
            "total": total, "covered": covered, "never_supported": never_supported,
            "fraction": fraction, "reused": reused, "parsed": parsed, "rank_buckets": rank_buckets,
            "evidence": {"levels": evidence_totals, "rank_buckets": evidence_buckets,
                         "bind_failures": dict(bind_failures.most_common())},
            "backlog": [{"template": t, "cards": n} for t, n in ranked],
        }, indent=2), encoding="utf-8")
        print(f"\nWrote JSON report to {args.json}")

    if cov_db:
        cov_db.close()


if __name__ == "__main__":
    main()
