from __future__ import annotations

from ....models.game.events import EventType
from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _crag_saurian() -> list[AbilitySpec]:
    """Whenever a source deals damage to this creature, that source's controller gains control of this creature.

    PAR-342. A DAMAGE trigger on itself as the recipient (any source, any amount). The control change goes to the
    controller of the damaging source recorded on the event (RULE 608.2h: it survives the source leaving), through
    `gain_control_by_source` with the ``damage_source_controller`` recipient; control is indefinite (RULE 611.2a).
    """
    return [
        AbilitySpec("triggered", [EffectSpec("gain_control_by_source", {"recipient": "damage_source_controller"})],
            trigger={"event": EventType.DAMAGE, "condition": {"subject": "self", "recipient": True}, "filter": {}}),
    ]


register('Crag Saurian', _crag_saurian)
