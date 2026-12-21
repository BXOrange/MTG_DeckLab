from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _starke_of_rath() -> list[AbilitySpec]:
    """{T}: Destroy target artifact or creature. That permanent's controller gains control of Starke. (This effect lasts indefinitely.)

    PAR-342. One activation, two instructions: `destroy` the target, then `gain_control_by_source` with the
    ``previous_subject_controller`` recipient hands Starke to the controller of that permanent (RULE 608.2h: an exiled or
    destroyed permanent keeps its last controller; if the target is illegal the whole ability does nothing, RULE 608.2b). The control change is indefinite (RULE 611.2a).
    """
    return [
        AbilitySpec("activated", [
            EffectSpec("destroy", {"target_kind": "artifact_or_creature"}),
            EffectSpec("gain_control_by_source", {"recipient": "previous_subject_controller"}),
        ], cost={"text": "{T}"}),
    ]


register('Starke of Rath', _starke_of_rath)
