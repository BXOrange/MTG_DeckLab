from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register
from ...targeting import X_TARGET_COUNT


def _deepwood_elder() -> list[AbilitySpec]:
    """{X}{G}{G}, {T}, Discard a card: X target lands become Forests until end of turn.

    PAR-342. X targets via ``count_max="x"`` (`TargetSpec` reads it as the announced {X}) (RULE 601.2b); layer 4 `set_land_types` (RULE 305.7).
    """
    return [AbilitySpec(
        "activated",
        [EffectSpec("grant_until", {
            "static": {"type": "type_change", "params": {"set_land_types": ["Forest"]}},
            "duration": "end_of_turn", "target_kind": "land", "count_max": X_TARGET_COUNT,
        })],
        cost={"text": "{X}{G}{G}, {T}", "discard": 1},
    )]


register("Deepwood Elder", _deepwood_elder)
