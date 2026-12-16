from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _serah_farron() -> list[AbilitySpec]:
    """The first legendary creature spell you cast each turn costs {2} less to
    cast.
    At the beginning of combat on your turn, if you control two or more other
    legendary creatures, you may transform Serah Farron.

    — PLAY-ALL Step 2 (SpongeBob). The transform trigger is the parser's own
    claim, reproduced. The discount is a `cost_reduction` for legendary
    creature spells (``spell_filter``), limited to the first of them each turn
    (``first_each_turn``) — Acolyte of Bahamut's shape. This registers the front
    face only; the parser claims the back face (Crystallized Serah) itself.
    """
    return [
        AbilitySpec(
            "static",
            [EffectSpec("cost_reduction", {
                "generic": 2, "spell_filter": {"legendary": True, "card_type": "creature"},
                "first_each_turn": True,
            })],
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec(
                "optional", {"effects": [{"type": "transform", "params": {}}]},
                condition={
                    "kind": "control_count",
                    "selector": {"zone": "battlefield", "of": "you", "filter": {
                        "legendary": True, "card_type": "creature", "not_reference": True,
                    }},
                    "min": 2,
                },
            )],
            trigger={
                "event": EventType.STEP_BEGIN, "filter": {"step": "begin_combat"}, "phase_relation": "you",
            },
        ),
    ]


register("Serah Farron", _serah_farron)
