from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _brainstealer_dragon() -> list[AbilitySpec]:
    """Flying
    At the beginning of your end step, exile the top card of each opponent's library. You may play those cards for as long as they remain exiled. If you cast a spell this way, you may spend mana as though it were mana of any color to cast it.
    Whenever a nonland permanent an opponent owns enters the battlefield under your control, they lose life equal to its mana value.

    — PAR-353. Flying is a keyword. The end-step trigger is `exile_top_of_library` over ``each_opponent`` (one exile per
    library, RULE 701.13) followed by `cast_window_exiled_pool` ``standing`` (the permission lasts while the card stays
    exiled, RULE 611.2b-style open duration; the card is a new object if it leaves exile, RULE 400.7) with the
    ``color`` mana wildcard (RULE 609.4: spending mana as though it were mana of any color, spells only since a land is
    not cast). The last line is an ENTERS_BATTLEFIELD group trigger for permanents you control that an opponent owns and
    that are not lands; the life loss names the entering permanent's *owner* and its mana value (RULE 208.1 / 202.3).
    """
    return [
        AbilitySpec("keyword", [], keyword={"name": "flying"}),
        AbilitySpec(
            "triggered",
            [EffectSpec("exile_top_of_library", {"face_down": False, "player_selector": "each_opponent", "count": 1,
                                                 "position": "top"}),
             EffectSpec("cast_window_exiled_pool", {"standing": True, "mana_wildcard": "color"})],
            trigger={"event": EventType.STEP_BEGIN, "filter": {"step": "end"}, "phase_relation": "you"},
            raw_text="at the beginning of your end step, exile the top card of each opponent's library. you may play "
                     "those cards for as long as they remain exiled. if you cast a spell this way, you may spend mana "
                     "as though it were mana of any color to cast it.",
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("lose_life", {
                "player": {"of": "entering", "as": "owner"},
                "amount": {"kind": "characteristic", "characteristic": "mana_value", "of": "entering"},
            })],
            trigger={"event": EventType.ENTERS_BATTLEFIELD,
                     "condition": {"subject": "group", "controller": "you", "owner": "not_you", "other": False,
                                   "type": "nonland"}},
            raw_text="whenever a nonland permanent an opponent owns enters the battlefield under your control, they "
                     "lose life equal to its mana value.",
        ),
    ]


register("Brainstealer Dragon", _brainstealer_dragon)
