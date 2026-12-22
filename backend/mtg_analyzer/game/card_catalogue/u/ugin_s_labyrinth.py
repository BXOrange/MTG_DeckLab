from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "a colorless card with mana value 7 or greater" (Imprint).
IMPRINT_MINIMUM_MANA_VALUE = 7


def _ugin_s_labyrinth() -> list[AbilitySpec]:
    """Imprint -- When this land enters, you may exile a colorless card with mana value 7 or greater from your hand.
    {T}: Add {C}. If a card is exiled with this land, add {C}{C} instead.
    {T}: Return the exiled card to its owner's hand.

    -- PAR-353. The enter trigger is Chrome Mox's `imprint` (a resolve-time "you may" pick from the controller's hand,
    RULE 607.2a link to this land) with two filters added to the effect: ``min_mana_value`` and ``colorless_only``
    (RULE 202.3 / 105.2c). The mana ability ("add {C}{C} instead" while a card is linked) and the return line
    (`return_linked_exile`, to the card's owner's hand, RULE 400.3) are the parser's own claims.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("imprint", {"min_mana_value": IMPRINT_MINIMUM_MANA_VALUE, "colorless_only": True})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}},
            raw_text="when ~ enters, you may exile a colorless card with mana value 7 or greater from your hand.",
        ),
        AbilitySpec(
            "activated",
            [EffectSpec("return_linked_exile", {"destination": "hand"})],
            cost={"text": "{t}"},
            raw_text="{t}: return the exiled card to its owner's hand.",
        ),
    ]


register("Ugin's Labyrinth", _ugin_s_labyrinth)
