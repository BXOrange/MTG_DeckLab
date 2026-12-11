from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: The ordinal both printed triggers wait for ("their second card" / "their second spell").
_SECOND = 2


def _the_council_of_four() -> list[AbilitySpec]:
    """Whenever a player draws their second card during their turn, you draw a card.
    Whenever a player casts their second spell during their turn, you create a 2/2 white Knight creature token.

    Both heads are the Faerie Mastermind / Ledger Shredder ordinals (``is_nth_draw_this_turn`` /
    ``is_nth_spell_cast_this_turn``, RULE 121.1 / 601.2 per-player tallies) over any player, gated by the new
    ``phase_relation: "event_player"`` value (the drawer/caster is the active player, RULE 500.1).
    """
    return [
        AbilitySpec(
            "triggered", [EffectSpec("draw", {"count": 1})],
            trigger={"event": "DRAW", "condition": {"subject": "group"}, "is_nth_draw_this_turn": _SECOND,
                     "phase_relation": "event_player"},
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("create_token", {"token_name": "Knight", "power": 2, "toughness": 2, "colors": ["W"],
                                         "subtypes": ["Knight"], "count": 1})],
            trigger={"event": EventType.SPELL_CAST, "condition": {"subject": "group"},
                     "is_nth_spell_cast_this_turn": _SECOND, "phase_relation": "event_player"},
        ),
    ]


register("The Council of Four", _the_council_of_four)
