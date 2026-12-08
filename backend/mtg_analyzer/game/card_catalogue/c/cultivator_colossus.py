from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

_LANDS_YOU_CONTROL = {"zone": "battlefield", "of": "you", "filter": {"card_type": "land"}}


def _cultivator_colossus() -> list[AbilitySpec]:
    """Trample
    Cultivator Colossus's power and toughness are each equal to the number of lands you control.
    When this creature enters, you may put a land card from your hand onto the battlefield tapped. If you do, draw a card and repeat this process.

    Trample is the printed keyword; the characteristic-defining P/T is the parser's. The loop is Zimone's
    `put_from_hand_onto_battlefield` (tapped land) with ``placed_effects`` = the draw and ``repeat``: each round
    that places a land draws and offers the pick again; the first round that places nothing ends it (RULE 608.2c).
    """
    return [
        AbilitySpec(
            "static",
            [EffectSpec("pt_cda", {
                "affects": "self", "power_count": dict(_LANDS_YOU_CONTROL), "toughness_count": dict(_LANDS_YOU_CONTROL),
            })],
            raw_text="~'s power and toughness are each equal to the number of lands you control.",
        ),
        AbilitySpec(
            "triggered",
            [EffectSpec("put_from_hand_onto_battlefield", {
                "criteria": {"type": "land"}, "count": 1, "tapped": True,
                "placed_effects": [{"type": "draw", "params": {"count": 1}}], "repeat": True,
            })],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {"subject": "self"}},
            optional=True,
        ),
    ]


register("Cultivator Colossus", _cultivator_colossus)
