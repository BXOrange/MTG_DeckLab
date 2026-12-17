from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _ponder() -> list[AbilitySpec]:
    """Look at the top three cards of your library, then put them back in
    any order. You may shuffle. Draw a card.

    — Ponder. `look_reorder_top` (the look-and-reorder of Sensei's Divining Top) with ``may_shuffle``: the controller
    puts the three cards back in the order they choose and is then asked whether to shuffle (BUG-109; this used to be
    `scry`, which offered a bottom option the card does not have and no shuffle). The draw waits for both.
    """
    return [
        AbilitySpec(
            "spell_effect",
            [EffectSpec("look_reorder_top", {"count": 3, "may_shuffle": True}), EffectSpec("draw", {"count": 1})],
        )
    ]


register("Ponder", _ponder)
