from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _benevolent_geist() -> list[AbilitySpec]:
    """Flying
    Noncreature spells you control can't be countered.
    If Benevolent Geist would be put into a graveyard from anywhere, exile it instead.

    The back face of Malevolent Hermit, registered alone (the front is parser-claimed).
    """
    return [
        AbilitySpec("keyword", keyword={"name": "flying"}),
        AbilitySpec("static", [EffectSpec("grant_cant_be_countered", {"spell_filter": {"without_card_type": "creature"}})]),
        AbilitySpec("static", [EffectSpec("graveyard_redirect", {"scope": "self"})]),
    ]


register("Benevolent Geist", _benevolent_geist)
