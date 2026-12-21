from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _tundra_kavu() -> list[AbilitySpec]:
    """{T}: Target land becomes a Plains or an Island until end of turn.

    PAR-342. The target land is announced with the ability; Plains or Island is chosen as it resolves (RULE 608.2d).
    Layer 4 `set_land_types` (RULE 305.7) replaces the land types and the land's own mana abilities.
    """
    def becomes(land_type: str) -> list[dict]:
        return [{"type": "grant_until", "params": {
            "static": {"type": "type_change", "params": {"set_land_types": [land_type]}},
            "duration": "end_of_turn", "target_kind": "land"}}]

    return [AbilitySpec(
        "activated",
        [EffectSpec("choose_effect_on_resolution", {
            "options": [becomes("Plains"), becomes("Island")],
            "descriptions": ["Becomes a Plains", "Becomes an Island"],
            "target_kind": "land",
        })],
        cost={"text": "{T}"},
    )]


register("Tundra Kavu", _tundra_kavu)
