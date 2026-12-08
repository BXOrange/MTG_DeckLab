from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _trouble_in_pairs() -> list[AbilitySpec]:
    """If an opponent would begin an extra turn, that player skips that turn instead.
    Whenever an opponent attacks you with two or more creatures, draws their second card each turn, or casts their
    second spell each turn, you draw a card.

    -- PAR-336. The skip is the parser's own claim. The shared-body trigger is three triggers drawing the same card
    (RULE 603.2): Mangara's attack head (`PLAYER_ATTACKED` + `defender_is_you` + `attackers_at_least`), Faerie
    Mastermind's second draw (`is_nth_draw_this_turn`) and Mangara's second spell (`is_nth_spell_cast_this_turn`).
    """
    opponent = {"subject": "group", "controller": "not_you"}
    return [
        AbilitySpec(
            "static", [EffectSpec("grant_skip_extra_turns", {})],
            raw_text="if an opponent would begin an extra turn, that player skips that turn instead.",
        ),
        AbilitySpec(
            "triggered", [EffectSpec("draw", {"count": 1})],
            trigger={"event": EventType.PLAYER_ATTACKED, "condition": dict(opponent),
                     "defender_is_you": True, "attackers_at_least": 2},
        ),
        AbilitySpec(
            "triggered", [EffectSpec("draw", {"count": 1})],
            trigger={"event": "DRAW", "condition": dict(opponent), "is_nth_draw_this_turn": 2},
        ),
        AbilitySpec(
            "triggered", [EffectSpec("draw", {"count": 1})],
            trigger={"event": EventType.SPELL_CAST, "condition": dict(opponent), "is_nth_spell_cast_this_turn": 2},
        ),
    ]


register("Trouble in Pairs", _trouble_in_pairs)
