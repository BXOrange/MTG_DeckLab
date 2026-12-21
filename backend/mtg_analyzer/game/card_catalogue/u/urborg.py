from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _urborg() -> list[AbilitySpec]:
    """{T}: Add {B}.
    {T}: Target creature loses first strike or swampwalk until end of turn.

    PAR-342. Official ruling: the target is announced with the ability, but which ability it loses is chosen as the
    ability resolves (RULE 608.2d), so this is one `choose_effect_on_resolution` over two `remove_keyword` grants
    (layer 6, RULE 613.7) that act on the announced creature. The printed mana ability is read from the card by
    `mana_abilities.py`, so it needs no spec here.
    """
    def loses(keyword: str) -> list[dict]:
        return [{"type": "grant_until", "params": {
            "static": {"type": "remove_keyword", "params": {"keywords": [keyword]}},
            "duration": "end_of_turn"}}]

    return [AbilitySpec(
        "activated",
        [EffectSpec("choose_effect_on_resolution", {
            "options": [loses("first_strike"), loses("swampwalk")],
            "descriptions": ["Loses first strike", "Loses swampwalk"],
            "target_kind": "creature",
        })],
        cost={"text": "{T}"},
    )]


register("Urborg", _urborg)
