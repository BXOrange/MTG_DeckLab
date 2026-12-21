from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _rabid_attack() -> list[AbilitySpec]:
    """Until end of turn, any number of target creatures you control each get +1/+0 and gain "When this creature dies, draw a card."

    PAR-342. RULE 115.1a "any number of target": a `pump` +1/+0 with ``any_number`` over creatures you control, then a
    `grant_until` on those same targets (``previous_subject``) lending the dies-draw triggered ability until end of
    turn (RULE 611.2: the grant ends at cleanup; a creature that dies this turn still draws).
    """
    return [
        AbilitySpec("spell_effect", [
            EffectSpec("pump", {"power": 1, "toughness": 0, "any_number": True, "target_kind": "creature_you_control"}),
            EffectSpec("grant_until", {
                "previous_subject": True, "duration": "end_of_turn",
                "static": {"type": "grant_triggered_ability", "params": {
                    "trigger_event": "DIES", "grant_effects": [{"type": "draw", "params": {"count": 1}}],
                    "optional": False, "affects": "self"}}}),
        ]),
    ]


register('Rabid Attack', _rabid_attack)
