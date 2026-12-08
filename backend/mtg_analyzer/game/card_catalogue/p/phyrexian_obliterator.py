from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _phyrexian_obliterator() -> list[AbilitySpec]:
    """Trample
    Whenever a source deals damage to this creature, that source's controller sacrifices that many permanents of their choice.

    Trample is the printed keyword. The trigger is Archfiend of Spite's `DAMAGE`-to-self head without its opponent
    filter (any source); the damage dealt is bound once from the event (RULE 608.2h: the amount is the event's, not
    re-read), and the source's controller (``damage_source_controller`` operand) sacrifices that many permanents.
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("bind", {
                "name": "n", "amount": {"kind": "trigger_event", "field": "amount"},
                "effects": [{"type": "sacrifice", "params": {
                    "count": "$n", "what": "permanent",
                    "player": {"of": "damage_source_controller", "as": "controller"},
                }}],
            })],
            trigger={"event": "DAMAGE", "condition": {"subject": "self", "recipient": True}},
        ),
    ]


register("Phyrexian Obliterator", _phyrexian_obliterator)
