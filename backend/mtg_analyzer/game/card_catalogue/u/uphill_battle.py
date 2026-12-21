from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _uphill_battle() -> list[AbilitySpec]:
    """Creatures played by your opponents enter tapped.

    RULE 614.1c: a board-wide `enters_tapped_static` over creatures under an opponent's control. ``played_only``
    keeps tokens out of it: a token is created, never "played" (RULE 111.1), so it still enters untapped.
    """
    return [
        AbilitySpec("static", [EffectSpec("enters_tapped_static", {
            "played_only": True,
            "affects": {"zone": "battlefield", "of": "opponents", "filter": {"card_type": "creature"}},
        })]),
    ]


register("Uphill Battle", _uphill_battle)
