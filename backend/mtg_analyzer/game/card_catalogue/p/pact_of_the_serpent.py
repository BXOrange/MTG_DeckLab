from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _pact_of_the_serpent() -> list[AbilitySpec]:
    """Choose a creature type. Target player draws X cards and loses X life, where X is the number of creatures they control of the chosen type.

    PAR-353 batch 1. RULE 608.2d: the type is chosen on resolution (`choose_for_source` stamps it on this spell).
    The target player (RULE 115, announced on cast) draws and then loses X, X counted once per instruction as the
    creatures *that player* controls (`of: target`) sharing the chosen type (`subtype_from_source`, a changeling
    counts, RULE 702.73a). The same amount operand is read by both instructions; nothing between them changes the
    board (RULE 608.2c).
    """
    count = {"kind": "count_selector", "of": "target",
             "selector": {"zone": "battlefield", "of": "you",
                          "filter": {"card_type": "creature", "subtype_from_source": True}}}
    return [
        AbilitySpec("spell_effect", [EffectSpec("seq", {"effects": [
            {"type": "choose_for_source", "params": {"kind": "creature_type"}},
            {"type": "draw", "params": {"count": dict(count), "target_kind": "player"}},
            {"type": "lose_life", "params": {"amount": dict(count), "previous_subject": True}},
        ]})]),
    ]


register("Pact of the Serpent", _pact_of_the_serpent)
