from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _venser_shaper_savant() -> list[AbilitySpec]:
    """Flash
    When Venser enters, return target spell or permanent to its owner's hand.

    Flash is the printed keyword. The bounce is Unsubstantiate's `return_to_hand` with ``spell_or_permanent``
    (RULE 701.6a-style move of a spell off the stack, falling back to the battlefield bounce) over the
    ``spell_or_permanent`` target union.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("return_to_hand", {"target_kind": "spell_or_permanent", "spell_or_permanent": True})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}},
        ),
    ]


register("Venser, Shaper Savant", _venser_shaper_savant)
