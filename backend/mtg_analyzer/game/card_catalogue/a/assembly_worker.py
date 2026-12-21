from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _assembly_worker() -> list[AbilitySpec]:
    """{T}: Target Assembly-Worker creature gets +1/+1 until end of turn.

    PAR-342. A tap ability whose `pump` target is restricted to the Assembly-Worker creature type (RULE 205.3m),
    Assembly-Worker itself included.
    """
    return [
        AbilitySpec("activated", [EffectSpec("pump", {
            "power": 1, "toughness": 1, "target_kind": "creature", "creature_filter": {"subtype": "Assembly-Worker"}})],
            cost={"text": "{T}"}),
    ]


register('Assembly-Worker', _assembly_worker)
