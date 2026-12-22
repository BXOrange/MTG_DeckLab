from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "they mill twice that many cards instead".
_MILL_MULTIPLIER = 2


def _bruvac_the_grandiloquent() -> list[AbilitySpec]:
    """If an opponent would mill one or more cards, they mill twice that many cards instead.

    PAR-353 batch 1. The Water Crystal's `mill_replacement` (``WOULD_MILL``, RULE 614.1 / 701.13) with the new
    ``multiplier`` param instead of ``plus``: the milled count is multiplied before the mill happens, for opponents
    of Bruvac's controller only. Two Bruvacs multiply in turn (RULE 616.1).
    """
    return [
        AbilitySpec("replacement", [EffectSpec("mill_replacement", {"multiplier": _MILL_MULTIPLIER, "scope": "opponents"})]),
    ]


register("Bruvac the Grandiloquent", _bruvac_the_grandiloquent)
