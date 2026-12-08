from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: RULE 104.2a: the win needs a second cast of the same name; the resolving spell is the first of them.
_CASTS_FOR_THE_WIN = 2


def _approach_of_the_second_sun() -> list[AbilitySpec]:
    """If this spell was cast from your hand and you've cast another spell named Approach of the Second Sun this
    game, you win the game. Otherwise, put Approach of the Second Sun into its owner's library seventh from the top
    and you gain 7 life.

    -- PAR-336. One `if_else` over two existing state reads: `source_cast_from_zone` (RULE 601.2a) and the new
    `source_name_cast_this_game_at_least` (the per-name tally `GameState.spell_names_cast_this_game`, which counts
    this spell itself, so "another" is two). The otherwise branch is `return_to_library` on the source with
    ``depth`` 7 (the same depth channel Oketra-style "third from the top" uses; with no target it moves the
    resolving spell, overriding its default graveyard routing) plus the life gain.
    """
    return [
        AbilitySpec(
            "spell_effect",
            [EffectSpec("if_else", {
                "condition": {"kind": "all", "conditions": [
                    {"kind": "source_cast_from_zone", "zone": "hand"},
                    {"kind": "source_name_cast_this_game_at_least", "min": _CASTS_FOR_THE_WIN},
                ]},
                "then": [{"type": "win_game", "params": {}}],
                "else": [
                    {"type": "return_to_library", "params": {"target_kind": None, "position": "top", "depth": 7}},
                    {"type": "gain_life", "params": {"amount": 7}},
                ],
            })],
        ),
    ]


register("Approach of the Second Sun", _approach_of_the_second_sun)
