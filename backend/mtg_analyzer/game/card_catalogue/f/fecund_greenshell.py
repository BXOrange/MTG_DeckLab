from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: RULE 208 / 613: "toughness greater than its power", compared on the object's current derived P/T.
_TOUGHNESS_OVER_POWER = "toughness>power"


def _fecund_greenshell() -> list[AbilitySpec]:
    """Reach
    As long as you control ten or more lands, creatures you control get +2/+2.
    Whenever this creature or another creature you control with toughness greater than its power enters, look at the top card
    of your library. If it's a land card, you may put it onto the battlefield tapped. Otherwise, put it into your hand.

    Reach is the keyword's; the anthem is the parser's own claim. The trigger is a `ENTERS_BATTLEFIELD` group head over
    creatures you control (this creature included, ``other: False``) filtered by the ``stat_relation`` ``toughness>power``,
    and the body is Risen Reef's `peek_top_land_or_hand`: a declined land stays on top (RULE 701.20 look, nothing moved).
    """
    return [
        AbilitySpec("static", [EffectSpec("anthem", {
            "power": 2, "toughness": 2,
            "affects": {"zone": "battlefield", "of": "you", "filter": {"card_type": "creature"}},
            "active_if": {"kind": "control_count", "selector": {
                "zone": "battlefield", "of": "you", "filter": {"card_type": "land"}}, "min": 10},
        })]),
        AbilitySpec(
            "triggered", [EffectSpec("peek_top_land_or_hand", {})],
            trigger={"event": EventType.ENTERS_BATTLEFIELD, "condition": {
                "subject": "group", "controller": "you", "other": False, "type": "creature",
                "filter": {"stat_relation": _TOUGHNESS_OVER_POWER},
            }},
        ),
    ]


register("Fecund Greenshell", _fecund_greenshell)
