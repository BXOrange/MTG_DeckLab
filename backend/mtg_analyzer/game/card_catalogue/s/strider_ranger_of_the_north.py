from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _strider_ranger_of_the_north() -> list[AbilitySpec]:
    """Landfall — Whenever a land you control enters, target creature gets +1/+1 until end of turn. Then if that creature has power 4 or greater, it gains first strike until end of turn.

    PAR-342. A landfall trigger: `pump` +1/+1 on the target, then (RULE 608.2c, "then") a second `pump` on that same
    creature, gated on its power *after* the first pump resolved (the layer engine is recomputed between instructions),
    so a 3-power creature that just became 4 power gains first strike.
    """
    return [
        AbilitySpec("triggered", [
            EffectSpec("pump", {"power": 1, "toughness": 1, "target_kind": "creature"}),
            EffectSpec("pump", {"keywords": ["first_strike"], "previous_subject": True},
                       condition={"kind": "power", "of": "previous_subject", "min": 4}),
        ], trigger={"event": EventType.ENTERS_BATTLEFIELD,
                    "condition": {"subject": "group", "controller": "you", "other": False, "type": "land"}}),
    ]


register('Strider, Ranger of the North', _strider_ranger_of_the_north)
