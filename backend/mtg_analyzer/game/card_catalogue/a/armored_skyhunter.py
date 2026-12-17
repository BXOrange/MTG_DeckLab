from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _armored_skyhunter() -> list[AbilitySpec]:
    """Flying
    Whenever this creature attacks, look at the top six cards of your
    library. You may put an Aura or Equipment card from among them onto
    the battlefield. If an Equipment is put onto the battlefield this
    way, you may attach it to a creature you control. Put the rest of
    those cards on the bottom of your library in a random order.

    BUG-109: the look at six, the "may put" (declinable) and the bottom of the library in a random order are
    `inspect_top_choose`. Simplified: the "you may attach it to a creature you control" follow-up for an Equipment
    is not modeled, so the Equipment enters unattached.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("inspect_top_choose", {
                "count": 6, "criteria": {"type": ["Aura", "Equipment"]}, "action": "library_to_battlefield",
                "optional": True, "rest_destination": "library_bottom_random",
            })],
            trigger={"event": EventType.ATTACKS, "condition": {"subject": "self"}},
        ),
    ]


register("Armored Skyhunter", _armored_skyhunter)
