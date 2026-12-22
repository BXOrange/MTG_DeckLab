from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "it produces three times as much of that mana".
_MANA_MULTIPLIER = 3


def _virtue_of_strength() -> list[AbilitySpec]:
    """If you tap a basic land for mana, it produces three times as much of that mana instead.

    Adventure — Garenbrig Growth {G}: Return target creature or land card from your graveyard to your hand.

    PAR-353: Nyxbloom Ancient's `mana_multiplier` static narrowed by ``basic_lands_only``
    (`continuous.mana_production_multiplier_for` takes the tapped permanent, RULE 605.1 / 614.1: a replacement of the
    tapped land's own mana, so nonbasic lands and non-land permanents are unaffected). The Adventure half is the parser's
    own claimed spell (`castable_back_half`)."""
    return [
        AbilitySpec(
            "static",
            [EffectSpec("mana_multiplier", {"multiplier": _MANA_MULTIPLIER, "basic_lands_only": True})],
        ),
    ]


register("Virtue of Strength", _virtue_of_strength)
register("Virtue of Strength // Garenbrig Growth", _virtue_of_strength)
