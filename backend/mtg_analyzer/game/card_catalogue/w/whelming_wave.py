from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: The creature types Whelming Wave spares (CR 205.3m subtypes, lowercase like every filter subtype).
_SPARED_SUBTYPES = ["kraken", "leviathan", "octopus", "serpent"]


def _whelming_wave() -> list[AbilitySpec]:
    """Return all creatures to their owners' hands except for Krakens, Leviathans, Octopuses, and Serpents.

    PAR-353 batch 1. `return_to_hand` over every battlefield creature narrowed by the shared object filter's
    ``without_subtype`` list (a permanent of any listed type is spared, RULE 205.3m; a changeling is every type
    and is therefore spared too). No target, so every controller's creatures are returned (RULE 608.2c).
    """
    return [
        AbilitySpec("spell_effect", [EffectSpec("return_to_hand", {
            "group": {"zone": "battlefield", "of": "any",
                      "filter": {"card_type": "creature", "without_subtype": list(_SPARED_SUBTYPES)}},
        })]),
    ]


register("Whelming Wave", _whelming_wave)
