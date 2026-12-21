from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _mirran_safehouse() -> list[AbilitySpec]:
    """As long as this artifact is on the battlefield, it has all activated abilities of all land cards in all graveyards.

    PAR-342. Like Trazyn the Infinite with the donor selector widened to every player's graveyard; a basic land's
    intrinsic mana ability (RULE 305.6) is borrowed too, as the official ruling says.
    """
    return [AbilitySpec("static", [EffectSpec("grant_borrowed_activated_ability", {
        "affects": "self", "source_mode": "group", "creature_only": False,
        "source_affects": {"zone": "graveyard", "of": "any", "filter": {"card_type": "land"}},
    })])]


register("Mirran Safehouse", _mirran_safehouse)
