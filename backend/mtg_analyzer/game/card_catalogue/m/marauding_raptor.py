from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "this creature deals 2 damage to it".
_DAMAGE = 2
#: "this creature gets +2/+0 until end of turn".
_POWER_BONUS = 2


def _marauding_raptor() -> list[AbilitySpec]:
    """Creature spells you cast cost {1} less to cast.
    Whenever another creature you control enters, this creature deals 2 damage to it. If a Dinosaur is dealt damage this way,
    this creature gets +2/+0 until end of turn.

    PAR-353: the discount is the parser's claimed `cost_reduction`. The trigger is a group ENTERS_BATTLEFIELD head over two
    effects: `damage` to the entering creature (the new ``recipient_subject: trigger_subject_object``, the object sibling of
    ``trigger_subject_controller``, RULE 120.3) and a self `pump` gated on that creature being a Dinosaur that was actually
    dealt damage (RULE 120.3: prevented damage deals none, so nothing is marked on it, `was_dealt_damage_this_turn`; the
    creature just entered, so nothing else could have damaged it yet)."""
    return [
        AbilitySpec(
            "static",
            [EffectSpec("cost_reduction", {"spell_filter": {"card_type": "creature"}, "increase": False, "generic": 1})],
            raw_text="creature spells you cast cost {1} less to cast.",
        ),
        AbilitySpec(
            "triggered",
            [
                EffectSpec("damage", {"amount": _DAMAGE, "recipient_subject": "trigger_subject_object"}),
                EffectSpec("pump", {"power": _POWER_BONUS, "toughness": 0}, condition={"kind": "all", "conditions": [
                    {"kind": "is_subtype", "subtype": "Dinosaur", "of": "trigger_subject"},
                    {"kind": "was_dealt_damage_this_turn", "of": "trigger_subject"},
                ]}),
            ],
            trigger={"event": EventType.ENTERS_BATTLEFIELD,
                     "condition": {"subject": "group", "controller": "you", "other": True, "type": "creature"}},
        ),
    ]


register("Marauding Raptor", _marauding_raptor)
