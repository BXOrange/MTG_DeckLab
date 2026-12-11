from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _primevals_glorious_rebirth() -> list[AbilitySpec]:
    """(You may cast a legendary sorcery only if you control a legendary creature or planeswalker.)
    Return all legendary permanent cards from your graveyard to the battlefield.

    RULE 701.3 / 400.7: the Living Death family's mass `return_from_graveyard` (``players="you"``, no target) over
    permanent cards, narrowed by the ``legendary`` supertype filter (RULE 205.4). The legendary-sorcery casting
    restriction (RULE 205.4d) is the engine's own type-line check, not part of the spell's effect.
    """
    return [
        AbilitySpec(
            "spell_effect",
            [EffectSpec("return_from_graveyard", {
                "players": "you", "target_kind": "graveyard_permanent", "destination": "battlefield",
                "creature_filter": {"legendary": True},
            })],
        ),
    ]


register("Primevals' Glorious Rebirth", _primevals_glorious_rebirth)
