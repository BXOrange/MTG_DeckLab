from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register

#: RULE 205.3i: the nonbasic land types, as the card's reminder text and its 2024 ruling list them (exhaustive as of
#: Modern Horizons 3). Basic land types are deliberately absent.
NONBASIC_LAND_TYPES = ["Cave", "Desert", "Gate", "Lair", "Locus", "Mine", "Power-Plant", "Sphere", "Tower", "Urza's"]


def _planar_nexus() -> list[AbilitySpec]:
    """This land is every nonbasic land type. (Nonbasic land types include Cave, Desert, Gate, Lair, Locus, Mine,
    Power-Plant, Sphere, Tower, and Urza's.)
    {T}: Add {C}.
    {1}, {T}: Add one mana of any color.

    RULE 205.3i / 613.1d (layer 4): a self-targeting `type_change` that *adds* the nonbasic land subtypes. The two mana
    abilities are read from the oracle text by `mana_abilities`, so only the type line is authored here.
    """
    return [
        AbilitySpec("static", [EffectSpec("type_change", {"affects": "self", "add_subtypes": list(NONBASIC_LAND_TYPES)})]),
    ]


register("Planar Nexus", _planar_nexus)
