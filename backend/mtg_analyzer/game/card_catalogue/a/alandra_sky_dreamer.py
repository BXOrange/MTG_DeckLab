from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _alandra_sky_dreamer() -> list[AbilitySpec]:
    """Whenever you draw your second card each turn, create a 2/2 blue Drake creature token with flying.
    Whenever you draw your fifth card each turn, Alandra and Drakes you control each get +X/+X until end of turn,
    where X is the number of cards in your hand.

    -- PAR-342. The first trigger is the parser's own claim. The second is one `bind` measuring X once as the
    ability resolves (official ruling 2022-12-02: "The value of X is locked in as the last ability resolves"), over
    two `pump`s that share it: the source itself (no selector) and the Drakes the controller controls (the parser's
    own "drakes you control get +x/+x" selector). The 2nd/5th-draw heads are the shared ``is_nth_draw_this_turn``.
    """
    hand = {"kind": "count_selector", "selector": {"zone": "hand", "of": "you"}}
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("create_token", {"count": 1, "power": 2, "toughness": 2, "colors": ["U"], "subtypes": ["Drake"],
                                         "keywords": ["flying"], "token_name": "Drake"})],
            trigger={"event": EventType.DRAW, "condition": {"subject": "you"}, "is_nth_draw_this_turn": 2},
            raw_text="whenever you draw your second card each turn, create a 2/2 blue drake creature token with flying.",
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("bind", {"name": "px", "amount": hand, "effects": [
                {"type": "pump", "params": {"power": "$px", "toughness": "$px"}},
                {"type": "pump", "params": {"power": "$px", "toughness": "$px", "selector": {
                    "zone": "battlefield", "of": "you", "filter": {"subtype": "drake"}}}},
            ]})],
            trigger={"event": EventType.DRAW, "condition": {"subject": "you"}, "is_nth_draw_this_turn": 5},
            raw_text="whenever you draw your fifth card each turn, ~ and drakes you control each get +x/+x until "
                     "end of turn, where x is the number of cards in your hand.",
        ),
    ]


register("Alandra, Sky Dreamer", _alandra_sky_dreamer)
