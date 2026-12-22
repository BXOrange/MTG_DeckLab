from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _moon_girl_and_devil_dinosaur() -> list[AbilitySpec]:
    """Whenever you draw your second card each turn, until end of turn, Moon Girl and Devil Dinosaur's base power and
    toughness become 6/6 and they gain trample.
    Whenever an artifact you control enters, draw a card. This ability triggers only once each turn.

    PAR-342. The first trigger is the second-draw-each-turn head (RULE 121.2) over a self `grant_until`: a layer-7b
    `pt_set` 6/6 and a trample grant, both until end of turn. The second is an artifact-you-control enters trigger drawing
    one card, limited to once each turn (RULE 603.2e).
    """
    return [
        AbilitySpec("triggered", [
            EffectSpec("grant_until", {
                "self_subject": True, "target_kind": None, "duration": "end_of_turn",
                "static": {"type": "pt_set", "params": {"power": 6, "toughness": 6}}}),
            EffectSpec("pump", {"power": 0, "toughness": 0, "keywords": ["trample"], "target_kind": None}),
        ], trigger={"event": EventType.DRAW, "condition": {"subject": "you"}, "is_nth_draw_this_turn": 2}),
        AbilitySpec("triggered", [EffectSpec("draw", {"count": 1})],
                    trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {
                        "subject": "group", "controller": "you", "other": False, "type": "artifact"}, "limit": True}),
    ]


register("Moon Girl and Devil Dinosaur", _moon_girl_and_devil_dinosaur)
