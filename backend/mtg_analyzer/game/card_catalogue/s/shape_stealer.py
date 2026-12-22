from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _shape_stealer() -> list[AbilitySpec]:
    """Whenever this creature blocks or becomes blocked by a creature, this creature's base power and toughness become
    equal to that creature's power and toughness until end of turn.

    PAR-342. "Blocks" is this creature's own BLOCKS event and "becomes blocked by" the per-blocker BECOMES_BLOCKED_BY event
    (RULE 509.3c-d: one trigger per creature on the other side). `trigger_related_referent` makes the other creature
    "that creature"; its power and toughness are measured as the ability resolves (official ruling) and set as a
    layer-7b `pt_set` on this creature (RULE 613.4b), later changes to the other creature not following (RULE 611.2c).
    """
    body = EffectSpec("trigger_related_referent", {"related_filter": {}, "effects": [
        {"type": "bind", "params": {
            "name": "becomes_p",
            "amount": {"kind": "characteristic", "characteristic": "power", "of": "previous_subject"},
            "effects": [{"type": "bind", "params": {
                "name": "becomes_t",
                "amount": {"kind": "characteristic", "characteristic": "toughness", "of": "previous_subject"},
                "effects": [{"type": "grant_until", "params": {
                    "self_subject": True, "target_kind": None, "duration": "end_of_turn",
                    "static": {"type": "pt_set", "params": {"power": "$becomes_p", "toughness": "$becomes_t"}}}}],
            }}],
        }},
    ]})
    return [
        AbilitySpec("triggered", [EffectSpec(body.type, dict(body.params))],
                    trigger={"event": event, "condition": {"subject": "self"}})
        for event in (EventType.BLOCKS, EventType.BECOMES_BLOCKED_BY)
    ]


register("Shape Stealer", _shape_stealer)
