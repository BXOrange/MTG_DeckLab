"""Kinship (RULE 207.2c ability word, Morningtide): one triggered-ability shape shared by a card family.

"At the beginning of your upkeep, you may look at the top card of your library. If it shares a creature type with ~,
you may reveal it. If you do, <effect>." Only the last sentence differs per card, so each member card passes its own
effect specs to `kinship_ability`. Not itself a card entry (see this package's `__init__`).
"""
from __future__ import annotations

from typing import Any

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec

KINSHIP_RAW_PREFIX = (
    "at the beginning of your upkeep, you may look at the top card of your library. if it shares a creature type with ~, "
    "you may reveal it. if you do, "
)


def kinship_ability(effect_text: str, effects: list[dict[str, Any]]) -> list[AbilitySpec]:
    """The kinship trigger with ``effects`` (serialized EffectSpec dicts) as its "if you do" payoff.

    The look is a private `reveal_top` (``look``: nothing is published, the card stays on top, official ruling
    2008-04-01). The gate reads the looked-at card against the *source's* live creature types (`revealed_shares_creature_type_with_source`);
    a card that doesn't share a type ends the ability silently. The reveal is a second, public `reveal_top` inside the
    "you may" (RULE 701.20): declining it, even with a matching card, does nothing and the card stays on top.
    """
    return [
        AbilitySpec(
            "triggered",
            [
                EffectSpec("reveal_top", {"whose": "you", "look": True}),
                EffectSpec("if_else", {
                    "condition": {"kind": "revealed_shares_creature_type_with_source"},
                    "then": [{"type": "optional", "params": {
                        "prompt": "Oberste Karte aufdecken?",
                        "effects": [{"type": "reveal_top", "params": {"whose": "you"}}, *effects],
                    }}],
                    "else": [],
                }),
            ],
            trigger={"event": EventType.STEP_BEGIN, "filter": {"step": "upkeep"}, "phase_relation": "you"},
            raw_text=KINSHIP_RAW_PREFIX + effect_text,
        ),
    ]
