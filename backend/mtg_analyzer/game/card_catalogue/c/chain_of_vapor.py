from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: The permanent's controller as last known before the bounce (RULE 608.2b / 113.7a): the player asked and acting.
_PERMANENTS_CONTROLLER = {"of": "target", "as": "controller"}


def _chain_of_vapor() -> list[AbilitySpec]:
    """Return target nonland permanent to its owner's hand. Then that permanent's controller may sacrifice a land of their choice. If the player does, they may copy this spell and may choose a new target for that copy.

    PAR-353 batch 1. `return_to_hand`, then an `optional` asked of the permanent's controller (it is a different
    player than the caster when the target was an opponent's; RULE 109.5 "they"): `acting: chooser` makes every
    "you" of the body that player. RULE 608.2c `if_you_do_from`: the second may (the copy, RULE 707.10, with a
    new-target choice, RULE 115.9a) is offered only if the land was actually sacrificed; the copy belongs to that player.
    """
    return [
        AbilitySpec("spell_effect", [
            EffectSpec("return_to_hand", {"target_kind": "nonland_permanent"}),
            EffectSpec("optional", {
                "player": dict(_PERMANENTS_CONTROLLER), "acting": "chooser", "if_you_do_from": 1,
                "prompt": "Ein Land opfern?",
                "effects": [
                    {"type": "sacrifice", "params": {"what": "land", "count": 1, "player": dict(_PERMANENTS_CONTROLLER)}},
                    {"type": "optional", "params": {
                        "prompt": "Chain of Vapor kopieren?",
                        "effects": [{"type": "copy_self_spell", "params": {
                            "controller": dict(_PERMANENTS_CONTROLLER), "choose_new_targets": True}}],
                    }},
                ],
            }),
        ]),
    ]


register("Chain of Vapor", _chain_of_vapor)
