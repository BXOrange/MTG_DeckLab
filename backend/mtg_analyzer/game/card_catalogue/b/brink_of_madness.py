from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


#: RULE 603.4 intervening-if, rechecked as the ability resolves; the two instructions are independent (official ruling
#: 2010-06-15: the opponent discards even if Brink of Madness can't be sacrificed).
_EMPTY_HAND = {"kind": "cards_in_hand_at_most", "amount": 0}


def _brink_of_madness() -> list[AbilitySpec]:
    """At the beginning of your upkeep, if you have no cards in hand, sacrifice this enchantment and target opponent discards their hand.

    PAR-342. RULE 603.4 intervening-if: the trigger is on your upkeep only while your hand is empty (checked on
    trigger and again on resolution). It sacrifices itself and makes the targeted opponent discard their whole hand.
    """
    return [
        AbilitySpec("triggered", [
            EffectSpec("sacrifice_self", {}, condition=_EMPTY_HAND),
            EffectSpec("discard", {"whole_hand": True, "target_kind": "opponent"}, condition=_EMPTY_HAND),
        ], trigger={"event": EventType.STEP_BEGIN, "filter": {"step": "upkeep"}, "phase_relation": "you",
                    "active_if": {"kind": "cards_in_hand_at_most", "amount": 0}}),
    ]


register('Brink of Madness', _brink_of_madness)
