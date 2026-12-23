from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _arcum_s_weathervane() -> list[AbilitySpec]:
    """{2}, {T}: Target snow land is no longer snow.
    {2}, {T}: Target nonsnow basic land becomes snow.

    MEC-195. Each ability targets a land by supertype (`terms.supertypes` / `not_supertypes`) and lends it a layer-4
    `type_change` (RULE 205.4g, 613.1d). Neither says "until end of turn": the change has no duration, so it lasts as
    long as the land stays on the battlefield (RULE 611.2a).
    """
    def ability(terms: dict, change: dict) -> AbilitySpec:
        return AbilitySpec("activated", [EffectSpec("grant_until", {
            "static": {"type": "type_change", "params": change}, "duration": "rest_of_game",
            "target_kind": {"pools": [{"object": "permanent", "zone": "battlefield",
                                       "honours": ["color", "mana_value", "creature_filter"],
                                       "terms": [{"types": ["land"], **terms}]}]}})], cost={"text": "{2}, {t}"})

    return [
        ability({"supertypes": ["snow"]}, {"remove_supertypes": ["snow"]}),
        ability({"supertypes": ["basic"], "not_supertypes": ["snow"]}, {"add_supertypes": ["snow"]}),
    ]


register("Arcum's Weathervane", _arcum_s_weathervane)
