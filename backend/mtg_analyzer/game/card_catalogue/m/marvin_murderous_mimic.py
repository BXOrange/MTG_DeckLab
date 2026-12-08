from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _marvin_murderous_mimic() -> list[AbilitySpec]:
    """Marvin has all activated abilities of creatures you control that don't have the same name as this creature.

    — PAR-336. The standing group-scoped `grant_borrowed_activated_ability` (``source_mode: group``, Drana and Linvala's
    shape) over the creatures the controller controls, with the donor filter's new ``without_same_name_as_reference``
    key (RULE 201.2: no name in common with the ability's source). RULE 113.7c / 613.1f: the borrowed abilities
    are re-derived every layer pass from the live battlefield, so a creature that leaves or is renamed stops lending.
    """
    return [
        AbilitySpec(
            "static",
            [EffectSpec("grant_borrowed_activated_ability", {
                "affects": "self",
                "source_mode": "group",
                "source_affects": {"zone": "battlefield", "of": "you",
                                   "filter": {"card_type": "creature", "without_same_name_as_reference": True}},
            })],
            raw_text="~ has all activated abilities of creatures you control that don't have the same name as ~.",
        ),
    ]


register("Marvin, Murderous Mimic", _marvin_murderous_mimic)
