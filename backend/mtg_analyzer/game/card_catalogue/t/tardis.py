from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _tardis() -> list[AbilitySpec]:
    """Flying
    Whenever this Vehicle attacks, if you control a Time Lord, the next spell you cast this turn has cascade and you may planeswalk.
    Crew 2 (Tap any number of creatures you control with total power 2 or more: This Vehicle becomes an artifact creature until end of turn.)

    — RULE 603.4: the intervening-if is the trigger's own ``active_if`` (``controls_subtype``, checked on triggering and again
    on resolution). RULE 702.85a: `grant_next_spell_cascade` is the Bigger on the Inside primitive, here for the ability's own
    controller. RULE 901.10: the "may planeswalk" is an `optional` `planeswalk` made as the ability resolves (official
    ruling), a no-op outside a Planechase game (ruling: "nothing happens"). Flying and Crew are keywords.
    """
    return [
        AbilitySpec(
            "triggered",
            [
                EffectSpec("grant_next_spell_cascade", {}),
                EffectSpec("optional", {"effects": [{"type": "planeswalk", "params": {}}]}),
            ],
            trigger={"event": EventType.ATTACKS, "condition": {"subject": "self"},
                     "active_if": {"kind": "controls_subtype", "subtype": "Time Lord", "min": 1}},
            raw_text="whenever ~ attacks, if you control a time lord, the next spell you cast this turn has cascade and you may planeswalk.",
        ),
    ]


register("TARDIS", _tardis)
