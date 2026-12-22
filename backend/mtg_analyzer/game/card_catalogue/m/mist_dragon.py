from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _mist_dragon() -> list[AbilitySpec]:
    """{0}: This creature gains flying. (This effect lasts indefinitely.)
    {0}: This creature loses flying. (This effect lasts indefinitely.)
    {3}{U}{U}: This creature phases out.

    PAR-342. The phase-out line is the parser's own reading. Each {0} ability is a self `grant_until` at
    ``rest_of_game`` (RULE 611.2a): layer-6 `grant_keyword` or `remove_keyword` flying. Whichever resolved last wins by
    timestamp (RULE 613.7), which is the official ruling.
    """
    def flying(static_type: str) -> EffectSpec:
        return EffectSpec("grant_until", {
            "self_subject": True, "target_kind": None, "duration": "rest_of_game",
            "static": {"type": static_type, "params": {"keywords": ["flying"]}},
        })

    return [
        AbilitySpec("activated", [flying("grant_keyword")], cost={"text": "{0}"}),
        AbilitySpec("activated", [flying("remove_keyword")], cost={"text": "{0}"}),
        AbilitySpec("activated", [EffectSpec("phase_out", {"self_target": True})], cost={"text": "{3}{U}{U}"}),
    ]


register("Mist Dragon", _mist_dragon)
