from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _vhati_il_dal() -> list[AbilitySpec]:
    """{T}: Until end of turn, target creature has base power 1 or base toughness 1.

    PAR-342. The target is announced with the ability; which characteristic is set is chosen as it resolves (RULE 608.2d,
    Urborg's shape). Each option is a layer-7b `pt_set` of one characteristic only (RULE 613.4b), the other left as it was
    (Riptide Mangler's idiom), until end of turn.
    """
    def sets(power, toughness) -> list[dict]:
        return [{"type": "grant_until", "params": {
            "static": {"type": "pt_set", "params": {"power": power, "toughness": toughness}},
            "duration": "end_of_turn"}}]

    return [AbilitySpec("activated", [EffectSpec("choose_effect_on_resolution", {
        "options": [sets(1, None), sets(None, 1)],
        "descriptions": ["Base power 1", "Base toughness 1"],
        "target_kind": "creature",
    })], cost={"text": "{T}"})]


register("Vhati il-Dal", _vhati_il_dal)
