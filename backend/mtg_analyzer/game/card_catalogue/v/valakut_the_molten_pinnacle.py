from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: "at least five other Mountains": the entering Mountain is one of them, and Valakut itself is not a Mountain, so six
#: Mountains in all (RULE 205.3i).
_MOUNTAINS_FOR_THE_TRIGGER = 6


def _valakut_the_molten_pinnacle() -> list[AbilitySpec]:
    """This land enters tapped.
    {T}: Add {R}.
    Whenever a Mountain you control enters, if you control at least five other Mountains, you may have this land deal
    3 damage to any target.

    -- PAR-336. The enters-tapped line and the mana ability are read off the oracle text by the land machinery. The
    trigger is the parser's own shape for "Whenever a Mountain you control enters, you may have ~ deal 3 damage to
    any target" with the RULE 603.4 intervening-if as the generic trigger-time ``active_if`` (`control_count` of
    Mountains), which the parser does not join to the "you may have ~ deal" wording.
    """
    mountains = {"kind": "control_count", "min": _MOUNTAINS_FOR_THE_TRIGGER,
                 "selector": {"zone": "battlefield", "of": "you", "filter": {"subtype": "mountain"}}}
    return [
        AbilitySpec(
            "triggered",
            [EffectSpec("damage", {"amount": 3, "target_kind": {"pools": [
                {"object": "permanent", "zone": "battlefield", "honours": ["color", "creature_filter"],
                 "terms": [{"types": ["creature"]}]},
                {"object": "permanent", "zone": "battlefield",
                 "terms": [{"types": ["planeswalker", "battle"], "not_types": ["creature"]}]},
                {"object": "player", "zone": None, "honours": ["color"]},
            ]}}, condition=dict(mountains))],
            trigger={
                "event": EventType.ENTERS_BATTLEFIELD,
                "condition": {"subject": "group", "controller": "you", "other": False, "subtypes": ["mountain"],
                              "nontoken": False},
                "active_if": dict(mountains),
            },
            optional=True,
        ),
    ]


register("Valakut, the Molten Pinnacle", _valakut_the_molten_pinnacle)
