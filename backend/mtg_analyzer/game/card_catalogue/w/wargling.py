from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _wargling() -> list[AbilitySpec]:
    """Ferocious — Whenever this creature attacks while you control a creature with power 4 or greater, until end of turn, this creature gets +1/+0 and creatures you control gain trample.

    PAR-342. RULE 603.4 (official ruling 2026-06-29): the Ferocious gate (a creature you control with power 4 or greater) is the
    trigger's own ``active_if``, checked only as the ability would trigger, never again on resolution. Two instructions: the self `pump` +1/+0 and a group `pump` granting trample
    to the creatures you control when it resolves (RULE 611.2c).
    """
    return [
        AbilitySpec("triggered", [
            EffectSpec("pump", {"power": 1, "toughness": 0}),
            EffectSpec("pump", {"keywords": ["trample"],
                                "selector": {"zone": "battlefield", "of": "you", "filter": {"card_type": "creature"}}}),
        ], trigger={"event": EventType.ATTACKS, "condition": {"subject": "self"},
                    "active_if": {"kind": "control_count", "selector": "creatures_you_control", "min": 1, "min_power": 4}}),
    ]


register('Wargling', _wargling)
