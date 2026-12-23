from __future__ import annotations

from ....parser.oracle.spec import AbilitySpec, EffectSpec
from ...card_registry.core import register


def _thermal_flux() -> list[AbilitySpec]:
    """Choose one —
    • Target nonsnow permanent becomes snow until end of turn.
    • Target snow permanent isn't snow until end of turn.
    Draw a card at the beginning of the next turn's upkeep.

    MEC-195. Each mode targets a permanent filtered by the snow supertype (`terms.supertypes` / `not_supertypes`) and
    lends it a floating layer-4 `type_change` (``add_supertypes`` / ``remove_supertypes``, RULE 205.4g, 613.1d) until
    end of turn. Only the supertype changes (ruling 2006-07-15). The delayed draw is the parser's own claim.
    """
    def mode(term: dict, change: dict) -> list[EffectSpec]:
        return [EffectSpec("grant_until", {
            "static": {"type": "type_change", "params": change}, "duration": "end_of_turn",
            "target_kind": {"pools": [{"object": "permanent", "zone": "battlefield",
                                       "honours": ["color", "mana_value", "creature_filter"], "terms": [term]}]}})]

    return [
        AbilitySpec(
            "spell_effect", [],
            modes={"or_both": False, "at_least": False, "choose": 1, "options": [
                mode({"not_supertypes": ["snow"]}, {"add_supertypes": ["snow"]}),
                mode({"supertypes": ["snow"]}, {"remove_supertypes": ["snow"]}),
            ], "descriptions": ["target nonsnow permanent becomes snow until end of turn.",
                                "target snow permanent isn't snow until end of turn."]},
            raw_text="choose 1 —",
        ),
        AbilitySpec(
            "spell_effect",
            [EffectSpec("create_delayed_trigger", {"step": "upkeep", "scope": "any", "effects": [{"type": "draw", "params": {"count": 1}}]})],
            raw_text="draw a card at the beginning of the next turn's upkeep.",
        ),
    ]


register('Thermal Flux', _thermal_flux)
