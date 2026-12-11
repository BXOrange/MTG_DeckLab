from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _toph_hardheaded_teacher() -> list[AbilitySpec]:
    """When Toph enters, you may discard a card. If you do, return target instant or sorcery card from your graveyard to your hand.
    Whenever you cast a spell, earthbend 1. If that spell is a Lesson, put an additional +1/+1 counter on that land.

    The ETB is the parser's own claim. The cast trigger is `earthbend` (RULE 701.66) then, only when the cast spell is a
    Lesson (``trigger_event_object`` reads the SPELL_CAST event's subtypes), an ``add_counters`` on the bent land
    (``previous_subject``, the pronoun idiom): a second placement, matching "an additional +1/+1 counter".
    """
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("pay_cost_then", {"cost": "discard a card", "effects": [{"type": "return_from_graveyard", "params": {"target_kind": {"pools": [{"object": "card", "zone": "graveyard", "scope": "you", "targetable": False, "honours": ["color", "mana_value", "creature_filter", "subtype", "exclude_legendary"], "terms": [{"types": ["instant", "sorcery"]}]}]}, "destination": "hand"}}]})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}},
        ),
        AbilitySpec(
            "triggered",
            [
                EffectSpec("earthbend", {"amount": 1}),
                EffectSpec("add_counters", {"count": 1, "kind": "+1/+1", "previous_subject": True},
                           condition={"kind": "trigger_event_object", "subtype": "lesson"}),
            ],
            trigger={"event": EventType.SPELL_CAST, "condition": {"subject": "you"}},
        ),
    ]


register("Toph, Hardheaded Teacher", _toph_hardheaded_teacher)
