from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _wild_magic_sorcerer() -> list[AbilitySpec]:
    """The first spell you cast from exile each turn has cascade.

    — PAR-336. Rain of Riches' standing `grant_keyword` over `spells_you_cast`: the cascade trigger belongs to the
    spell (RULE 702.85a), `first_matching_each_turn` limits it to the first cast that fits the filter (RULE 601.2a),
    and ``from_zone="exile"`` is that filter (the zone `SPELL_CAST` records). Authored rather than parsed because no
    other card limits a keyword grant to a cast zone other than the hand.
    """
    return [AbilitySpec("static", [EffectSpec("grant_keyword", {
        "affects": "spells_you_cast", "keywords": ["cascade"], "from_zone": "exile", "first_matching_each_turn": True,
    })], raw_text="the first spell you cast from exile each turn has cascade.")]


register("Wild-Magic Sorcerer", _wild_magic_sorcerer)
