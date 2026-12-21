from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _angelic_guardian() -> list[AbilitySpec]:
    """Flying
    Whenever one or more creatures you control attack, they gain indestructible until end of turn.

    PAR-342. Flying is the printed keyword. RULE 508.1 / 603.2c: one trigger per declaration (`ATTACKERS_DECLARED`,
    at least one creature), and "they" are the creatures that attacked, so the group is your attacking creatures,
    locked as the ability resolves (RULE 611.2c).
    """
    return [
        AbilitySpec("triggered", [EffectSpec("pump", {
            "keywords": ["indestructible"],
            "selector": {"zone": "battlefield", "of": "you", "filter": {"card_type": "creature", "attacking": True}}})],
            trigger={"event": EventType.ATTACKERS_DECLARED, "condition": {"subject": "you"},
                     "attackers_declared": {"filter": {"card_type": "creature"}, "min": 1}}),
    ]


register('Angelic Guardian', _angelic_guardian)
