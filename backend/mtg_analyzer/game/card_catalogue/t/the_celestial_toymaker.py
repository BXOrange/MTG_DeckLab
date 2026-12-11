from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "Look at the top three cards of your library."
_LOOKED_AT = 3
#: "Each opponent loses 2 life for each ..."
_LIFE_PER_PILE_EFFECT = 2


def _the_celestial_toymaker() -> list[AbilitySpec]:
    """Whenever The Celestial Toymaker attacks, look at the top three cards of your library. Exile any number of them in a
    face-down pile and the rest in a face-up pile. Defending player chooses one of those piles. Put that pile into your hand.
    At the beginning of each end step, each opponent loses 2 life for each spell or ability that caused one or more players
    to guess or to group cards or permanents into a pile this turn.

    The first ability is `reveal_split_piles` (controller divides, defending player chooses, the other pile stays exiled).
    The tally reads `GameState.pile_formation_resolutions_this_turn`: one entry per spell or ability that formed piles
    (`reveal_split_piles`, `separate_piles`, `face_down_pile`, a face-down-pile search) or asked a guess (`ask_player`),
    however many piles or players it involved (PAR-330)."""
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("reveal_split_piles", {"count": _LOOKED_AT, "reveal": False, "divider": "you", "face_down": True,
                                               "opponent": "defending", "fate": "hand_other_exile"})],
            trigger={"event": EventType.ATTACKS, "condition": {"subject": "self"}},
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("lose_life", {"selector": "each_opponent", "amount": {
                "kind": "count_selector",
                "selector": {"terms": ["pile_formations_this_turn"], "times": _LIFE_PER_PILE_EFFECT}}})],
            trigger={"event": EventType.STEP_BEGIN, "filter": {"step": "end"}},
        ),
    ]


register("The Celestial Toymaker", _the_celestial_toymaker)
