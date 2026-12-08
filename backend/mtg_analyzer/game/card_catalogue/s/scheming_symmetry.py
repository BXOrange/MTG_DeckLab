from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "Choose two target players": the printed target count.
_PLAYER_TARGETS = 2


def _scheming_symmetry() -> list[AbilitySpec]:
    """Choose two target players. Each of them searches their library for a card, then shuffles and puts that card on top.

    RULE 115.1: two real player targets (`choose_targets`), then a `for_each` over them handing each player in turn to a
    `search` whose ``player_from_target`` + ``target_searches`` make the targeted player the one who searches and answers (RULE 701.19a), the
    found card going to the top of that player's library after the shuffle.
    """
    return [
        AbilitySpec("spell_effect", [EffectSpec("seq", {"effects": [
            {"type": "choose_targets", "params": {"kinds": ["player"], "count": _PLAYER_TARGETS}},
            {"type": "for_each", "params": {"over": {"targets": True}, "effects": [
                {"type": "search", "params": {
                    "criteria": "", "destination": "library_top", "player_from_target": True,
                    "target_searches": True, "optional": False}},
            ]}},
        ]})]),
    ]


register("Scheming Symmetry", _scheming_symmetry)
