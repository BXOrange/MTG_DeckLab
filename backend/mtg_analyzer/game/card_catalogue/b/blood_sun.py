from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _blood_sun() -> list[AbilitySpec]:
    """When this enchantment enters, draw a card.
    All lands lose all abilities except mana abilities.

    MEC-197. The draw is the parser's own claim. The static is the layer-6 `remove_all_abilities` (RULE 613.1f) with
    ``except_mana_abilities`` (RULE 605.1a): printed, intrinsic (RULE 305.6) and earlier-granted mana abilities stay,
    every other ability goes -- fetchland sacrifice, Urza's Saga's chapters, "enters tapped" and other ETB text. A
    land that gains an ability after Blood Sun entered keeps it, because only abilities that exist at this effect's
    timestamp are removed (RULE 613.7).
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("draw", {"count": 1})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}},
            raw_text="when ~ enters, draw a card.",
        ),
        AbilitySpec("static", [EffectSpec("remove_all_abilities", {
            "affects": {"zone": "battlefield", "of": "any", "filter": {"card_type": "land"}},
            "except_mana_abilities": True,
        })], raw_text="all lands lose all abilities except mana abilities."),
    ]


register("Blood Sun", _blood_sun)
