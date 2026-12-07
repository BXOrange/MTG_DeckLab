"""Behaviour-evidence levels for the coverage ledger (ENG-74, 14_PARSER_GRAMMAR_DESIGN.md section 9 rule 6).

`MODELED` only says the parser claimed every clause. This module measures how far a claim has been *exercised*:

* `parsed`   -- the parser claimed it (the default: a covered card with no valid evidence row).
* `bound`    -- every face the engine binds went through `bind_from_catalogue` on a real `GameObject` without raising.
* `executed` -- reserved for the smoke tier (M3), which plays the card in a scenario.

The levels live in `services/coverage_db.py` (`card_evidence`); this helper only measures `bound`.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any, Iterable, Optional

from mtg_analyzer.game.binding.core import bind_from_catalogue
from mtg_analyzer.models.game.game_object import GameObject
from mtg_analyzer.parser.oracle.gate import castable_back_half
from mtg_analyzer.services import coverage_db as cov

#: Owner id of the throwaway objects the binding probe builds; never reaches a game.
PROBE_OWNER_ID = "evidence-probe"

#: Longest error message kept in a ledger `detail`, so one pathological message cannot bloat the row.
DETAIL_MAX_CHARS = 300

_QUOTED = re.compile(r"'[^']*'|\"[^\"]*\"")
_NUMBER = re.compile(r"\d+")


def bind_probe(card: Any) -> Optional[str]:
    """Bind ``card`` (and its castable back half, which the engine binds as a card of its own) on real
    `GameObject`s. ``None`` on success, else ``"<face>: <ExceptionType>: <message>"`` of the first failure."""
    faces = [("front", card)]
    back = castable_back_half(card)
    if back is not None:
        faces.append(("back", back))
    for label, face in faces:
        try:
            bind_from_catalogue(GameObject(face, PROBE_OWNER_ID))
        except Exception as exc:  # noqa: BLE001 -- any failure is the finding being recorded
            return f"{label}: {type(exc).__name__}: {exc}"[:DETAIL_MAX_CHARS]
    return None


def failure_category(detail: str) -> str:
    """Group key of a `bind_probe` failure: the face and exception type plus the message with quoted names and
    numbers abstracted, so the same defect on many cards counts once."""
    face, _, rest = detail.partition(": ")
    return f"{face}: {_NUMBER.sub('N', _QUOTED.sub('<x>', rest))}"


def measure_evidence(
    names_hashes: Iterable[tuple[str, str, Any]], cov_db: Optional["cov.CoverageDatabase"], run_bound: bool,
) -> tuple[dict[str, tuple[str, str]], Counter]:
    """Evidence level per covered card as ``{name: (level, detail)}``, plus the failure categories (a Counter).

    ``names_hashes`` yields ``(name, content_hash, card)`` for every covered card. Without ``run_bound`` the levels
    are read from the ledger (valid rows only); with it each card is bound and the row (re)written. A card whose
    ledger row is `executed` and still valid keeps it when binding succeeds (M3 owns that level); a bind failure
    always drops it to `parsed` with the error, since an unbindable card has not been executed."""
    levels: dict[str, tuple[str, str]] = {}
    failures: Counter = Counter()
    for name, chash, card in names_hashes:
        stored = cov_db.get_evidence(name, chash) if cov_db else None
        if not run_bound:
            levels[name] = stored or (cov.EVIDENCE_PARSED, "")
            continue
        error = bind_probe(card)
        if error is not None:
            result = (cov.EVIDENCE_PARSED, error)
            failures[failure_category(error)] += 1
        elif stored and stored[0] == cov.EVIDENCE_EXECUTED:
            result = stored
        else:
            result = (cov.EVIDENCE_BOUND, "")
        levels[name] = result
        if cov_db and result != stored:
            cov_db.set_evidence(name, chash, *result)
    return levels, failures
